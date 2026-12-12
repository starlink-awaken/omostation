#!/usr/bin/env python3
"""generate-docs-index: ephemeral 缺日期必须报「未测」, 不能静默通过 (hermetic)。

债 `DOC-INDEX-EPHEMERAL-FRESHNESS-FIELD-MISMATCH`：过期判据只读 `last_updated`,
于是**两个字段都没有**的 ephemeral 文档被整条跳过 —— 读数与「没问题」同形。
判据的判准写得很清楚：「缺字段时报『未测』还是静默通过」。

这里**不改判定语义**（加 `last-reviewed` 兜底会把命中从 8 抬到 231, 多数落在
只靠目录位置表达归档的面上, 需先定「归档」判据）—— 只把跳过变成显式计数。
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MOD_PATH = ROOT / "bin" / "ssot" / "generate-docs-index.py"

_spec = importlib.util.spec_from_file_location("generate_docs_index_unmeasured", MOD_PATH)
assert _spec and _spec.loader
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)


def _doc(**over) -> dict:
    base = {
        "path": "x.md",
        "type": "ephemeral",
        "status": "active",
        "last_updated": "2020-01-01",  # 远超 90 天
        "last-reviewed": None,
        "owner": "governance-team",
        "source": None,
    }
    base.update(over)
    return base


def test_counts_ephemeral_without_last_updated() -> None:
    files = [
        _doc(path="a.md", last_updated=None),          # 判不了
        _doc(path="b.md", last_updated="2020-01-01"),  # 判得了 (过期)
        _doc(path="c.md", status="archived", last_updated=None),  # 终态, 不在范围内
        _doc(path="d.md", type="ssot", last_updated=None),        # 非 ephemeral
    ]
    assert mod.count_unmeasured_ephemeral(files) == 1


def test_zero_when_all_have_dates() -> None:
    assert mod.count_unmeasured_ephemeral([_doc(last_updated="2026-01-01")]) == 0
    assert mod.count_unmeasured_ephemeral([]) == 0


def test_semantics_unchanged_dateless_is_not_an_issue() -> None:
    """计数走单独通道: 缺日期**不得**变成 issue (那会让 --check 当场恒红)。"""
    assert mod.check_compliance([_doc(last_updated=None)]) == []


def test_summary_prints_unmeasured(monkeypatch, capsys) -> None:
    """总结行要带「未判定」计数, 否则「合规问题: N」会被读成「其余都合规」。

    真跑 main(): 注入一份缺 last_updated 的 ephemeral, 断言提示出现在 --check 输出里
    (按构造就绿的断言不算 —— 必须是被测代码自己打印出来的)。
    """
    monkeypatch.setattr(mod, "scan_md_files", lambda: [_doc(path="a.md", last_updated=None)])
    monkeypatch.setattr(mod, "find_orphans", lambda files: [])
    monkeypatch.setattr(sys, "argv", ["generate-docs-index.py", "--check"])
    try:
        mod.main()
    except SystemExit as exc:  # FAIL 路径会 exit 1; PASS 路径直接 return
        assert exc.code in (0, None), exc.code
    out = capsys.readouterr().out
    assert "1 份 ephemeral 无 last_updated" in out, out
    assert "未判定" in out, out


def test_summary_quiet_when_all_measured(monkeypatch, capsys) -> None:
    """反面: 全都有日期时不得打印「未判定」提示。"""
    fresh = datetime.now().strftime("%Y-%m-%d")  # 相对 now, 不做时钟炸弹
    monkeypatch.setattr(mod, "scan_md_files", lambda: [_doc(last_updated=fresh)])
    monkeypatch.setattr(mod, "find_orphans", lambda files: [])
    monkeypatch.setattr(sys, "argv", ["generate-docs-index.py", "--check"])
    try:
        mod.main()
    except SystemExit as exc:
        assert exc.code in (0, None), exc.code
    assert "未判定" not in capsys.readouterr().out
