"""architecture-auto-fix 不得再提出被否定的「批量补写 domain / promotion_evidence」。

背景（2026-12-14 实测）：该工具唯一的 fixer `fix_missing_domains()` 会给缺
`domain:` 的场景卡批量补字段，而 `domain` **不是 canonical 契约字段** ——
BET-Y1Q4-T7-08 的 retro 明确写「不要通过批量补写 `domain` 或 `promotion_evidence`
修复场景卡；registry 必须继续委托 canonical lifecycle contract」。

70 张场景卡**全部**缺该字段 ⇒ 那条 fixer 一次提出 70 条被禁止的「修复」。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "bin" / "gac" / "architecture-auto-fix.py"


def _load():
    spec = importlib.util.spec_from_file_location("architecture_auto_fix", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["architecture_auto_fix"] = module
    spec.loader.exec_module(module)
    return module


def test_no_fixes_are_proposed() -> None:
    assert _load().collect_fixes() == []


def test_forbidden_fixer_is_gone() -> None:
    """判据本体：那条 fixer 不许再存在（否则批量补写会回来）。"""
    assert not hasattr(_load(), "fix_missing_domains")


def test_apply_reports_nothing_to_fix(monkeypatch, capsys) -> None:
    monkeypatch.setattr(sys, "argv", ["architecture-auto-fix.py", "--apply"])
    mod = _load()
    assert mod.main() == 0
    out = capsys.readouterr().out
    assert "70" not in out, out


def test_dry_run_is_quiet(monkeypatch, capsys) -> None:
    monkeypatch.setattr(sys, "argv", ["architecture-auto-fix.py", "--dry-run"])
    mod = _load()
    assert mod.main() == 0
    assert "无需修复" in capsys.readouterr().out
