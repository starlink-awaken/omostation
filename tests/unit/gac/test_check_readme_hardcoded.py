"""check-readme-hardcoded 的计数判据自证 —— 真计数要抓, 序数/阈值不能抓。

缺陷背景 (2026-11-10 实测): COUNT_RE 旧式 `(\\d+)\\s*(个|条|项|…)` 把
CLAUDE.md 里两处**正常措辞**报成「硬编码计数」:
  · L54「如果命中 ≥1 条相关记录」—— 这是**阈值**, 不是「此处有多少个」
  · L98「（第 4 条 · 需求迭代强制 Workflow）」—— 这是**序数** (章节号)
误报会训练读者忽略这份报告, 于是真正的陈旧计数 (README 曾写「12 个 SSOT
文件」而 SSOT_FILES 实为 13 项) 也跟着被无视。

本测试钉住判据的两面: 真计数必须命中, 序数/阈值必须放过。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "bin" / "gac" / "check-readme-hardcoded.py"


@pytest.fixture()
def module():
    spec = importlib.util.spec_from_file_location("check_readme_hardcoded", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


TRUE_COUNTS = [
    "12 个 SSOT 文件的 SHA-256 变更追踪",
    "仓库有 30 个 agent",
    "共 8 项",
    "3 个 BET 已关闭",
]

FALSE_POSITIVES = [
    "如果命中 ≥1 条相关记录",
    "（第 4 条 · 需求迭代强制 Workflow）",
    "第4条",
    "≥ 3 项",
    "< 5 个 PR",
]


@pytest.mark.parametrize("text", TRUE_COUNTS)
def test_real_counts_are_caught(module, text: str) -> None:
    assert module.COUNT_RE.search(text), text


@pytest.mark.parametrize("text", FALSE_POSITIVES)
def test_ordinals_and_thresholds_are_not_counts(module, text: str) -> None:
    assert module.COUNT_RE.search(text) is None, text


def test_real_repository_is_clean(module) -> None:
    """真实仓库: README/CLAUDE.md 当前不该有硬编码计数/端口/陈旧日期。"""
    issues: list[dict] = []
    for name in ("README.md", "CLAUDE.md"):
        issues.extend(module.check_file(ROOT / name))
    assert issues == [], issues


def _stale_hits(module, path: Path) -> list[dict]:
    return [h for h in module.check_file(path) if h["kind"] == "stale-date"]


@pytest.mark.parametrize(
    ("age_days", "expected_stale"),
    [
        (0, False),
        (14, False),  # 边界: 判据是 `> 14`, 第 14 天不算陈旧
        (15, True),
        (40, True),
    ],
)
def test_stale_threshold_is_relative_to_utc_now(module, tmp_path: Path, age_days: int, expected_stale: bool) -> None:
    """陈旧判据必须相对 now 派生 —— 写死日期 × 相对窗口就是时钟炸弹。

    这条同时是自证: 15 天那行必须命中, 否则上面的 `test_real_repository_is_clean`
    只会在真实文档偶然陈旧时才红, 判据本身没被钉住。
    """
    import datetime as dt

    day = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=age_days)
    f = tmp_path / f"readme-{age_days}.md"
    f.write_text(f"---\nlast_updated: {day.isoformat()}\n---\n", encoding="utf-8")
    assert bool(_stale_hits(module, f)) is expected_stale, (age_days, expected_stale)


def test_staleness_reading_is_timezone_independent(module, tmp_path: Path, monkeypatch) -> None:
    """同一份文件在 UTC+14 与 UTC-11 下读数必须一致。

    判据用本地 `date.today()` 时, 14 天的陈旧阈值会在不同时区差一天 ——
    实测 2026-12-09: 本机(UTC+8)已判 README 陈旧, CI(UTC)同一天仍算 14 天以内。
    取 15 天前的日期: UTC 口径两地都判陈旧; 本地口径 Kiritimati(+14) 判 16 天(陈旧)、
    Midway(-11) 判 14 天(不陈旧) ⇒ 读数分裂。
    """
    import datetime as dt
    import time

    if not hasattr(time, "tzset"):
        pytest.skip("本机无 time.tzset (非 POSIX), 时区缝测不了")
    day = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=15)
    f = tmp_path / "readme-tz.md"
    f.write_text(f"---\nlast_updated: {day.isoformat()}\n---\n", encoding="utf-8")

    # 两个时区的「今天」只在一天的一部分时间里不同 (日期差随当前时刻在 0/1 间变)。
    # 不先探测, 本用例会退化成「按运行时刻决定结果」的假绿 (AGENTS.md §7③ 的形状)。
    utc_day = dt.datetime.now(dt.timezone.utc).date()
    local_days = {}
    for tz in ("Pacific/Kiritimati", "Pacific/Midway"):
        monkeypatch.setenv("TZ", tz)
        time.tzset()
        local_days[tz] = dt.date.today()
    if len(set(local_days.values()) | {utc_day}) < 2:
        pytest.skip(f"此刻各时区日期相同, 时区缝测不出东西: {local_days} vs UTC {utc_day}")

    readings = []
    for tz in ("Pacific/Kiritimati", "Pacific/Midway"):
        monkeypatch.setenv("TZ", tz)
        time.tzset()
        readings.append(bool(_stale_hits(module, f)))
    monkeypatch.undo()
    time.tzset()
    assert readings[0] == readings[1], f"时区不同读数不同 ⇒ 判据用了本地日期: {readings}"
