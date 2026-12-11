"""债台账 `lifecycle_state` 的词表基线 —— 分叉已登记，但不得**再长**。

发现（2026-12-11）：182 条里 `closed` 89 / **`resolved` 50** / `identified` 41 /
`in_progress` 2 —— **两个「已完成」词并存**，而消费侧各认各的：

| 消费侧 | 认的「已完成」 |
|---|---|
| `omo_debt_metrics.py:93` `TERMINAL_STATES` | `{closed, resolved}` |
| `omo_debt_metrics.py:178` `closed_item_ids` | 只认 `closed`（**同一文件内不一致**） |
| `omo_debt_lifecycle.py:231/233` | 只认 `closed` |
| `omo-debt close`（CLI 唯一写者） | 只写 `closed` |

`resolved` 的来源：`omo_debt_registry.py:155` 的 legacy 映射
（`payload.get("lifecycle_state") or payload.get("status")`）—— 旧 `status` 词泄漏进了
新字段；CLI 自己在 `:142` 就会剥掉越权的 legacy `status`。

**为什么本批不做归一**：`.omo/debt/items/**` 的写面属主是 `script:omo-debt`
（`write-owner-audit` 的 Principal B），手工批量改会被 pre-push 拦下（实测），
而 `omo-debt` CLI 没有「改 lifecycle_state」的动作（`reclassify` 改的是
dimension/subdimension）—— 正解是先 `bin/agent-workflow.py claim` 认领路径。
故此处只把**当前分叉钉成基线**：词表外的新词要点名，`resolved` 的条数被钉住
（归一落地时会看到它下降，而不是悄悄长出新词）。
"""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
ITEMS = ROOT / ".omo" / "debt" / "items"

# 源码侧出现过的状态词（`active`=io 默认、`identified`/`closed`=CLI 写、
# `scheduled`=lifecycle 写、`in_progress`/`mitigated`/`classified`=读侧集合）。
KNOWN = frozenset({"active", "identified", "in_progress", "mitigated", "scheduled", "closed", "classified"})
# 已登记的 legacy 分叉词（旧 `status` 残留）—— 允许存在，但条数被钉住。
LEGACY_KNOWN = frozenset({"resolved"})
# 2026-12-11 基线：`resolved` 50 条（全部带 `closed_at`，语义上就是已完成）。
RESOLVED_BASELINE = 50


def _states(items_dir: Path) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for p in sorted(items_dir.glob("*.yaml")):
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        out.append((p.name, str(d.get("lifecycle_state") or "")))
    return out


def _count_legacy(items_dir: Path, expected: int) -> list[str]:
    n = sum(1 for _, s in _states(items_dir) if s in LEGACY_KNOWN)
    if n == expected:
        return []
    return [
        f"legacy `resolved` 条数从 {expected} 变成 {n} —— "
        "要么是归一落地（把基线一起改掉），要么是又混进了旧 `status` 词"
    ]


def test_lifecycle_states_are_in_the_known_vocabulary() -> None:
    assert ITEMS.is_dir(), f"缺 {ITEMS}"
    states = _states(ITEMS)
    assert states, "一条都没读到 —— 判据空转"
    unknown = sorted({(f, s) for f, s in states if s and s not in (KNOWN | LEGACY_KNOWN)})
    assert unknown == [], f"出现词表外的 lifecycle_state: {unknown}"


def test_legacy_resolved_count_is_pinned() -> None:
    """`resolved` 的条数被钉成基线 —— 归一落地时它会下降，而不是悄悄长出新词。"""
    assert _count_legacy(ITEMS, RESOLVED_BASELINE) == []


def test_detector_is_not_a_no_op(tmp_path: Path) -> None:
    """合成违规自证：词表外的新词、以及 `resolved` 计数漂移，检测器都要点名。"""
    base = tmp_path / "items"
    base.mkdir()
    (base / "a.yaml").write_text("id: a\nlifecycle_state: closed\n", encoding="utf-8")
    assert _states(base) == [("a.yaml", "closed")]
    assert [s for _, s in _states(base) if s not in (KNOWN | LEGACY_KNOWN)] == []

    (base / "b.yaml").write_text("id: b\nlifecycle_state: identifed\n", encoding="utf-8")
    assert [s for _, s in _states(base) if s not in (KNOWN | LEGACY_KNOWN)] == ["identifed"], (
        "探测不到词表外的词"
    )
    assert _count_legacy(base, RESOLVED_BASELINE), "探测不到 legacy 计数漂移"

