#!/usr/bin/env python3
"""check-index-drift.py 工具路径判据的 hermetic 单测。

全部用 tmp_path 造 `docs/INDEX-TOOLS.md`, 不读真实仓 —— 用例断言 host 运行态
= 结构性失明 (docs/pitfalls.md「用例断言 host 运行态」)。

背景: INDEX-TOOLS.md 的 GaC/ADR/SSOT/MOF 四段工具表是 `gen-tools-index.py` 里的
**硬编码字面量**, 生成器漂移检查看不见它。2026-12-10 实测 8 条路径指向不存在
的脚本 (已删/已归档/改名/搬家), 而 `check_tools_index` 当时只查 4 个关键工具
名在不在文档里 —— 死路径一条也拦不住。本文件把那条判据钉住。
"""

from __future__ import annotations

import importlib.util
import pathlib

MOD_PATH = pathlib.Path(__file__).resolve().parents[2] / "bin" / "ssot" / "check-index-drift.py"

KEY_TOOLS = ("gac-local-gate.py", "agent-workflow.py", "doc-ssot-lint.py", "adr-coverage.py")


def _mod():
    spec = importlib.util.spec_from_file_location("check_index_drift", MOD_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _ws(tmp_path: pathlib.Path, body: str, *alive: str) -> pathlib.Path:
    """造一棵 tmp 工作区: 写入 INDEX-TOOLS.md, 并把 `alive` 里的路径物化。"""
    ws = tmp_path / "ws"
    (ws / "docs").mkdir(parents=True)
    (ws / "docs" / "INDEX-TOOLS.md").write_text(body, encoding="utf-8")
    for rel in alive:
        p = ws / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("", encoding="utf-8")
    return ws


def _doc(*rows: str) -> str:
    head = "| 工具 | 功能 | 调用方式 |\n|:-----|:-----|:---------|\n"
    return head + "".join(f"| {r} |\n" for r in rows) + "\nkey tools: " + ", ".join(KEY_TOOLS) + "\n"


def test_dead_tool_path_is_caught(tmp_path, monkeypatch, capsys):
    """合成违规样本: 表里出现磁盘上不存在的 `bin/**` 路径 ⇒ 判据必须红。

    这是检测器的自证 —— 没有它, 「绿」可能只是正则压根没命中。
    """
    m = _mod()
    ws = _ws(tmp_path, _doc(
        "gac-local-gate.py | 本地 gate | `python3 bin/gac/gac-local-gate.py`",
        "adr-coverage.py | ADR 编号 | `python3 bin/adr/adr-coverage.py`",
        "ghost-tool.py | 已删脚本 | `python3 bin/ssot/ghost-tool.py`",
    ), "bin/gac/gac-local-gate.py", "bin/adr/adr-coverage.py")
    monkeypatch.setattr(m, "WORKSPACE_ROOT", ws)

    assert m.check_tools_index() is False
    out = capsys.readouterr().out
    assert "bin/ssot/ghost-tool.py" in out
    # 活路径不得被顺手报死 —— 否则这条判据只是「什么都报」
    assert "    - bin/gac/gac-local-gate.py" not in out


def test_all_paths_present_passes(tmp_path, monkeypatch, capsys):
    """反例: 路径全部真实存在 ⇒ 绿。两侧都不共享失效模式 (真读磁盘)。"""
    m = _mod()
    ws = _ws(tmp_path, _doc(
        "gac-local-gate.py | 本地 gate | `python3 bin/gac/gac-local-gate.py`",
        "adr-coverage.py | ADR 编号 | `python3 bin/adr/adr-coverage.py`",
    ), "bin/gac/gac-local-gate.py", "bin/adr/adr-coverage.py")
    monkeypatch.setattr(m, "WORKSPACE_ROOT", ws)

    assert m.check_tools_index() is True, capsys.readouterr().out


def test_projects_paths_are_out_of_scope(tmp_path, monkeypatch, capsys):
    """`projects/**` 字面量不判 —— 它随子模块 init 状态缺席, 判它等于把
    「子模块没 checkout」读成「路径不存在」(「规则接线覆盖检查对子模块检出状态
    敏感」同族)。"""
    m = _mod()
    ws = _ws(tmp_path, _doc(
        "gac-local-gate.py | 本地 gate | `python3 bin/gac/gac-local-gate.py`",
        "某子仓工具 | 示例 | `python3 projects/does-not-exist/thing.py`",
    ), "bin/gac/gac-local-gate.py")
    monkeypatch.setattr(m, "WORKSPACE_ROOT", ws)

    assert m.check_tools_index() is True, capsys.readouterr().out


def test_archived_row_without_command_is_not_flagged(tmp_path, monkeypatch, capsys):
    """已归档条目按约定不写调用命令 (调用方式列是 `—`), 因此不产生死路径。"""
    m = _mod()
    ws = _ws(tmp_path, _doc(
        "gac-local-gate.py | 本地 gate | `python3 bin/gac/gac-local-gate.py`",
        "~~old-tool.py~~ | 已归档 (`bin/_archive/migrations/`) | —",
    ), "bin/gac/gac-local-gate.py")
    monkeypatch.setattr(m, "WORKSPACE_ROOT", ws)

    assert m.check_tools_index() is True, capsys.readouterr().out


def test_dead_tool_paths_dedupes_and_sorts():
    """纯函数面: 重复路径只报一次, 输出稳定排序 (判据可读性)。"""
    m = _mod()
    root = pathlib.Path("/nonexistent-root")
    content = "bin/z.py bin/a.py bin/z.py bin/a.py"
    assert m.dead_tool_paths(content, root) == ["bin/a.py", "bin/z.py"]


def _skills_doc(*rows: str) -> str:
    head = "| Skill | 用途 |\n|-------|------|\n"
    return "## 项目级 Skills (.agents/skills/)\n\n" + head + "".join(f"| {r} | {r} |\n" for r in rows)


def _ws_with_skills(tmp_path, monkeypatch, rows, tracked):
    m = _mod()
    ws = _ws(tmp_path, _doc(
        "gac-local-gate.py | 本地 gate | `python3 bin/gac/gac-local-gate.py`",
        "adr-coverage.py | ADR 编号 | `python3 bin/adr/adr-coverage.py`",
    ) + "\n" + _skills_doc(*rows), "bin/gac/gac-local-gate.py", "bin/adr/adr-coverage.py")
    monkeypatch.setattr(m, "WORKSPACE_ROOT", ws)
    monkeypatch.setattr(m, "tracked_skill_names", lambda root: tracked)
    return m


def test_skills_section_drift_is_caught(tmp_path, monkeypatch, capsys):
    """合成违规: 列了未跟踪 skill + 漏了被跟踪 skill ⇒ 判据必须红。

    这是 skills 判据的自证 —— 没有它, 「绿」可能只是正则压根没命中。
    """
    m = _ws_with_skills(tmp_path, monkeypatch, ["alpha", "ghost-skill"], ["alpha", "beta"])

    assert m.check_tools_index() is False
    out = capsys.readouterr().out
    assert "缺: ['beta']" in out
    assert "多 (未跟踪/本地符号链接): ['ghost-skill']" in out


def test_skills_section_matching_passes(tmp_path, monkeypatch, capsys):
    """反例: 段内集合与跟踪集一致 ⇒ 绿。两侧不共享失效模式 (真读 git)。"""
    m = _ws_with_skills(tmp_path, monkeypatch, ["beta", "alpha"], ["alpha", "beta"])

    assert m.check_tools_index() is True, capsys.readouterr().out


def test_skills_check_skipped_when_git_unreadable(tmp_path, monkeypatch, capsys):
    """git 不可读 (非仓库检出) 时**跳过**而不是报红 —— 判据不能被输入缺席架空,
    更不能把「读不到」写成「坏了」(与 classify_health 的 not_measured 同口径)。"""
    m = _ws_with_skills(tmp_path, monkeypatch, ["alpha"], None)

    assert m.check_tools_index() is True, capsys.readouterr().out


def test_skills_section_names_only_reads_that_section():
    """纯函数面: 其他段的表格行不得被当成 skill —— 扫描面即被检面。"""
    m = _mod()
    content = (
        "| bin/z.py | 工具 |\n"
        "|---|---|\n"
        "| bin/z.py | 工具 |\n"
        "\n"
        "## 项目级 Skills (.agents/skills/)\n\n"
        "| Skill | 用途 |\n"
        "|-------|------|\n"
        "| alpha | alpha |\n"
        "| beta | beta |\n"
        "\n"
        "## 别的段\n\n"
        "| gamma | 不该被读 | |\n"
    )
    assert m.skills_section_names(content) == ["alpha", "beta"]

