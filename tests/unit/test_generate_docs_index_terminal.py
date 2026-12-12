#!/usr/bin/env python3
"""generate-docs-index 的 ephemeral 终态口径 (hermetic)。

契约 `.omo/standards/doc-ssot-contract.md`：「一次性文档 frontmatter 写
`type: ephemeral` + `status: completed`（完成后）」。规则原先只认 `archived`，
于是 39 份已完成的 ephemeral 文档永远停在「未判」一侧。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MOD_PATH = ROOT / "bin" / "ssot" / "generate-docs-index.py"

_spec = importlib.util.spec_from_file_location("generate_docs_index", MOD_PATH)
assert _spec and _spec.loader
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)


def _doc(status: str) -> dict:
    return {
        "path": "x.md",
        "type": "ephemeral",
        "status": status,
        "last_updated": "2020-01-01",   # 远超 90 天
        "last-reviewed": None,
        "owner": "governance-team",
        "source": None,
    }


def test_completed_is_terminal() -> None:
    assert mod.check_compliance([_doc("completed")]) == []


def test_archived_is_terminal() -> None:
    assert mod.check_compliance([_doc("archived")]) == []


def test_non_terminal_stale_is_flagged() -> None:
    issues = mod.check_compliance([_doc("active")])
    assert any(i.startswith("[EPHEMERAL-EXPIRED]") for i in issues), issues


def test_terminal_set_is_exactly_the_contract_states() -> None:
    """别再把第三个词悄悄放进来 —— 终态集合是契约定的两个。"""
    assert set(mod.EPHEMERAL_TERMINAL_STATUSES) == {"archived", "completed"}
