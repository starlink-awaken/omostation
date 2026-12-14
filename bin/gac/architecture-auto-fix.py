#!/usr/bin/env python3
"""architecture-auto-fix.py — 架构自动修复.

自动修复已知架构问题.

用法:
    python3 bin/gac/architecture-auto-fix.py --dry-run
    python3 bin/gac/architecture-auto-fix.py --apply
"""

from __future__ import annotations

import argparse
import sys


def collect_fixes() -> list[str]:
    """当前**没有**可自动修复项。

    原唯一 fixer `fix_missing_domains()` 会给缺 `domain:` 的场景卡批量补字段 ——
    而 `domain` **不是 canonical 契约字段**: BET-Y1Q4-T7-08 的 retro 明确写
    「不要通过批量补写 `domain` 或 `promotion_evidence` 修复场景卡; registry 必须
    继续委托 canonical lifecycle contract」。

    2026-12-14 实测: 70 张场景卡**全部**缺该字段 ⇒ 那条 fixer 一次提出 70 条被禁止的
    「修复」。本工具的 `--apply` 其实只打印不写盘, 但「报告」本身就在把人往那条
    被否定的路上引, 故移除。

    场景卡的契约漂移请用 `bin/gac/architecture-drift.py --check`
    （它委托 canonical `validate_scene_card_v2`）。
    """
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description="架构自动修复")
    parser.add_argument("--dry-run", action="store_true", help="只报告不修复")
    parser.add_argument("--apply", action="store_true", help="应用修复")
    args = parser.parse_args()

    fixes = collect_fixes()

    if args.dry_run or not args.apply:
        if fixes:
            print(f"发现 {len(fixes)} 个可修复问题:")
            for f in fixes[:10]:
                print(f"  - {f}")
        else:
            print("✅ 无需修复")
        return 0

    print(f"应用 {len(fixes)} 个修复")
    return 0


if __name__ == "__main__":
    sys.exit(main())
