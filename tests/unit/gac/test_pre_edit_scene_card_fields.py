"""pre-edit-architecture 的场景卡检查不得要求 `domain` / `promotion_evidence`。

背景（2026-12-14 实测）：该检查原先要求每张场景卡都有 `domain:`，并对
assisted/supervised/routine 额外要求 `promotion_evidence:`。这两个字段**不是
canonical 契约字段** —— BET-Y1Q4-T7-08 retro: 「不要通过批量补写 `domain` 或
`promotion_evidence` 修复场景卡; registry 必须继续委托 canonical lifecycle
contract」。

实测：70 张卡**全部**缺 `domain` ⇒ 那条要求会让任何场景卡编辑都被它拦下。
（该脚本不是合法 git hook 名，由 `harness-ci.yml` 的 CI 平面手动驱动。）
"""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HOOK = ROOT / ".githooks" / "pre-edit-architecture.sh"
CARD = ROOT / "docs" / "scene-cards" / "agora-bos-gateway.yaml"


def _run(card: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(HOOK), str(card.relative_to(ROOT))],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    )


def test_routine_card_without_domain_or_promotion_evidence_passes() -> None:
    """真卡（`lifecycle: routine`，无 `domain` / `promotion_evidence`）必须放行。"""
    assert CARD.is_file(), "前提变了: 该场景卡不在了"
    text = CARD.read_text(encoding="utf-8")
    assert "lifecycle: routine" in text
    assert "domain:" not in text
    assert "promotion_evidence:" not in text

    result = _run(CARD)
    assert result.returncode == 0, result.stderr


def test_missing_lifecycle_is_still_blocked() -> None:
    """反例保护：`lifecycle` 仍是真必填 —— 缺了必须拦，否则这道检查就空转了。

    脚本以 `git rev-parse --show-toplevel` 定根，所以合成卡必须落在仓内
    （用完即删，不留在工作树里）。
    """
    card = ROOT / "docs" / "scene-cards" / "_tmp_no_lifecycle_case.yaml"
    card.write_text(
        "title: x\nschema: scene-card/v1\nbet: BET-1\nfalsifier: f\n", encoding="utf-8"
    )
    try:
        result = _run(card)
        assert result.returncode != 0, result.stderr
        assert "lifecycle" in result.stderr
    finally:
        card.unlink(missing_ok=True)
