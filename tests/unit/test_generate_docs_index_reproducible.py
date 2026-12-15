#!/usr/bin/env python3
"""`doc-inventory.md` 必须是**可复现**的跟踪产物 —— 输出里不许有「会自己变」的字段。

实测（2026-12-15）：提交版的 `生成时间` 停在 **2026-09-24**，而每次重生成都变
（差 2232+/2799-）。不可复现来源有三类，逐个被本文件钉住：
① `> 生成时间: {datetime.now()}` —— 每次运行必变；
② SSOT 表的「最后更新」列取 `md.stat().st_mtime` —— **检出时刻**，不是内容时刻；
③ （曾试过的替代）`git log -1 --format=%as` 提交日 —— 任何一次提交碰到被索引的
   文件就变（本仓 1695 份 SSOT，几乎必然），同样不能当「是否最新」的判据。

后果：`doc-gov-check.yml` 的「检查索引文件是否最新」用 `git status --porcelain`
比对, 差异永远非空 ⇒ **每次 CI 都警告**, 真漂移被噪声淹掉。
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MOD_PATH = ROOT / "bin" / "ssot" / "generate-docs-index.py"

_spec = importlib.util.spec_from_file_location("generate_docs_index_reproducible", MOD_PATH)
assert _spec and _spec.loader
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)


def _doc(path: str, *, mtime: str = "1999-01-01") -> dict:
    return {
        "path": path,
        "type": "ssot",
        "owner": "governance-team",
        "source": "x",
        "status": "active",
        "last_updated": "2026-01-01",
        "last-reviewed": None,
        "mtime": mtime,
        "lines": 1,
        "size": 1,
        "md5": "0" * 32,
    }


def test_inventory_has_no_run_stamp() -> None:
    """不写运行时刻 —— 否则同一份内容每次再生成都是 date-only diff。"""
    report = mod.generate_inventory([_doc("a.md")], [], [])
    assert "生成时间" not in report, report[:200]


def test_ssot_table_carries_no_date_column() -> None:
    """索引不留日期列 (含 git 提交日) —— 日期在各文档 frontmatter 里, 不复制会漂移的副本。"""
    report = mod.generate_inventory([_doc("ARCHITECTURE.md")], [], [])
    assert "| 路径 | Owner | 行数 |" in report, report
    assert "| ARCHITECTURE.md | governance-team | 1 |" in report, report
    assert "最后更新" not in report


def test_output_is_independent_of_checkout_mtime(tmp_path: Path, monkeypatch) -> None:
    """两棵内容相同、检出时刻不同的树, 产出必须逐字节相同。

    这是「可复现」的真实判据 —— 同树跑两遍相同是弱得多的性质。
    """
    outs = []
    for name, stamp in (("treeA", 0), ("treeB", 1_700_000_000)):
        tree = tmp_path / name
        (tree / "docs").mkdir(parents=True)
        f = tree / "docs" / "a.md"
        f.write_text("---\ntype: ssot\nowner: g\n---\n# a\n", encoding="utf-8")
        os.utime(f, (stamp, stamp))
        monkeypatch.setattr(mod, "ROOT", tree)
        outs.append(mod.generate_inventory(mod.scan_md_files(), [], []))
    assert outs[0] == outs[1], "检出时刻漏进了产物"


def test_issue_and_orphan_lists_are_order_independent() -> None:
    """`check_compliance` / `find_orphans` 的产出必须与入参顺序无关。

    入参顺序来自 `ROOT.rglob`, 而 readdir 顺序是**文件系统相关**的 —— 不排序的话
    同一份内容在 macOS 与 Linux 会产出不同的 `## 合规问题` 列表, 跟踪产物与 CI 的
    「索引是否最新」永远对不上 (2026-12-15 实测: CI 报 327+/327-, 逐行文字相同)。
    """
    untyped_b = _doc("b.md")
    untyped_b["type"] = "untyped"
    untyped_b["owner"] = ""
    untyped_a = _doc("a.md")
    untyped_a["type"] = "untyped"
    untyped_a["owner"] = ""
    keep = _doc("keep.md")

    forward = [untyped_b, keep, untyped_a]
    backward = list(reversed(forward))
    assert mod.check_compliance(forward) == mod.check_compliance(backward)
    assert mod.find_orphans(forward) == mod.find_orphans(backward)
    assert mod.find_orphans(forward) == sorted(mod.find_orphans(forward))
    assert mod.check_compliance(forward) == sorted(mod.check_compliance(forward))


def test_main_is_idempotent_within_a_tree(tmp_path: Path, monkeypatch) -> None:
    """真跑 main()（非 --check 分支会写盘）, 稳定后两次产出逐字节相同。

    注意**首跑不算**: 产物会索引它自己 (`docs/generated/doc-inventory.md` 也是
    derived 文档), 所以「产物还不存在」的第一次与之后的每一次文件集不同。
    CI 里产物按构造已在检出里, 所以 CI 口径下是稳定的 —— 这也解释了为什么
    「重生成一次」永远比「第一次生成」多一行。
    """
    (tmp_path / "docs" / "generated").mkdir(parents=True)
    f = tmp_path / "docs" / "a.md"
    f.write_text("---\ntype: ssot\nowner: g\n---\n# a\n", encoding="utf-8")
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    # OUTPUT_FILE 是模块级常量 (import 时随 ROOT 定), 改 ROOT 必须同步改它
    monkeypatch.setattr(mod, "OUTPUT_FILE", tmp_path / "docs" / "generated" / "doc-inventory.md")
    monkeypatch.setattr(sys, "argv", ["generate-docs-index.py"])
    mod.main()  # 暖跑: 把产物自身写出来
    mod.main()
    second = (tmp_path / "docs" / "generated" / "doc-inventory.md").read_bytes()
    mod.main()
    assert (tmp_path / "docs" / "generated" / "doc-inventory.md").read_bytes() == second
