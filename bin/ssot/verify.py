#!/usr/bin/env python3
"""Task Verify -- 任务完成验证门禁 + 能力缺口清零率 (统一验证入口).

合并 gap-verify + task-verify: 两种模式共享同一个扫描逻辑和 dataclass.
  - --mode task (默认): 门禁检查 -- 防止虚假完成 (DoD: code + evidence + dry-run)
  - --mode gap: 清零率跟踪 -- 按 phase/priority 分组的 resolved/total
  - --mode all: 两者都输出

Usage:
  python3 bin/ssot/verify.py                          # 门禁 (等价于之前的 task-verify)
  python3 bin/ssot/verify.py --mode gap               # 清零率 (等价于之前的 gap-verify)
  python3 bin/ssot/verify.py --mode gap --verbose     # 每个 gap 的明细
  python3 bin/ssot/verify.py --mode all --json        # 完整 JSON 输出
  python3 bin/ssot/verify.py --strict                 # 强制跑每个 verification_cmd
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from _shared import ROOT, check_evidence, is_runnable_cmd, load_yaml, run_verification


@dataclass
class TaskCheck:
    id: str
    title: str
    phase: str = "?"
    priority: str = "?"
    source: str = "gap-item"
    state: str = "open"
    evidence_count: int = 0
    evidence_ok: bool = False
    verification_pass: bool | None = None
    verification_error: str | None = None
    issues: list[str] = field(default_factory=list)

    @property
    def is_completed(self) -> bool:
        # 债务注册表用 resolved/closed; gap-item 用 resolved/completed —— 两者都算完成
        return self.state in ("resolved", "completed", "closed")

    @property
    def is_verified(self) -> bool:
        """真完成 = 状态完成 + evidence 存在."""
        return self.is_completed and self.evidence_ok


# 校验源 —— **真实债务注册表** `.omo/debt/items/`.
#
# 2026-09-19 收敛 (本项原扫 `.omo/debt/gap-items/`): 该目录**从未入过 git**
# (`git log --all --diff-filter=A -- .omo/debt/gap-items/*` 无结果) —— 不是丢失,
# 而是从未创建。3 个脚本曾引用它 (verify.py / autoloop-controller.py /
# governance-scanner.py —— 后者已于 2026-12-03 退役, 现剩 2 个), 且 verify.py 扫得 0 对象后仍报
# "✅ 门禁通过: 所有 completed 任务都有 evidence." —— **真空合格**:
# docstring 声称检测 "resolved but no evidence fraud", 实际什么都没扫。
#
# 收敛前先量化了影响面: 仅认路径型 evidence_refs 时, 指向 items/ 会对 19 个
# 终态项**全量误报** (债务 schema 以文本型 resolution_evidence 为主)。故同步
# 扩展了 _shared.check_evidence 接受文本型证据; 扩展后误报 0。
GAP_ITEMS_REL = Path(".omo") / "debt" / "items"


def scan_source(root: Path | None = None) -> tuple[Path, int]:
    """返回 (源目录, 该目录下 *.yaml 数). 缺失时计数为 -1 (区分"空目录"与"无目录")."""
    root = root or ROOT
    d = root / GAP_ITEMS_REL
    if not d.is_dir():
        return d, -1
    return d, len(list(d.glob("*.yaml")))


def scan(root: Path | None = None, strict: bool = False) -> list[TaskCheck]:
    """Scan all gap-items and return TaskCheck list."""
    root = root or ROOT
    checks: list[TaskCheck] = []
    gap_dir = root / GAP_ITEMS_REL
    if not gap_dir.is_dir():
        return checks
    for path in sorted(gap_dir.glob("*.yaml")):
        if path.name == "TEMPLATE.yaml":
            continue
        data = load_yaml(path)
        state = str(data.get("lifecycle_state", "open"))
        ev_count, ev_ok = check_evidence(data, root)
        check = TaskCheck(
            id=str(data.get("id", path.stem)),
            title=str(data.get("title", "")),
            phase=str(data.get("phase", "?")),
            priority=str(data.get("priority", "?")),
            source="gap-item",
            state=state,
            evidence_count=ev_count,
            evidence_ok=ev_ok,
        )
        cmd = data.get("verification_cmd") or ""
        if is_runnable_cmd(cmd) and strict:
            check.verification_pass, check.verification_error = run_verification(cmd, root)
        if check.is_completed and not check.evidence_ok:
            check.issues.append("resolved 但 evidence_refs 为空或文件不存在 → 虚假完成")
        if check.verification_pass is False:
            check.issues.append(f"verification_cmd 失败: {check.verification_error}")
        checks.append(check)
    return checks


def _count_by(key_fn, checks) -> dict[str, int]:
    out: dict[str, int] = {}
    for c in checks:
        k = key_fn(c)
        out[k] = out.get(k, 0) + 1
    return out


def build_result(checks: list[TaskCheck], mode: str) -> dict:
    """Build output dict from checks, varying fields by mode."""
    completed = [c for c in checks if c.is_completed]
    verified = [c for c in completed if c.is_verified]
    unverified = [c for c in completed if not c.is_verified]
    open_tasks = [c for c in checks if not c.is_completed]
    red_flags = [c.id for c in unverified]
    verification_failed = [c.id for c in checks if c.verification_pass is False]

    result: dict = {
        "schema": "verify/v1",
        "mode": mode,
        "total": len(checks),
        "completed": len(completed),
        "verified": len(verified),
        "unverified": len(unverified),
        "open": len(open_tasks),
        "verification_rate": round(len(verified) / len(completed), 2) if completed else 1.0,
        "red_flags": red_flags,
        "verification_failed": verification_failed,
        "tasks": [c.__dict__ for c in checks],
    }

    # gap-specific fields
    resolved = [c for c in checks if c.state == "resolved"]
    result["resolved"] = len(resolved)
    result["clearance_rate"] = round(len(resolved) / len(checks), 2) if checks else 0.0
    result["by_phase"] = _count_by(lambda c: c.phase, checks)
    result["by_priority"] = _count_by(lambda c: c.priority, checks)

    return result


def print_task_mode(result: dict) -> int:
    """Print output for --mode task (门禁检查风格)."""
    print(
        f"Task Verify: {result['verified']}/{result['completed']} completed-verified "
        f"(验证率 {result['verification_rate']:.0%})"
    )
    print(
        f"  completed: {result['completed']}  verified: {result['verified']}  "
        f"unverified: {result['unverified']}  open: {result['open']}"
    )

    if result["unverified"]:
        print(f"\n⚠️ RED FLAG -- {result['unverified']} tasks marked completed but NO evidence:")
        for c in result["tasks"]:
            if c["id"] in result["red_flags"]:
                print(f"  ❌ {c['id']}: {c['title']}")
                for issue in c["issues"]:
                    print(f"     → {issue}")

    if result["unverified"]:
        print("\n→ 门禁失败: 存在虚假完成 (resolved 无 evidence). 需补 evidence 或降级为 open.")
        return 1
    print("\n✅ 门禁通过: 所有 completed 任务都有 evidence.")
    return 0


def print_gap_mode(result: dict, verbose: bool) -> int:
    """Print output for --mode gap (清零率风格)."""
    print(f"Gap Verify: {result['resolved']}/{result['total']} resolved (清零率 {result['clearance_rate']:.0%})")
    print(f"  open: {result['open']}  by_phase: {result['by_phase']}")
    print(f"  by_priority: {result['by_priority']}")

    if result["red_flags"]:
        print(f"\n⚠️ Red flags -- resolved but no evidence ({len(result['red_flags'])}):")
        for gid in result["red_flags"]:
            print(f"  ❌ {gid}: lifecycle_state=resolved but evidence_refs missing")
    if result["verification_failed"]:
        print(f"\n⚠️ Verification failed ({len(result['verification_failed'])}):")
        for gid in result["verification_failed"]:
            print(f"  ❌ {gid}")

    if verbose:
        print("\nAll gaps:")
        for c in result["tasks"]:
            marker = "✅" if c["is_verified"] else "⬜"
            phase = c.get("phase", "?")
            print(f"  {marker} [{phase:6s}] {c['id']}: {c['title']}")

    return 1 if result["red_flags"] else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode",
        choices=["gap", "task", "all"],
        default="task",
        help="验证模式: gap=清零率, task=门禁, all=全部 (default: task)",
    )
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--verbose", action="store_true", help="每个 gap 明细 (仅 gap/all 模式)")
    parser.add_argument("--strict", action="store_true", help="强制跑每个 verification_cmd")
    parser.add_argument("--root", type=Path, default=None)
    args = parser.parse_args(argv)

    src_dir, src_count = scan_source(args.root)
    if src_count < 0 and args.mode == "task":
        # `.omo/debt/items` 由 omo-debt CLI 独占 (write-owner 保护), CI/干净检出不含。
        # task 模式无对象可校验时跳过, 不误报 (真空合格防护仍适用于 gap/all 模式)。
        print(f"verify.py --mode task: SKIP — 债务校验源不存在 ({src_dir}); 该面由 write-owner 保护。")
        return 0
    if src_count < 0:
        # 真空合格防护: 校验源不存在 → 不得报通过 (config 错误)
        msg = (
            f"❌ 校验源不存在: {src_dir}\n"
            f"   门禁无法校验任何对象, 因此**不构成通过**。\n"
            f"   (2026-09-19 实证: 此前该目录缺失时 scan() 静默返回空, 下游据 0/0\n"
            f"    输出 '✅ 门禁通过' —— 即声称能检测 'resolved but no evidence'\n"
            f"    的检测器实际什么都没扫。)\n"
            f"   处置: 补齐 {GAP_ITEMS_REL}/, 或修正本工具的扫描源。"
        )
        if args.json:
            print(json.dumps({
                "error": "scan_source_missing",
                "scan_source": str(src_dir),
                "source_exists": False,
                "verdict": "unknown",
                "message": msg,
            }, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            print(msg, file=sys.stderr)
        return 1

    checks = scan(args.root, args.strict)
    result = build_result(checks, args.mode)

    if args.json:
        print(json.dumps({**result, "scan_source": str(src_dir),
                          "scan_source_files": src_count},
                         ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if args.mode == "gap":
        return print_gap_mode(result, args.verbose)

    if args.mode == "task":
        return print_task_mode(result)

    # mode == "all": print both
    code_gap = print_gap_mode(result, args.verbose)
    print()
    code_task = print_task_mode(result)
    return code_task or code_gap


if __name__ == "__main__":
    raise SystemExit(main())
