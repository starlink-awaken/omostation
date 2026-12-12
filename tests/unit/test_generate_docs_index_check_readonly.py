#!/usr/bin/env python3
"""`generate-docs-index --check` 必须是只读的（不写产物、不建目录）。

**为什么**：`main()` 原先无条件 `OUTPUT_FILE.write_text(...)`，于是 `--check`
也会重写跟踪的 `docs/generated/doc-inventory.md` —— 本地跑一次 `--check` 就弄脏
工作树，生成态被交付动作扫进 commit（AGENTS.md §7「生成态会被交付动作扫进 commit」）。
本仓 2026-12-12 就因此把一份 5313 行的生成物 diff 卷进过一笔 PR。

**判据**：`--check` 后产物与目录都不存在；默认模式仍写出（正控制，防「把默认也
改成不写」的假绿）。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MOD_PATH = ROOT / "bin" / "ssot" / "generate-docs-index.py"

_spec = importlib.util.spec_from_file_location("generate_docs_index_ro", MOD_PATH)
assert _spec and _spec.loader
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)


def _run(monkeypatch, tmp_path, argv):
    out = tmp_path / "doc-inventory.md"
    gen = tmp_path / "generated"
    monkeypatch.setattr(mod, "OUTPUT_FILE", out)
    monkeypatch.setattr(mod, "GENERATED_DIR", gen)
    monkeypatch.setattr(mod, "scan_md_files", lambda: [])
    monkeypatch.setattr(mod, "check_compliance", lambda files: [])
    monkeypatch.setattr(mod, "find_orphans", lambda files: [])
    monkeypatch.setattr(sys, "argv", argv)
    mod.main()
    return out, gen


def test_check_writes_no_artifact_and_no_directory(monkeypatch, tmp_path) -> None:
    out, gen = _run(monkeypatch, tmp_path, ["generate-docs-index.py", "--check"])
    assert not out.exists(), "--check 不该写 docs/generated/doc-inventory.md"
    assert not gen.exists(), "--check 不该创建 generated/ 目录"


def test_default_mode_still_emits(monkeypatch, tmp_path) -> None:
    """正控制：默认模式必须仍然产出，否则上一条断言只是「默认也不写」的假绿。"""
    out, gen = _run(monkeypatch, tmp_path, ["generate-docs-index.py"])
    assert out.exists()
    assert gen.exists()
