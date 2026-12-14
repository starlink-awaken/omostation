"""architecture-drift 的场景卡生命周期检查必须委托 **canonical** 契约。

背景（2026-12-14 实测）：原实现查的是 `promotion_evidence` 这个**字段**是否出现
在卡文本里，而该字段从未进入 canonical 契约 —— BET-Y1Q4-T7-08 的 retro 明确写
「不要通过批量补写 `domain` 或 `promotion_evidence` 修复场景卡；registry 必须继续
委托 canonical lifecycle contract」。于是这条检查对本仓**恒警**：70 张卡里 1 张
`routine`、0 张含该字段，而 canonical `validate_scene_card_v2` 对 70 张卡是
0 invalid / 0 warning。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "bin" / "gac" / "architecture-drift.py"


def _load():
    spec = importlib.util.spec_from_file_location("architecture_drift_lifecycle", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["architecture_drift_lifecycle"] = module
    spec.loader.exec_module(module)
    return module


def _card(tmp_path: Path, body: str) -> None:
    cards = tmp_path / "docs" / "scene-cards"
    cards.mkdir(parents=True, exist_ok=True)
    (cards / "sample.yaml").write_text(
        "---\ntitle: Sample\n---\nschema: scene-card/v1\n" + body, encoding="utf-8"
    )


def test_routine_card_is_not_warned_for_missing_promotion_evidence(tmp_path, monkeypatch) -> None:
    """恒警的那条：routine 卡没有 promotion_evidence 不得被报。"""
    mod = _load()
    _card(
        tmp_path,
        "lifecycle: routine\nbet: BET-Y1Q4-T8-04\nfalsifier: \"若 shadow 无触发则无价值\"\n"
        "activation: active\n",
    )
    monkeypatch.setattr(mod, "REPO", tmp_path)
    assert mod.check_lifecycle_drift() == []


def test_canonical_error_is_reported(tmp_path, monkeypatch) -> None:
    """委托后仍要有真判据：lifecycle 不在 5 级内 ⇒ 报。"""
    mod = _load()
    _card(tmp_path, "lifecycle: bogus\nbet: BET-1\nfalsifier: f\n")
    monkeypatch.setattr(mod, "REPO", tmp_path)
    warnings = mod.check_lifecycle_drift()
    assert any("lifecycle" in w for w in warnings), warnings


def test_missing_required_field_is_reported(tmp_path, monkeypatch) -> None:
    """反例保护：缺 bet（canonical 必填）⇒ 仍要报，否则这道检查就空转了。"""
    mod = _load()
    _card(tmp_path, "lifecycle: routine\nfalsifier: f\n")
    monkeypatch.setattr(mod, "REPO", tmp_path)
    warnings = mod.check_lifecycle_drift()
    assert any("bet" in w for w in warnings), warnings
