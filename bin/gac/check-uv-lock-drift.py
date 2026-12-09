#!/usr/bin/env python3
"""check-uv-lock-drift.py — uv.lock 与 pyproject.toml 的下限漂移检测。

`uv run --project <x>` 在两者不一致时会**重解析并回写 `uv.lock`**（见 #6024）：
既让运行期命令静默改写跟踪文件，也让 lock 里记的下限与 manifest 不再可比。
dependabot 用 `pip` 生态时**根本不刷 uv.lock**（Astral 官方：要刷必须用 `uv` 生态），
于是「抬了下限忘了 lock」会一直留着 —— 本工具把它变成可读的读数。

判据（逐条比 specifier, 不看版本）:
  manifest `[project.dependencies]` / `[project.optional-dependencies]`
  ↔ lock 根包 `[package.metadata] requires-dist`
  - 缺 `specifier` 的条目(editable / directory / 无约束)跳过
  - 带 `extra == 'x'` marker 的条目比对应 extra 组
  - 其它 marker 不参与

**别信 `uv lock --check`**: 实测 lock 记着旧下限(`httpx>=0.28.1` vs manifest
`>=0.29.0`)时它仍 exit 0 —— 它不查 specifier 新鲜度。

用法:
  python3 bin/gac/check-uv-lock-drift.py            # 人读
  python3 bin/gac/check-uv-lock-drift.py --json
  python3 bin/gac/check-uv-lock-drift.py --advisory # 只报告不阻断 (exit 0)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[2]

_REQ_RE = re.compile(r"\s*([A-Za-z0-9._-]+)\s*(?:\[([^\]]*)\])?\s*(.*)", re.S)
_EXTRA_RE = re.compile(r"extra == '([^']+)'")

# 这些目录下的 uv.lock 不是「被管面」(依赖缓存/构建产物/归档)
_SKIP_PARTS = {".venv", "node_modules", "_archive", ".git", "dist", "build"}


def parse_req(text: str) -> tuple[str, str]:
    """PEP 508 字符串 → (小写名, 版本约束)。extras 丢弃(锁那边单独记)。"""
    m = _REQ_RE.match(text)
    if not m:
        return text.strip().lower(), ""
    return m.group(1).lower(), (m.group(3) or "").strip()


def discover(root: Path) -> list[Path]:
    """工作区里所有 `uv.lock`（含根与 projects/**），按路径排序。"""
    found: list[Path] = []
    for lock in root.rglob("uv.lock"):
        if any(part in _SKIP_PARTS for part in lock.parts):
            continue
        if not lock.is_file():
            continue
        found.append(lock)
    return sorted(found)


def check_project(project_dir: Path) -> dict:
    """比一个项目。返回 {project, ok, drift, skipped, reason}。"""
    rel = project_dir.relative_to(WORKSPACE) if project_dir.is_relative_to(WORKSPACE) else project_dir
    pyproject = project_dir / "pyproject.toml"
    lockfile = project_dir / "uv.lock"
    if not pyproject.is_file():
        return {"project": str(rel), "ok": True, "skipped": True, "reason": "pyproject.toml 缺席"}
    if not lockfile.is_file():
        return {"project": str(rel), "ok": True, "skipped": True, "reason": "uv.lock 缺席"}
    try:
        proj = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]
        lock = tomllib.loads(lockfile.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, KeyError) as exc:
        return {"project": str(rel), "ok": False, "reason": f"解析失败: {type(exc).__name__}: {exc}"}

    name = str(proj.get("name") or project_dir.name)
    pkg = next((p for p in lock.get("package", []) if p.get("name") == name), None)
    if pkg is None:
        return {"project": str(rel), "ok": False, "reason": f"lock 里没有根包 {name!r}"}

    manifest: dict[str, str] = {}
    for dep in proj.get("dependencies", []):
        n, spec = parse_req(dep)
        manifest[n] = spec
    extras: dict[str, dict[str, str]] = {}
    for group, deps in (proj.get("optional-dependencies") or {}).items():
        extras[str(group).lower()] = {}
        for dep in deps:
            n, spec = parse_req(dep)
            extras[str(group).lower()][n] = spec

    drift: list[dict] = []
    for entry in pkg.get("metadata", {}).get("requires-dist", []):
        if "specifier" not in entry:
            continue  # editable / directory / 无版本约束
        n = str(entry["name"]).lower()
        marker = str(entry.get("marker") or "")
        m = _EXTRA_RE.search(marker)
        if m:
            want = extras.get(m.group(1).lower(), {}).get(n)
        elif marker:
            continue  # 其它 marker 不参与
        else:
            want = manifest.get(n)
        got = str(entry["specifier"])
        if want != got:
            drift.append({"name": n, "manifest": want, "lock": got})

    return {
        "project": str(rel),
        "ok": not drift,
        "dependency_count": len(manifest),
        "drift": drift,
        "drift_count": len(drift),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", action="store_true", dest="as_json")
    ap.add_argument("--advisory", action="store_true", help="只报告, 有漂移也 exit 0")
    ap.add_argument("--root", default=str(WORKSPACE), help="工作区根 (默认按 __file__ 上溯)")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve()
    results = [check_project(lock.parent) for lock in discover(root)]
    measured = [r for r in results if not r.get("skipped")]
    broken = [r for r in measured if r.get("reason")]
    drift_total = sum(r.get("drift_count", 0) for r in measured)
    ok = not broken and drift_total == 0

    if args.as_json:
        print(
            json.dumps(
                {
                    "ok": ok,
                    "measured": len(measured),
                    "skipped": len(results) - len(measured),
                    "drift_total": drift_total,
                    "results": results,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        for r in results:
            if r.get("skipped"):
                print(f"  ⏭  {r['project']}: {r['reason']}")
                continue
            if r.get("reason"):
                print(f"  ❌ {r['project']}: {r['reason']}")
                continue
            if r["ok"]:
                print(f"  ✅ {r['project']}: {r['dependency_count']} 条下限一致")
            else:
                print(f"  ❌ {r['project']}: {r['drift_count']} 条漂移")
                for d in r["drift"]:
                    print(f"       - {d['name']}: manifest={d['manifest']} lock={d['lock']}")
        print(
            f"{'✅ 无漂移' if ok else '❌ 有漂移'}"
            f" (实测 {len(measured)} 个 uv 工程, 漂移 {drift_total} 条, 跳过 {len(results) - len(measured)} 个)"
        )
    if not ok and args.advisory:
        print("（--advisory: 只报告不阻断）")
    return 0 if ok or args.advisory else 1


if __name__ == "__main__":
    sys.exit(main())
