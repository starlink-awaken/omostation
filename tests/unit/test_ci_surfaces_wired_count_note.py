"""`wired_tools` 计数偏低时必须说明原因（缺生可见）。

缺陷（2026-11-11 自证）：`wired_tools` 来自 `_discover_wiring()` 扫出的
workflow 文本 + sgf-policy。子模块未 init 的检出里 sgf-policy 缺席 ⇒ 计数
**静默偏低**：同一份 `ci-surfaces.yaml`（154 面）在两种检出上读出
`wired=147`（有 sgf-policy）与 `wired=95`（无）。旧实现只打印数字，读者会把
「计数低」读成「这 59 个工具没接线」，而它们其实经 `gac-local-gate.py` 执行。

判据：`--check`/默认输出在 sgf-policy 缺席时显式说明计数偏低。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "bin" / "gac" / "check-ci-surfaces.py"


def _load():
    spec = importlib.util.spec_from_file_location("ci_surfaces_probe", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = _load()


def _run(monkeypatch, capsys, policy_present: bool) -> str:
    monkeypatch.setattr(MODULE, "_sgf_policy_present", lambda: policy_present)
    monkeypatch.setattr(sys, "argv", ["check-ci-surfaces.py"])
    MODULE.main()
    return capsys.readouterr().out


def test_note_printed_when_policy_absent(monkeypatch, capsys) -> None:
    """sgf-policy 缺席时必须说明 wired_tools 偏低，否则计数被误读成「未接线」。"""
    out = _run(monkeypatch, capsys, policy_present=False)
    assert "sgf-policy.yaml 缺席" in out, f"缺席时未提示: {out}"
    assert "计数偏低" in out, out


def test_no_note_when_policy_present(monkeypatch, capsys) -> None:
    """反过来：policy 在位时不得误导性地提示计数偏低。"""
    out = _run(monkeypatch, capsys, policy_present=True)
    assert "sgf-policy.yaml 缺席" not in out, f"policy 在位却提示缺席: {out}"


def test_unwired_entries_are_named_not_just_counted() -> None:
    """未接线的登记项必须**点名**, 不能只给 `wired=N/M`。

    缺陷形状 (2026-11-23): 总结行报 `wired=144/158` 而 `error_count=0`
    ⇒ 「哪 14 条没接」要人自己去差集, 而「CI 平面干净」这句会盖住它。
    点名时每条带上**它自己声明的 workflow** —— 多数正是「声明了 workflow
    但该 workflow 不跑 ci-check-runner」这种声明与执行面不符。
    """
    report = MODULE.check_ci_surfaces()
    unwired = report["unwired_tools"]
    assert report["unwired_count"] == len(unwired), (report["unwired_count"], len(unwired))
    assert all(row["tool"] for row in unwired), unwired
    # 点名的必须**确实**不在接线集里 —— 否则点名本身就是假绿
    wiring = MODULE._discover_wiring()
    for row in unwired:
        assert row["tool"] not in wiring, row
    # 总结行要带上计数, 否则等于没点名
    assert "unwired=" in _summary_line()


def _summary_line() -> str:
    """总结行由 `main()` 打印 (check_ci_surfaces() 只返回 dict), 故按 CLI 路径取。"""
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
    for line in buf.getvalue().splitlines():
        if line.startswith("SSOT:"):
            return line
    return ""


def test_unwired_split_separates_declared_none_from_real_gaps() -> None:
    """`unwired` 必须拆成「声明无 CI 平面」与「声明了但没接」两类。

    缺陷形状 (债 CI-SURFACES-FALSE-WIRING-BLIND-SPOTS 盲点三): 单一 `unwired`
    计数把两类混在一起, 而总结行旁边印着「✅ CI 平面干净」——
    2026-12-10 实测 14 条**全部**是 `workflow: (none)`, 读数却与
    「14 个工具漏接线」同形。

    牙齿: 两个计数由**独立复算**得出 (不读被测代码的那个数), 所以把分类器改成
    「恒 0」或「两类互换」都会当场红。
    """
    report = MODULE.check_ci_surfaces()
    rows = report["unwired_tools"]
    recomputed_none = sum(
        1 for row in rows if not row["declared_workflow"] or row["declared_workflow"] == "(none)"
    )
    assert report["declared_none_count"] == recomputed_none, (report["declared_none_count"], recomputed_none)
    assert report["declared_missing_count"] == len(rows) - recomputed_none
    assert report["declared_none_count"] + report["declared_missing_count"] == report["unwired_count"]
    # 总结行必须同时带两个计数, 否则拆分不可见
    summary = _summary_line()
    assert "声明无 CI 平面=" in summary and "声明了但没接=" in summary, summary


def test_unwired_cron_entries_are_annotated() -> None:
    """cron 在跑的作业若落进未接线名单, 必须带 `[cron 登记在跑]` 标注。

    判据只扫 workflows + sgf-policy + gac-local-gate, **不扫 cron**; 不标注的话
    `log-rotate` 这类每天在跑的作业会被读成「从不运行」(2026-11-23 实测)。
    标注只陈述「cron 里出现过」, 不主张它是门禁。
    """
    report = MODULE.check_ci_surfaces()
    by_tool = {row["tool"]: row for row in report["unwired_tools"]}
    cron_names = MODULE._cron_registered_tools()
    assert "bin/ssot/log-rotate.py" in cron_names or any(
        "log-rotate" in name for name in cron_names
    ), "前提不成立: cron 登记面里找不到 log-rotate"
    for tool, row in by_tool.items():
        expect = tool in cron_names or Path(tool).name in cron_names
        assert row["cron_registered"] == expect, (tool, row)
