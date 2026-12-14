#!/usr/bin/env python3
"""gen-architecture-diagrams.py `--check` 的漂移判定用例。

背景: `--check` 比的是「渲染时刻的产物」与「盘上跟踪的产物」。盘上那份的
frontmatter `last-reviewed:` 由 `build_md` 写成运行日 `date.today()` ⇒ 每个日期
翻转日都比出「漂移」(#6201 修过一次, 次日复发)。判据必须只比**结构**, 不比日期。

本文件不读宿主状态: 只测 `_normalize_for_check` 这一个纯函数。
"""

from __future__ import annotations

import importlib.util
import pathlib

MOD_PATH = pathlib.Path(__file__).resolve().parents[2] / "bin" / "ssot" / "gen-architecture-diagrams.py"


def _mod():
    spec = importlib.util.spec_from_file_location("gen_architecture_diagrams", MOD_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _md(last_reviewed: str, body: str = "body") -> str:
    return f"---\nowner: governance-team\nlast-reviewed: {last_reviewed}\n---\n\n# eCOS 架构块图\n\n{body}\n"


def test_last_reviewed_rollover_is_not_drift() -> None:
    """日期翻转不是漂移 —— 这正是 #6201 修完次日复发的形状。"""
    m = _mod()
    assert m._normalize_for_check(_md("2026-12-14")) == m._normalize_for_check(_md("2026-12-15"))


def test_render_stamp_is_not_drift() -> None:
    """HTML 侧的「生成于 <时刻>」同样不是漂移 (归一化保留原口径)。"""
    m = _mod()
    a = '<div class="meta">生成于 2026-12-14 22:23:27 · 由 x 生成</div><p>same</p>'
    b = '<div class="meta">生成于 2026-12-15 06:44:54 · 由 x 生成</div><p>same</p>'
    assert m._normalize_for_check(a) == m._normalize_for_check(b)


def test_real_content_change_is_still_drift() -> None:
    """结构变了必须仍判漂移 —— 否则归一化就是把判据抹成空转。"""
    m = _mod()
    assert m._normalize_for_check(_md("2026-12-14", "body A")) != m._normalize_for_check(
        _md("2026-12-15", "body B")
    )


def test_other_frontmatter_change_is_still_drift() -> None:
    """只有 `last-reviewed` 是易变字段; owner 等治理字段的变化仍要显形。"""
    m = _mod()
    a = "---\nowner: a\nlast-reviewed: 2026-12-14\n---\nbody\n"
    b = "---\nowner: b\nlast-reviewed: 2026-12-15\n---\nbody\n"
    assert m._normalize_for_check(a) != m._normalize_for_check(b)


def test_normalizer_is_not_a_no_op() -> None:
    """自证: 旧口径确实会因日期翻转报漂移 —— 否则第一条用例可能只是恒真。"""
    a = _md("2026-12-14")
    b = _md("2026-12-15")
    assert a != b, "两份文本必须逐字不同, 否则测不出「归一化抹掉了什么」"
    assert a.split("生成于 ")[0] != b.split("生成于 ")[0], "旧口径 (只切生成于) 会判漂移"
    m = _mod()
    assert m._normalize_for_check(a) == m._normalize_for_check(b)
    # 归一化不得把不相关的两份文本折成同一份
    assert m._normalize_for_check(a) != m._normalize_for_check(_md("2026-12-14", "other"))
