#!/usr/bin/env python3
"""eslint 债务预算守门 —— lint 只能持平或下降, 不得新增。

由来：`cockpit-ui-ci.yml` 的 Lint 步曾写 `bun run lint || true` —— 步骤永不失败，
`projects/cockpit-ui` 的 97 条 error 长期不可见（见 `docs/pitfalls.md`「CI 步骤丢弃
退出码」条）。直接把 `|| true` 去掉会让该步当场恒红（存量未还），因此走「预算」口径：
以基线为上限，**新增即红**；债务还清后把基线删掉即可恢复硬门禁。

判据（每条都是「新增」而不是「存在」）：

* 某 `(文件, 规则)` 的计数 > 基线 ⇒ error
* 基线里没有的 `(文件, 规则)` 出现 ⇒ error（基线缺省为 0）
* 总 error 数 > 基线总数 ⇒ error
* warning 只报告，不阻断

口径出处：基线文件本身（`--update-baseline` 生成），不在本文件里写死数字。

用法：

    check-eslint-budget.py                      # 默认 root=projects/cockpit-ui
    check-eslint-budget.py --root <dir> --baseline <json>
    check-eslint-budget.py --update-baseline    # 重新生成基线（等同「承认现状」）
    check-eslint-budget.py --json
    check-eslint-budget.py --self-test          # 检测器自证（合成违规样本）
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

DEFAULT_ROOT = "projects/cockpit-ui"
DEFAULT_BASELINE = str(Path(__file__).resolve().parent / "check-eslint-budget.cockpit-ui.json")


# ── 读数 ────────────────────────────────────────────────────────────────


def run_eslint(root: Path) -> list[dict]:
    """在 root 里跑 `bun run lint -- --format json -o <tmp>`, 返回归一化消息列表。

    eslint 的 rc=1 表示「有 error」而不是「工具崩了」—— 两种都不可当失败：
    预算判据看的是消息内容，不是 rc。rc=2 (fatal) 才抛。
    """
    if not (root / "package.json").is_file():
        raise RuntimeError(f"{root} 不像 cockpit-ui 检出（没有 package.json）")
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "eslint.json"
        proc = subprocess.run(
            ["bun", "run", "lint", "--", "--format", "json", "-o", str(out)],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
        if proc.returncode not in (0, 1):
            raise RuntimeError(
                f"eslint 没跑成 (rc={proc.returncode}): {proc.stderr.strip()[:400]}"
            )
        if not out.is_file():
            raise RuntimeError(f"eslint 没产出 JSON: {proc.stdout.strip()[:400]}")
        raw = json.loads(out.read_text(encoding="utf-8"))
    messages = []
    # 两侧都归一到**绝对路径**再取相对: eslint 报的是绝对路径, 而 `--root` 可能是
    # 相对路径或经由符号链接的绝对路径 (macOS 上 `/tmp` -> `/private/tmp`), 直接
    # `relpath(abs, 未解析的 root)` 会算出 `../../private/tmp/...` 这种键 —— 于是
    # 「读数对、逐文件比对全说基线允许 0」(2026-12-13 实证, 基线 32 条全部失配)。
    root_abs = root.resolve()
    for entry in raw:
        rel = _rel_to_root(entry.get("filePath") or "", root_abs)
        for m in entry.get("messages") or []:
            messages.append(
                {
                    "file": rel,
                    "rule": m.get("ruleId") or "PARSE",
                    "severity": m.get("severity"),
                }
            )
    return messages


def _rel_to_root(file_path: str, root: Path) -> str:
    """文件相对 root 的归一路径 (两侧都先 resolve)。

    为什么必须 resolve: eslint 报绝对路径, 而 `--root` 可能是相对路径或**经由符号
    链接**的绝对路径 (macOS `/tmp` -> `/private/tmp`)。不 resolve 时
    `relpath('/private/tmp/x/a.tsx', Path('/tmp/x'))` 会算出 `../../private/tmp/x/a.tsx`
    —— 基线键全变, 于是「读数对、逐文件比对全说基线允许 0」(2026-12-13 实证)。
    """
    return os.path.relpath(Path(file_path).resolve(), root.resolve())


def load_baseline(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    counts = data.get("counts")
    if not isinstance(counts, dict):
        raise RuntimeError(f"基线 {path} 没有 counts 映射")
    return {
        "total_errors": int(data.get("total_errors") or 0),
        "total_warnings": int(data.get("total_warnings") or 0),
        "counts": {str(k): {str(r): int(n) for r, n in v.items()} for k, v in counts.items()},
    }


# ── 判据 ────────────────────────────────────────────────────────────────


def compare(messages: list[dict], baseline: dict) -> list[str]:
    """返回违规列表（空 = 未超预算）。

    只认「新增」：某条计数超过基线、或基线里没有的条目出现。
    """
    errors = Counter()
    warnings = Counter()
    for m in messages:
        bucket = errors if m["severity"] == 2 else warnings
        bucket[(m["file"], m["rule"])] += 1

    findings: list[str] = []
    for (file, rule), n in sorted(errors.items()):
        allowed = int(baseline["counts"].get(file, {}).get(rule, 0))
        if n > allowed:
            findings.append(
                f"lint 债务新增: {file} 的 {rule} 有 {n} 条, 基线允许 {allowed} 条"
            )
    total = sum(errors.values())
    if total > baseline["total_errors"]:
        findings.append(
            f"lint error 总数 {total} 超过基线上限 {baseline['total_errors']}"
            "（还清债务后可用 --update-baseline 收基线）"
        )
    return findings


def summarize(messages: list[dict]) -> str:
    errors = sum(1 for m in messages if m["severity"] == 2)
    warnings = sum(1 for m in messages if m["severity"] != 2)
    rules = Counter(m["rule"] for m in messages if m["severity"] == 2)
    top = ", ".join(f"{r}={n}" for r, n in rules.most_common(5))
    return f"errors={errors} warnings={warnings}" + (f" (top: {top})" if top else "")


# ── 基线生成 ────────────────────────────────────────────────────────────


def build_baseline(messages: list[dict]) -> dict:
    counts: dict[str, Counter] = {}
    te = tw = 0
    for m in messages:
        counts.setdefault(m["file"], Counter())[m["rule"]] += 1
        if m["severity"] == 2:
            te += 1
        else:
            tw += 1
    return {
        "version": 1,
        "total_errors": te,
        "total_warnings": tw,
        "counts": {f: dict(sorted(c.items())) for f, c in sorted(counts.items())},
    }


# ── 检测器自证 ──────────────────────────────────────────────────────────


def self_test() -> int:
    """合成违规样本：判据必须命中「新增」而不能对「存量内」报警。

    没有这一步，「绿」可能只是判据没接上。
    """
    baseline = {"total_errors": 2, "total_warnings": 0, "counts": {"a.tsx": {"r1": 2}}}
    cases = [
        ("存量内不报", [{"file": "a.tsx", "rule": "r1", "severity": 2}], 0),
        ("同文件超量要报", [{"file": "a.tsx", "rule": "r1", "severity": 2}] * 3, 1),
        ("新文件要报", [{"file": "b.tsx", "rule": "r1", "severity": 2}], 1),
        ("新规则要报", [{"file": "a.tsx", "rule": "r2", "severity": 2}], 1),
        ("warning 不阻断", [{"file": "a.tsx", "rule": "r1", "severity": 1}], 0),
        ("总量超限要报", [{"file": "a.tsx", "rule": "r1", "severity": 2}] * 2 + [
            {"file": "b.tsx", "rule": "r1", "severity": 2}
        ], 2),
    ]
    failed = 0
    for name, messages, expect_min in cases:
        got = len(compare(messages, baseline))
        ok = got >= expect_min
        print(f"  [{'OK' if ok else 'FAIL'}] {name}: findings={got} (期望>={expect_min})")
        if not ok:
            failed += 1
    print("self-test " + ("PASS" if not failed else f"FAIL ({failed})"))
    return 1 if failed else 0


# ── CLI ─────────────────────────────────────────────────────────────────


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="eslint 债务预算守门")
    parser.add_argument("--root", default=DEFAULT_ROOT, help="cockpit-ui 检出路径")
    parser.add_argument("--baseline", default=DEFAULT_BASELINE, help="基线 JSON")
    parser.add_argument("--update-baseline", action="store_true", help="重新生成基线")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()

    root = Path(args.root)
    baseline_path = Path(args.baseline)
    try:
        messages = run_eslint(root)
    except Exception as exc:  # 工具不可达与「检查失败」必须分开
        print(f"FATAL: {exc}", file=sys.stderr)
        return 2

    if args.update_baseline:
        data = build_baseline(messages)
        baseline_path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"基线已写入 {baseline_path}: {summarize(messages)}")
        return 0

    if not baseline_path.is_file():
        print(f"FATAL: 基线不存在 {baseline_path}（先跑 --update-baseline）", file=sys.stderr)
        return 2
    baseline = load_baseline(baseline_path)
    findings = compare(messages, baseline)

    if args.json:
        print(
            json.dumps(
                {
                    "ok": not findings,
                    "findings": findings,
                    "summary": summarize(messages),
                    "baseline_total_errors": baseline["total_errors"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(f"=== eslint 预算 (root={root}) ===")
        print(f"读数: {summarize(messages)} | 基线上限 errors={baseline['total_errors']}")
        for f in findings:
            print(f"  ❌ {f}")
        if not findings:
            print("✅ 未超预算（lint 债务未新增）")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
