#!/usr/bin/env python3
"""architecture-drift.py — 架构漂移检测.

检测架构标准与实际运行的不一致.

用法:
    python3 bin/gac/architecture-drift.py --check
    python3 bin/gac/architecture-drift.py --json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def check_lifecycle_drift() -> list[str]:
    """场景卡生命周期漂移 —— 委托 **canonical** lifecycle contract。

    原实现查的是 `promotion_evidence` 这个**字段**是否出现在卡文本里, 而该字段
    从未进入 canonical 契约: BET-Y1Q4-T7-08 的 retro 明确写「不要通过批量补写
    `domain` 或 `promotion_evidence` 修复场景卡; registry 必须继续委托 canonical
    lifecycle contract」——于是这条检查对本仓**恒警**(2026-12-14 实测: 70 张卡里
    1 张 routine、0 张含该字段), 而 canonical `validate_scene_card_v2` 对 70 张卡
    是 0 invalid / 0 warning。
    """
    import yaml

    import importlib.util

    warnings: list[str] = []
    # validator 与本脚本同仓: 从 **__file__** 推导, 不挂在被测根 (REPO) 下 ——
    # 挂 REPO 会让「只换被测根」的用例/调用当场找不到它 (2026-12-14 实测)。
    validator_path = Path(__file__).resolve().parents[1] / "ssot" / "scene-card-lifecycle.py"
    if not validator_path.is_file():
        return warnings
    spec = importlib.util.spec_from_file_location("_canonical_scene_card_lifecycle", validator_path)
    if spec is None or spec.loader is None:
        return warnings
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    validate_scene_card_v2 = module.validate_scene_card_v2

    scenes_dir = REPO / "docs" / "scene-cards"
    if not scenes_dir.exists():
        return warnings

    for f in sorted(scenes_dir.glob("*.yaml")):
        try:
            docs = [
                d
                for d in yaml.safe_load_all(f.read_text(encoding="utf-8"))
                if isinstance(d, dict)
            ]
        except Exception:  # noqa: BLE001 — 单张坏卡不该让整次扫描崩
            warnings.append(f"{f.stem}: 场景卡 YAML 解析失败")
            continue
        card: dict = {}
        for d in docs:
            card.update(d)
        result = validate_scene_card_v2(card)
        for err in result["errors"]:
            warnings.append(f"{f.stem}: {err}")
    return warnings


def registered_ids(registry_dir: Path) -> set[str]:
    """登记面自己说谁是已登记 —— 不在这里按分类目录猜。

    原实现只找 `registry/governance/<stem>.yaml`，于是登记在 `state/` `knowledge/`
    `workflow/` 等分类下的脚本全被报成「未注册」（2026-11-24 实测 4 条误报：
    `check-project-health-freshness.py` / `check-adr-iteration-rate.py` /
    `check-silent-workflows.py` / `health-trend-predictor.py`，四条都在别的分类下）。
    判据的来源必须是登记面本身 —— 与 `script-registry validate` 同一个集合。
    """
    import yaml

    ids: set[str] = set()
    for entry in registry_dir.rglob("*.yaml"):
        try:
            data = yaml.safe_load(entry.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 — 单条坏条目不该让整次扫描崩
            continue
        if isinstance(data, dict) and data.get("id"):
            ids.add(str(data["id"]))
    return ids


def check_registry_drift() -> list[str]:
    """Check registry completeness."""
    warnings: list[str] = []
    registry_dir = REPO / "bin" / "_registry" / "scripts"
    if not registry_dir.exists():
        return warnings

    registered = registered_ids(registry_dir)

    gac_dir = REPO / "bin" / "gac"
    if gac_dir.exists():
        for f in gac_dir.glob("*.py"):
            if f.name.startswith("_"):
                continue
            if f"bin/gac/{f.name}" not in registered:
                warnings.append(f"脚本未注册: {f.name}")

    return warnings


def main() -> int:
    parser = argparse.ArgumentParser(description="架构漂移检测")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    warnings = []
    warnings.extend(check_lifecycle_drift())
    warnings.extend(check_registry_drift())

    if args.json:
        print(json.dumps({"drift_count": len(warnings), "warnings": warnings}, ensure_ascii=False, indent=2))
        return 0

    if warnings:
        print(f"检测到 {len(warnings)} 个架构漂移:")
        for w in warnings[:10]:
            print(f"  ⚠️  {w}")
        return 0  # Drift is warning, not failure

    print("✅ 无架构漂移")
    return 0


if __name__ == "__main__":
    sys.exit(main())
