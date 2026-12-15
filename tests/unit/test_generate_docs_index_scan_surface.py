#!/usr/bin/env python3
"""generate-docs-index: 扫描面必须显形 —— 子模块未检出时不得与「没问题」同形。

债 `DOC-INDEX-SCAN-SURFACE-DEPENDS-ON-SUBMODULE-INIT`：`scan_md_files()` 扫的是
磁盘上真实存在的目录，于是**扫描面随子模块是否 init 而漂移**。CI 的 `doc-gov-check`
不检子模块 ⇒ 子模块那一整块文档在 CI 里根本不存在，而 `--check` 读数与「没问题」
同形（实测：CI PASS / 本地 FAIL）。

本文件钉的是**显形**那一步（该债最保守的处置）：不改判定语义，只让「这次没扫到」
以读数形式出现。加 `last-reviewed` 兜底那种改语义的修法不在这里。
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MOD_PATH = ROOT / "bin" / "ssot" / "generate-docs-index.py"

_spec = importlib.util.spec_from_file_location("generate_docs_index_scan_surface", MOD_PATH)
assert _spec and _spec.loader
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)


def _doc(path: str) -> dict:
    # 相对 now 取日期 —— 写绝对日期会让用例变成时钟炸弹 (跑得越晚越红)
    fresh = datetime.now().strftime("%Y-%m-%d")
    return {
        "path": path,
        "type": "ssot",
        "status": "active",
        "owner": "governance-team",
        "source": "bin/ssot/generate-docs-index.py",
        "last_updated": fresh,
        "last-reviewed": None,
        "mtime": fresh,
        "size": 1,
        "lines": 1,
        "md5": "0" * 32,
    }


def _fake_gitmodules(tmp_path: Path, paths: list[str]) -> Path:
    """写一份 .gitmodules 等价物, 供 `git config -f` 解析。"""
    gm = tmp_path / "gitmodules-fixture"
    lines = []
    for i, p in enumerate(paths):
        lines += [f'[submodule "s{i}"]', f"\tpath = {p}"]
    gm.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return gm


def test_should_ignore_does_not_match_the_checkout_location(tmp_path: Path, monkeypatch) -> None:
    """ROOT 自身落在 `.worktrees/<session>/` 下时, 仓内文档不得被当成忽略项。

    回归的是实测到的空绿: `should_ignore` 用绝对路径的 parts 匹配, `.worktrees`
    在忽略名单里 ⇒ 在 worktree 里跑本脚本扫到 **0 份**, 还印 `合规问题: 0` + PASS。
    """
    inner = tmp_path / "Workspace" / ".worktrees" / "ws-x"
    (inner / "docs").mkdir(parents=True)
    (inner / ".worktrees" / "other").mkdir(parents=True)
    monkeypatch.setattr(mod, "ROOT", inner)

    assert mod.should_ignore(inner / "docs" / "pitfalls.md") is False
    assert mod.should_ignore(inner / ".worktrees" / "other" / "a.md") is True


def test_split_counts_parent_vs_submodule(tmp_path: Path, monkeypatch) -> None:
    """子模块路径按 `.gitmodules` 认定, 不是按 `projects/` 前缀猜 ——
    父仓自己在 `projects/` 下也有跟踪文件 (AGENTS.md / README.md / domain-cartridges)。"""
    gm = _fake_gitmodules(tmp_path, ["projects/agora", "projects/knowledge/kairon"])
    # 「检出」的判据是 `.git` 条目, 不是目录在不在 —— `git worktree add` 给未初始化
    # 的子模块留空目录, 只看目录会把「没检出」读成「检出了」。
    (tmp_path / "projects" / "agora").mkdir(parents=True)
    (tmp_path / "projects" / "agora" / ".git").write_text("gitdir: x\n", encoding="utf-8")
    (tmp_path / "projects" / "knowledge" / "kairon").mkdir(parents=True)
    (tmp_path / "projects" / "knowledge" / "kairon" / ".git").mkdir()
    monkeypatch.setattr(mod, "GITMODULES", gm)
    monkeypatch.setattr(mod, "ROOT", tmp_path)

    files = [
        _doc("docs/a.md"),
        _doc("projects/AGENTS.md"),               # 父仓自有, 不是子模块
        _doc("projects/domain-cartridges/x.md"),  # 父仓自有
        _doc("projects/agora/docs/b.md"),
        _doc("projects/knowledge/kairon/docs/c.md"),
    ]
    parent, sub, checked_out = mod.scan_surface(files)
    assert (parent, sub, checked_out) == (3, 2, True)


def test_empty_submodule_dir_is_not_checked_out(tmp_path: Path, monkeypatch) -> None:
    """反面: 只有空目录 (worktree add 的未初始化形态) 不算检出。"""
    gm = _fake_gitmodules(tmp_path, ["projects/agora"])
    (tmp_path / "projects" / "agora").mkdir(parents=True)
    monkeypatch.setattr(mod, "GITMODULES", gm)
    monkeypatch.setattr(mod, "ROOT", tmp_path)

    assert mod.scan_surface([_doc("docs/a.md")]) == (1, 0, False)


def test_absent_submodule_reports_not_checked_out(tmp_path: Path, monkeypatch) -> None:
    """子模块已声明但目录下不在 ⇒ 面缺失, 必须能与「扫到了 0 份」区分开。"""
    gm = _fake_gitmodules(tmp_path, ["projects/agora"])
    monkeypatch.setattr(mod, "GITMODULES", gm)
    monkeypatch.setattr(mod, "ROOT", tmp_path)

    parent, sub, checked_out = mod.scan_surface([_doc("docs/a.md")])
    assert (parent, sub, checked_out) == (1, 0, False)


def test_summary_warns_when_submodules_absent(monkeypatch, capsys, tmp_path) -> None:
    """真跑 main(): 子模块未检出时, 总结行必须自称「未扫描任何子模块文档」。

    断言的是**被测代码自己打印出来的**那一行, 不是构造出来的。
    """
    gm = _fake_gitmodules(tmp_path, ["projects/agora"])
    monkeypatch.setattr(mod, "GITMODULES", gm)
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    monkeypatch.setattr(mod, "scan_md_files", lambda: [_doc("docs/a.md")])
    monkeypatch.setattr(mod, "find_orphans", lambda files: [])
    monkeypatch.setattr(sys, "argv", ["generate-docs-index.py", "--check"])
    try:
        mod.main()
    except SystemExit as exc:
        assert exc.code in (0, None), exc.code
    out = capsys.readouterr().out
    assert "子模块 0 份" in out, out
    assert "未扫描任何子模块文档" in out, out


def test_summary_lists_submodule_docs_when_present(monkeypatch, capsys, tmp_path) -> None:
    """反面: 真扫到子模块文档时不得再报「未扫描」—— 否则告警恒真, 等于没有告警。"""
    gm = _fake_gitmodules(tmp_path, ["projects/agora"])
    (tmp_path / "projects" / "agora").mkdir(parents=True)
    monkeypatch.setattr(mod, "GITMODULES", gm)
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    monkeypatch.setattr(
        mod, "scan_md_files", lambda: [_doc("docs/a.md"), _doc("projects/agora/docs/b.md")]
    )
    monkeypatch.setattr(mod, "find_orphans", lambda files: [])
    monkeypatch.setattr(sys, "argv", ["generate-docs-index.py", "--check"])
    try:
        mod.main()
    except SystemExit as exc:
        assert exc.code in (0, None), exc.code
    out = capsys.readouterr().out
    assert "父仓 1 份 + 子模块 1 份" in out, out
    assert "未扫描任何子模块文档" not in out, out
