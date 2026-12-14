#!/usr/bin/env python3
"""check-pitfalls-index.py 的 hermetic 单测 (BET-Y2Q4-T10-346).

全部用 tmp_path 造 AGENTS.md / docs/pitfalls.md, 不读真实仓 —— 用例断言 host
运行态 = 结构性失明 (docs/pitfalls.md「用例断言 host 运行态」)。
"""

from __future__ import annotations

import datetime
import importlib.util
import pathlib

MOD_PATH = pathlib.Path(__file__).resolve().parents[2] / "bin" / "gac" / "check-pitfalls-index.py"


def _mod():
    spec = importlib.util.spec_from_file_location("check_pitfalls_index", MOD_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _tree(tmp_path, agents_rows, body_entries, *, with_body=True):
    ws = tmp_path / "ws"
    (ws / "docs").mkdir(parents=True)
    agents = "# Head\n\n## 7. Common Pitfalls\n\n| 条目 |\n|---|\n"
    agents += "".join(f"| {r} |\n" for r in agents_rows)
    agents += "\n## 8. Testing\n"
    (ws / "AGENTS.md").write_text(agents, encoding="utf-8")
    if with_body:
        (ws / "docs" / "pitfalls.md").write_text(
            "# Body\n\n" + "".join(f"- **{e}**：证据\n" for e in body_entries), encoding="utf-8"
        )
    return ws


def test_all_phrases_hit(tmp_path):
    m = _mod()
    ws = _tree(tmp_path, ["「甲形状」 · 「乙形状」"], ["甲形状（2026-01-01 实测）", "乙形状"])
    r = m.check(ws)
    assert r["error"] is None
    assert (r["total"], r["dead"], r["hittable"], r["body_entries"]) == (2, 0, 2, 2)
    assert r["ok"] is True
    assert m.should_block(r, datetime.date.today(), strict=False) is False


def test_paraphrase_counts_dead_and_escalates(tmp_path):
    m = _mod()
    ws = _tree(tmp_path, ["「改写后的说法」"], ["原判据的完整条首原文（2026-01-01 实测）"])
    r = m.check(ws)
    assert r["ok"] is False and r["dead"] == 1
    assert r["dead_list"][0]["phrase"] == "改写后的说法"
    assert r["dead_list"][0]["line"] > 0
    assert m.should_block(r, datetime.date(2026, 11, 11), strict=False) is False
    assert m.should_block(r, m.ENFORCE_AFTER, strict=False) is True
    assert m.should_block(r, datetime.date(2026, 11, 11), strict=True) is True


def test_literally_equal_but_whitespace_different_is_dead(tmp_path):
    m = _mod()
    ws = _tree(tmp_path, ["「判据 A · 判据 B」"], ["判据 A 判据 B"])
    r = m.check(ws)
    assert r["dead"] == 1


def test_missing_body_file_is_instrument_error_not_green(tmp_path):
    m = _mod()
    ws = _tree(tmp_path, ["「甲」"], ["甲"], with_body=False)
    r = m.check(ws)
    assert r["error"].startswith("missing_required_files:")
    assert r["ok"] is False and r["total"] == 0
    assert m.should_block(r, datetime.date(2026, 11, 11), strict=False) is True


def test_section_without_table_phrases_is_instrument_error(tmp_path):
    m = _mod()
    ws = _tree(tmp_path, ["散文里提到「甲」但不进表"], ["甲"])
    (ws / "AGENTS.md").write_text(
        "# Head\n\n## 7. Common Pitfalls\n\n只有散文「甲」，没有表行。\n\n## 8. Testing\n",
        encoding="utf-8",
    )
    r = m.check(ws)
    assert r["error"].startswith("index_section_not_found:")
    assert m.should_block(r, datetime.date(2026, 11, 11), strict=False) is True


def test_code_spans_and_fullwidth_brackets_are_matched_verbatim(tmp_path):
    m = _mod()
    phrase = "`git grep <rev>` 的输出行带 `rev:path` 前缀 —— 按路径前缀分类的复算会静默全 0"
    ws = _tree(tmp_path, [f"「{phrase}」"], [phrase + "（2026-11-09 实测）"])
    r = m.check(ws)
    assert (r["total"], r["dead"]) == (1, 0)


def test_main_honors_enforce_after_flag(tmp_path, capsys):
    """`--enforce-after` 必须真的参与判定, 不能只是「解析了、打印了」。

    修前 `main()` 把该 flag 解析进 `args.enforce_after` 却只用于打印,
    `should_block` 读的是模块常量 ⇒ 传「明天」与「昨天」得到同一个 blocking。
    本仓 pitfall 明确要求: 每个带期限的门禁都必须能用显式日期参数复算。
    """
    import json

    m = _mod()
    ws = _tree(tmp_path, ["「改写后的说法」"], ["原判据的完整条首原文（2026-01-01 实测）"])
    today = datetime.datetime.now(datetime.timezone.utc).date()
    future = (today + datetime.timedelta(days=1)).isoformat()
    past = (today - datetime.timedelta(days=1)).isoformat()

    assert m.main(["--workspace", str(ws), "--json", "--enforce-after", future]) == 0
    assert json.loads(capsys.readouterr().out)["blocking"] is False
    assert m.main(["--workspace", str(ws), "--json", "--enforce-after", past]) == 1
    assert json.loads(capsys.readouterr().out)["blocking"] is True


def test_default_now_is_timezone_independent(tmp_path, monkeypatch, capsys):
    """默认 `now` 取 UTC —— 否则「哪天翻阻断」随机器时区漂移。

    **为什么先探测再断言**: 两个时区的「今天」只在一天的一部分时间里不同
    (Kiritimati=UTC+14 与 Midway=UTC-11 的日期差随当前时刻在 0/1 之间变)。
    不加这个前置探测, 用例会退化成「按运行时刻决定结果」的假绿 ——
    正是本仓 AGENTS.md §7③ 点名的那种形状。

    探测通过(至少两个日期不同)后, 取 `--enforce-after = UTC 今天`:
    UTC 口径下判定恒为 blocking; 若实现用本地日期, 那个日期更早的时区会给出
    advisory ⇒ 读数分裂。
    """
    import json
    import time

    if not hasattr(time, "tzset"):
        import pytest

        pytest.skip("本机无 time.tzset (非 POSIX), 时区缝测不了")

    m = _mod()
    ws = _tree(tmp_path, ["「改写后的说法」"], ["原判据的完整条首原文（2026-01-01 实测）"])
    utc_today = datetime.datetime.now(datetime.timezone.utc).date()
    local_dates = {}
    for tz in ("Pacific/Kiritimati", "Pacific/Midway"):
        monkeypatch.setenv("TZ", tz)
        time.tzset()
        local_dates[tz] = datetime.date.today()
    if len(set(local_dates.values()) | {utc_today}) < 2:
        import pytest

        pytest.skip(f"此刻各时区日期相同, 时区缝测不出东西: {local_dates} vs UTC {utc_today}")

    verdicts = []
    for tz in ("Pacific/Kiritimati", "Pacific/Midway"):
        monkeypatch.setenv("TZ", tz)
        time.tzset()
        m.main(["--workspace", str(ws), "--json", "--enforce-after", utc_today.isoformat()])
        verdicts.append(json.loads(capsys.readouterr().out)["blocking"])
    monkeypatch.undo()
    time.tzset()
    assert verdicts[0] == verdicts[1] is True, f"时区不同读数不同 ⇒ 用了本地日期: {verdicts}"


def _tree_table(tmp_path, table, body_entries, *, with_body=True):
    ws = tmp_path / "ws"
    (ws / "docs").mkdir(parents=True)
    (ws / "AGENTS.md").write_text(
        "# Head\n\n## 7. Common Pitfalls\n\n" + table + "\n## 8. Testing\n",
        encoding="utf-8",
    )
    if with_body:
        (ws / "docs" / "pitfalls.md").write_text(
            "# Body\n\n" + "".join(f"- **{e}**：证据\n" for e in body_entries), encoding="utf-8"
        )
    return ws


def test_ragged_row_is_reported_and_blocks_even_before_enforce_date(tmp_path):
    """数据行单元格多于表头 ⇒ GFM 静默丢弃多余内容 (0.29-gfm §4.10), 立即阻断。

    这是检测器的合成违规样本: 没有它, 「形状判据」可能只是没命中 (空绿)。
    """
    m = _mod()
    ws = _tree_table(
        tmp_path,
        "| 簇 | 条目 |\n|---|---|\n| 「甲」 | 正常 |\n| 「乙」 | 多出的 | 单元格 |",
        ["甲", "乙"],
    )
    r = m.check(ws)
    assert r["ragged"] == [{"line": 8, "cells": 3, "expected": 2}]
    assert r["ok"] is False
    future = (datetime.date.today() + datetime.timedelta(days=30)).isoformat()
    assert m.should_block(r, datetime.date.today(), strict=False, enforce_after=future) is True


def test_escaped_pipe_inside_code_span_is_content_not_separator(tmp_path):
    """`\\|` 是表格内字面管道的转义, 不得把一行切成两列。"""
    m = _mod()
    ws = _tree_table(
        tmp_path,
        "| 簇 | 条目 |\n|---|---|\n| 「甲」 | 形如 `A \\| tee` 的代码 |",
        ["甲"],
    )
    r = m.check(ws)
    assert r["ragged"] == []
    assert (r["total"], r["dead"]) == (1, 0)


def test_each_table_is_checked_against_its_own_header_width(tmp_path):
    """多张表各自比自己的表头 —— 否则第二张表会被第一张的表宽误判。"""
    m = _mod()
    ws = _tree_table(
        tmp_path,
        "| 簇 | 条目 |\n|---|---|\n| 「甲」 | 正常 |\n\n散文一行。\n\n"
        "| 列A | 列B | 列C |\n|---|---|---|\n| 「乙」 | 正常 | 第三列 |",
        ["甲", "乙"],
    )
    r = m.check(ws)
    assert r["ragged"] == []
    assert r["tables"] == [
        {"header_cells": 2, "rows": 1},
        {"header_cells": 3, "rows": 1},
    ]
