"""sgf-policy 缺席时, 「判不了接线」必须与「未接线」分开计数。

缺陷 (2026-12-12 实测): `unwired_rows` 只看 `wiring ∪ local_gate_tools`, 而
`wiring` 的一部分来自 ecos 子模块的 sgf-policy.yaml。子模块未 init 的检出里
那份文件不存在 ⇒ 声明 `workflow: gac-gate.yml` 的 sgf-policy gate 既不在
workflow 文本里、也不在 gac-local-gate.py 的字面命令表里, 于是被计成
「声明了但没接」。同一份 ci-surfaces.yaml 在两种检出上读出不同答案:

    有 sgf-policy: wired=160, declared_missing=0
    无 sgf-policy: wired=156, declared_missing=4   ← 那 4 条正是 sgf-policy 的 gate

而 2.4 节的 false-wiring 判定**早就**对同一形状做了回避 (policy 缺席时不下
结论)。两处下不同结论 = 读数取决于装置缺不缺件, 属「仪器缺席造成假读数」。

判据: 判不了的单列 `undetermined_*`, 不进 `declared_missing_count`。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "bin" / "gac" / "check-ci-surfaces.py"


def _load():
    spec = importlib.util.spec_from_file_location("ci_surfaces_undetermined", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = _load()


def test_classifier_positive_and_negative(monkeypatch) -> None:
    """分类器自证: 命中面与不命中面都要点得出, 否则「绿」可能只是没命中。"""
    monkeypatch.setattr(MODULE, "_sgf_policy_present", lambda: False)
    # 命中: 声明经 gac-local-gate 聚合派发 (gac-gate.yml 文本里有 gac-local-gate.py)
    assert MODULE._wiring_undeterminable("gac-gate.yml") is True
    # 不命中: 声明一个不聚合 sgf-policy 的 workflow
    assert MODULE._wiring_undeterminable("ci-lint.yml") is False
    # 不命中: 按定义没有 CI 平面
    assert MODULE._wiring_undeterminable("(none)") is False
    assert MODULE._wiring_undeterminable("") is False
    # 不命中: 声明的 workflow 文件不存在 (那是 false-wiring 警告的面, 不是判不了)
    assert MODULE._wiring_undeterminable("no-such-workflow.yml") is False
    # 不命中: policy 在位时仪器齐全, 没有什么判不了
    monkeypatch.setattr(MODULE, "_sgf_policy_present", lambda: True)
    assert MODULE._wiring_undeterminable("gac-gate.yml") is False


def test_undetermined_not_counted_as_missing() -> None:
    """判不了的不得进未接线计数 —— 否则读数与「工具没接线」同形。"""
    report = MODULE.check_ci_surfaces()
    undetermined = {row["tool"] for row in report["undetermined_tools"]}
    unwired = {row["tool"] for row in report["unwired_tools"]}
    assert not (undetermined & unwired), (undetermined & unwired)
    assert report["undetermined_count"] == len(undetermined)

    none_count = sum(
        1
        for row in report["unwired_tools"]
        if not row["declared_workflow"] or row["declared_workflow"] == "(none)"
    )
    assert report["declared_missing_count"] == len(unwired) - none_count
    assert report["declared_none_count"] + report["declared_missing_count"] == report["unwired_count"]


def test_undetermined_rows_are_exactly_the_aggregator_declared() -> None:
    """判不了的必须**确实**是「声明经 gac-local-gate 聚合派发」的那一类。

    独立复算 (不读被测代码的分类结果): 逐条读该 workflow 文本, 含
    `gac-local-gate.py` 才算。分类器若把别的条目也判成判不了, 这条会红。
    """
    if MODULE._sgf_policy_present():
        pytest.skip("本检出 sgf-policy 在位, 无判不了条目可验")
    report = MODULE.check_ci_surfaces()
    expected = set()
    # 候选面 = 未接线 + 判不了 (两者互补, 由分类器划分); 不是只读未接线一侧。
    for row in report["unwired_tools"] + report["undetermined_tools"]:
        declared = row["declared_workflow"]
        if not declared or declared == "(none)":
            continue
        text = (MODULE.WORKFLOWS_DIR / declared).read_text(encoding="utf-8", errors="ignore")
        if "gac-local-gate.py" in text:
            expected.add(row["tool"])
    assert {row["tool"] for row in report["undetermined_tools"]} == expected, (
        report["undetermined_tools"],
        expected,
    )


def test_summary_reports_undetermined(capsys) -> None:
    """总结行必须带判不了计数, 否则单列不可见。"""
    import contextlib
    import io
    import sys

    argv = sys.argv
    sys.argv = ["check-ci-surfaces.py"]
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            MODULE.main()
    finally:
        sys.argv = argv
    out = buf.getvalue()
    report = MODULE.check_ci_surfaces()
    if report["undetermined_count"]:
        assert "判不了" in out, out
    else:
        assert "判不了" not in out, out
