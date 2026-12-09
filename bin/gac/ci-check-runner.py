#!/usr/bin/env python3
"""Registry-driven CI check runner (ADR-0379 E-2).

从 ci-surfaces.yaml SSOT 读取某 workflow 登记的检查清单并逐个执行.
ci-surfaces.yaml 是执行清单的唯一来源: 新增/移除检查只改 registry,
不再手写 bash 循环 (governance-check.yml 旧实现 21 行 FAILED=1 循环废除,
消除 P77 silent-fail 调试史).

用法:
  python3 bin/gac/ci-check-runner.py --workflow governance-check.yml
  python3 bin/gac/ci-check-runner.py --workflow governance-check.yml --json
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[2]
CI_SURFACES = WORKSPACE / ".omo" / "_truth" / "registry" / "ci-surfaces.yaml"


# T10-135: 文档面 pattern — 全命中即 docs-only PR
DOCS_ONLY_PATTERNS = ("*.md", "docs/*", ".omo/*")


def _changed_files() -> list[str]:
    r = subprocess.run(
        ["git", "diff", "--name-only", "origin/main...HEAD"],
        capture_output=True, text=True, cwd=str(WORKSPACE),
    )
    return [line.strip() for line in (r.stdout or "").splitlines() if line.strip()]


def _is_docs_only() -> bool:
    files = _changed_files()
    if not files:
        return False  # 无法判定 (无 diff) → 不跳过, 保守
    for f in files:
        if f.endswith(".md") or f.startswith(("docs/", ".omo/")):
            continue
        return False
    return True


def _load_yaml(path: Path) -> dict:
    import yaml

    if not path.exists():
        return {}
    try:
        docs = [d for d in yaml.safe_load_all(path.read_text(encoding="utf-8")) if d]
    except Exception:
        return {}
    return docs[-1] if docs else {}


def run_surfaces(workflow: str, cwd: Path = WORKSPACE) -> dict:
    registry = _load_yaml(CI_SURFACES)
    surfaces = registry.get("surfaces") or []
    selected = [
        s
        for s in surfaces
        if isinstance(s, dict) and s.get("workflow") == workflow and s.get("status", "active") != "orphan"
    ]
    results = []
    failures = 0
    docs_only = _is_docs_only()
    for surface in selected:
        tool = str(surface.get("tool") or "")
        if not tool:
            continue
        if docs_only and surface.get("skip_if_docs_only"):
            results.append({"tool": tool, "ok": True, "detail": "docs-only-skip (T10-135)"})
            continue
        cmd = [sys.executable, tool] if tool.endswith(".py") else [tool]
        cmd += [str(a) for a in (surface.get("args") or [])]
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(cwd),
                capture_output=True,
                text=True,
                check=False,
                timeout=300,
            )
        except subprocess.TimeoutExpired:
            results.append({"tool": tool, "ok": False, "detail": "timeout (>300s)"})
            failures += 1
            continue
        out = (proc.stderr or "").strip() or (proc.stdout or "").strip()
        ok = proc.returncode == 0
        advisory = surface.get("gate") is False
        if not ok:
            failures += 1
            detail = out.splitlines()[-1][:160] if out else ""
        elif advisory and proc.stdout.strip():
            # advisory(gate:false) 工具的读数此前被**整段丢弃** —— detail 只在失败时填,
            # 而 human 输出又只在失败时打印 ⇒ 登记在册却永远看不见（2026-12-09 实证:
            # omo-state-projection-guard 的 10 条 finding、check-uv-lock-drift 的 8 条漂移,
            # debt-review-scheduler 的 7 条逾期, 在 CI 日志里一条都看不到）。
            detail = proc.stdout.strip()
            if len(detail) > 1200:
                detail = detail[:1200] + " …（截断）"
        else:
            detail = ""
        results.append({"tool": tool, "ok": ok, "advisory": advisory, "detail": detail})
    return {
        "ok": failures == 0,
        "workflow": workflow,
        "selected": len(selected),
        "failures": failures,
        "results": results,
    }


def main() -> int:
    args = sys.argv[1:]
    json_mode = "--json" in args
    workflow = ""
    if "--workflow" in args:
        workflow = args[args.index("--workflow") + 1]
    if not workflow:
        print("❌ 需要 --workflow <file> (如 governance-check.yml)", file=sys.stderr)
        return 2
    report = run_surfaces(workflow)
    if json_mode:
        import json

        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 1
    print(f"=== CI check runner: {workflow} ({report['selected']} checks) ===")
    for r in report["results"]:
        mark = "✅" if r["ok"] else "❌"
        if not r["ok"] and r["detail"]:
            print(f"  {mark} {r['tool']} — {r['detail']}")
        elif r.get("advisory") and r["detail"]:
            # advisory 的读数必须可见, 否则「登记了」等于「没登记」
            lines = r["detail"].splitlines()
            shown = lines if len(lines) <= 8 else lines[:8] + [f"… 还有 {len(lines) - 8} 行"]
            body = "".join(f"\n       {ln[:160]}" for ln in shown)
            print(f"  {mark} {r['tool']}{body}")
        else:
            print(f"  {mark} {r['tool']}")
    if report["ok"]:
        print(f"✅ {report['selected']} checks PASS")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
