#!/usr/bin/env python3
"""SSOT 保鲜的「龄」必须用 frontmatter 日期算, 不能用检出时刻 (mtime)。

`check_compliance` 的 SSOT 分支原先是: `has_date = last_updated or last-reviewed`
(有日期即可), 但**龄**取 `md.stat().st_mtime`。mtime 是**检出时刻** ——
干净检出上恒等于「今天」⇒ `[SSOT-STALE]` 这条判据**结构性恒不响**;
换到旧检出上又会整片假红。与本仓 pitfall「SSOT 年龄来自内容而非 checkout 的
mtime」同族。

实测 (2026-12-15, origin/main, 1784 份 SSOT): 两种基准**当天都得 0** —— 所以这次
改动**不产生任何新红**, 修的是「判据能不能响」而不是今天的读数。
"""

from __future__ import annotations

import importlib.util
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MOD_PATH = ROOT / "bin" / "ssot" / "generate-docs-index.py"

_spec = importlib.util.spec_from_file_location("generate_docs_index_ssot_age", MOD_PATH)
assert _spec and _spec.loader
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)


def _ssot(path: str, *, last_updated: str, mtime: str) -> dict:
    return {
        "path": path,
        "type": "ssot",
        "owner": "governance-team",
        "source": "x",
        "status": "active",
        "last_updated": last_updated,
        "last-reviewed": None,
        "mtime": mtime,
        "lines": 1,
        "size": 1,
        "md5": "0" * 32,
    }


def test_stale_by_frontmatter_date_is_reported_even_when_checkout_is_fresh() -> None:
    """frontmatter 日期超期、检出时刻很新 ⇒ 必须报 (旧基准这里恒不响)。"""
    old = "2020-01-01"
    fresh = datetime.now().strftime("%Y-%m-%d")
    issues = mod.check_compliance([_ssot("old.md", last_updated=old, mtime=fresh)])
    assert any(i.startswith("[SSOT-STALE]") and "old.md" in i for i in issues), issues


def test_fresh_frontmatter_date_is_not_reported_even_when_checkout_is_old() -> None:
    """反面: frontmatter 日期新鲜、检出时刻很旧 ⇒ 不得报。

    这条同时是**变异对照**: 把龄的基准换回 `mtime`, 上一条会失败而这一条仍绿 ——
    即两条一起才钉住「基准是 frontmatter」, 而不是「有没有报」。
    """
    fresh = datetime.now().strftime("%Y-%m-%d")
    old = "2020-01-01"
    issues = mod.check_compliance([_ssot("new.md", last_updated=fresh, mtime=old)])
    assert not any("[SSOT-STALE]" in i for i in issues), issues


def test_last_reviewed_also_satisfies_the_age_check() -> None:
    """`last-reviewed` 与 `last_updated` 同为日期来源 (has_date 口径不变)。"""
    old = (datetime.now() - timedelta(days=mod.SSOT_LIFESPAN_DAYS + 5)).strftime("%Y-%m-%d")
    doc = _ssot("reviewed.md", last_updated="", mtime=datetime.now().strftime("%Y-%m-%d"))
    doc["last-reviewed"] = old
    issues = mod.check_compliance([doc])
    assert any("[SSOT-STALE]" in i and "reviewed.md" in i for i in issues), issues
