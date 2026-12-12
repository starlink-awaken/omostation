"""`check-mcptool-impl-drift` 的判据与仪器缺件语义。

缺陷一 (2026-12-13 实证, 回归): `detect_drift()` 只返回 `declared_count` /
`implemented_count`, **没有** `decl_no_impl` / `impl_no_decl` —— 而这两个键是
`build_report()` 与 `main()` 判定 drift、算 total、决定退出码的**唯一依据**。
缺了它们, 探针恒报「一致 / Total 0」且恒 exit 0, 正是该函数 docstring 自己警告过的
失效模式 (2026-09-25 #4277 回归)。

根因: `24abb5482` (#4308, 一个捆绑很多无关改动的大 PR) 顺手删掉了那两行。

缺陷二 (同批): `load_implemented_tools()` 把「实现探测命令跑不起来」当成「0 实现」。
cron 的临时 worktree 里 `projects/cockpit` 未检出 ⇒ `uv run --project ... cockpit
mcp --list-tools` 失败 ⇒ implemented=0 被写进跟踪注册表 (PR #6155), 而
`consistent` 因为缺陷一仍为 true ⇒ 报告自相矛盾。

这里的用例全部 hermetic: 不打真命令、不读子模块。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "bin" / "ssot" / "check-mcptool-impl-drift.py"


def _load():
    spec = importlib.util.spec_from_file_location("mcptool_impl_drift", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["mcptool_impl_drift"] = module
    spec.loader.exec_module(module)
    return module


MODULE = _load()


@pytest.fixture()
def stub_tools(monkeypatch):
    """按 server 注入声明集与实现集, 不打真命令。"""

    def _install(declared: dict[str, set[str]], implemented: dict[str, set[str]]):
        monkeypatch.setattr(MODULE, "load_declared_tools", lambda: declared)
        monkeypatch.setattr(
            MODULE,
            "load_implemented_tools",
            lambda server: implemented.get(server, set()),
        )

    return _install


def test_detect_drift_reports_both_directions(stub_tools) -> None:
    """声明无实现 / 实现无声明都要点名 —— 这是判定的唯一依据。"""
    stub_tools(
        {"COCKPIT": {"a", "b"}, "AGORA": set()},
        {"COCKPIT": {"a", "c"}},
    )
    drift = MODULE.detect_drift()
    cockpit = drift["COCKPIT"]
    assert cockpit["declared_count"] == 2
    assert cockpit["implemented_count"] == 2
    assert cockpit["decl_no_impl"] == ["b"]
    assert cockpit["impl_no_decl"] == ["c"]


def test_detect_drift_clean_when_sets_equal(stub_tools) -> None:
    stub_tools({"COCKPIT": {"a", "b"}, "AGORA": set()}, {"COCKPIT": {"a", "b"}})
    cockpit = MODULE.detect_drift()["COCKPIT"]
    assert cockpit["decl_no_impl"] == []
    assert cockpit["impl_no_decl"] == []


def test_agora_still_skipped(stub_tools) -> None:
    """AGORA 是显式跳过 (source_extract 噪音), 不该因为改动被拖进来。"""
    stub_tools({"COCKPIT": {"a"}, "AGORA": {"x"}}, {"COCKPIT": {"a"}, "AGORA": set()})
    assert "AGORA" not in MODULE.detect_drift()


def test_build_report_marks_inconsistent_and_names_the_tools(stub_tools) -> None:
    stub_tools({"COCKPIT": {"a", "b"}, "AGORA": set()}, {"COCKPIT": {"a"}})
    report = MODULE.build_report(MODULE.detect_drift())
    assert "consistent: false" in report, report
    assert "- b" in report or "b" in report.split("declared_only")[1][:200], report


def test_main_exit_code_is_1_on_drift(stub_tools, monkeypatch, capsys) -> None:
    """牙齿: 有 drift 必须 rc=1 —— 旧实现这里恒 0 (门禁失明)。"""
    stub_tools({"COCKPIT": {"a", "b"}, "AGORA": set()}, {"COCKPIT": {"a"}})
    monkeypatch.setattr(sys, "argv", ["check-mcptool-impl-drift.py", "--json"])
    assert MODULE.main() == 1
    capsys.readouterr()


def test_main_exit_code_is_0_when_clean(stub_tools, monkeypatch, capsys) -> None:
    stub_tools({"COCKPIT": {"a"}, "AGORA": set()}, {"COCKPIT": {"a"}})
    monkeypatch.setattr(sys, "argv", ["check-mcptool-impl-drift.py", "--json"])
    assert MODULE.main() == 0
    capsys.readouterr()


def test_main_exit_code_is_2_when_probe_command_fails(monkeypatch, capsys) -> None:
    """仪器缺件 (命令 rc!=0) ⇒ 2, 不是 0 (缺件≠干净) 也不是 1 (不是 drift)。"""

    class _Result:
        returncode = 1
        stdout = ""
        stderr = "error: Project directory 'projects/cockpit' does not exist"

    monkeypatch.setattr(MODULE, "load_declared_tools", lambda: {"COCKPIT": {"a"}, "AGORA": set()})
    monkeypatch.setattr(MODULE.subprocess, "run", lambda *a, **k: _Result())
    monkeypatch.setattr(sys, "argv", ["check-mcptool-impl-drift.py", "--json"])
    assert MODULE.main() == 2
    assert "FATAL" in capsys.readouterr().err


def test_main_exit_code_is_2_when_command_missing(monkeypatch, capsys) -> None:
    """`uv` 不在 PATH (cron 默认 PATH) ⇒ 同样是仪器缺件。"""

    def _boom(*args, **kwargs):
        raise FileNotFoundError("uv")

    monkeypatch.setattr(MODULE, "load_declared_tools", lambda: {"COCKPIT": {"a"}, "AGORA": set()})
    monkeypatch.setattr(MODULE.subprocess, "run", _boom)
    monkeypatch.setattr(sys, "argv", ["check-mcptool-impl-drift.py", "--json"])
    assert MODULE.main() == 2
    assert "FATAL" in capsys.readouterr().err
