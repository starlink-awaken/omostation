#!/usr/bin/env python3
"""`doc-inventory.md` 的索引面 = **父仓自有文档**, 不含子模块。

债 `DOC-INDEX-SCAN-SURFACE-DEPENDS-ON-SUBMODULE-INIT` 选项①。两条理由:
① `projects/<sub>/` 是子仓, 各有自己的治理与索引;
② 更硬的一条 —— 子模块**是否检出是可选检出状态**, 而本产物是**跟踪**的:
放进来就让产物内容随检出形态变 (实测同一份代码 5180 份 vs 5078 份; CI 的
`doc-gov-check` 不检子模块 ⇒ 那条 `git status` 比对只是从「恒响」变成「看谁生成」,
而在 canonical(有子模块)里跑一次生成器的人会看到假警告, 甚至可能把它提交进去)。
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MOD_PATH = ROOT / "bin" / "ssot" / "generate-docs-index.py"

_spec = importlib.util.spec_from_file_location("generate_docs_index_scope", MOD_PATH)
assert _spec and _spec.loader
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)


def _doc(path: str, *, type_: str = "ssot") -> dict:
    return {
        "path": path,
        "type": type_,
        "owner": "governance-team",
        "source": "x",
        "status": "active",
        "last_updated": "2026-01-01",
        "last-reviewed": None,
        "mtime": "2026-01-01",
        "lines": 1,
        "size": 1,
        "md5": "0" * 32,
    }


def test_submodule_docs_are_excluded() -> None:
    files = [
        _doc("docs/a.md"),
        _doc("bin/x.py.md" if False else "bin/ssot/x.md"),
        _doc("projects/agora/docs/b.md"),
        _doc("projects/knowledge/kairon/docs/c.md"),
    ]
    keep, dropped = mod.index_scope(files)
    assert sorted(f["path"] for f in keep) == ["bin/ssot/x.md", "docs/a.md"]
    assert dropped == 2


def test_parent_repo_files_under_projects_are_kept() -> None:
    """父仓自己在 `projects/` 下也有跟踪文件 (AGENTS.md / domain-cartridges) —— 不能按前缀一刀切。"""
    files = [_doc("projects/AGENTS.md"), _doc("projects/domain-cartridges/x.md")]
    keep, dropped = mod.index_scope(files)
    assert sorted(f["path"] for f in keep) == ["projects/AGENTS.md", "projects/domain-cartridges/x.md"]
    assert dropped == 0


def test_scope_is_independent_of_checkout_shape() -> None:
    """**关键性质**: 磁盘上有没有子模块文档, 入索引的面必须一样。

    这是「跟踪产物可复现」的真实判据 —— 同树干两遍相同是弱得多的性质。
    """
    parent = [_doc("docs/a.md"), _doc("bin/ssot/b.md")]
    with_sub = parent + [_doc("projects/agora/docs/c.md")]
    keep_a, dropped_a = mod.index_scope(parent)
    keep_b, dropped_b = mod.index_scope(with_sub)
    assert sorted(f["path"] for f in keep_a) == sorted(f["path"] for f in keep_b)
    assert dropped_a == 0 and dropped_b == 1


def test_index_output_identical_with_and_without_submodule_docs() -> None:
    """产物层面同证: 两棵「只差子模块文档」的输入, 生成的报告逐字节相同。"""
    parent = [_doc("docs/a.md"), _doc("bin/ssot/b.md")]
    with_sub = parent + [_doc("projects/agora/docs/c.md")]
    a = mod.generate_inventory(mod.index_scope(parent)[0], [], [])
    b = mod.generate_inventory(mod.index_scope(with_sub)[0], [], [])
    assert a == b, "子模块文档漏进了产物"


def test_main_reports_the_scope(monkeypatch, capsys, tmp_path) -> None:
    """读数里要写明「子模块不入本索引」—— 否则总数少掉时读者无从判断是刻意还是漏扫。"""
    fresh = datetime.now().strftime("%Y-%m-%d")  # 相对 now, 不做时钟炸弹
    (tmp_path / "docs").mkdir(parents=True)
    (tmp_path / "docs" / "a.md").write_text(
        f"---\ntype: ssot\nowner: g\nlast_updated: {fresh}\n---\n# a\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    monkeypatch.setattr(mod, "GITMODULES", tmp_path / "no-gitmodules")
    monkeypatch.setattr(mod, "OUTPUT_FILE", tmp_path / "docs" / "generated" / "doc-inventory.md")
    monkeypatch.setattr(sys, "argv", ["generate-docs-index.py", "--check"])
    try:
        mod.main()
    except SystemExit as exc:
        assert exc.code in (0, None), exc.code
    out = capsys.readouterr().out
    assert "索引面: 父仓 1 份" in out, out
