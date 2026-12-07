"""Unit tests for ADR-0204 requirement_iteration_report (staged-only hard gate)."""

from __future__ import annotations

from pathlib import Path

import pytest

# Resolve omo from workspace submodule
ROOT = Path(__file__).resolve().parents[1]
import sys

OMO_SRC = ROOT / "projects" / "omo" / "src"
if not (OMO_SRC / "omo" / "__init__.py").is_file():
    # 模块级 `from omo.workflow import ...` 需要 omo 子模块检出; 缺席时 import 失败
    # 会让**整个 tests/ 平面** collection 中断。属检出形态, 不是回归。
    pytest.skip(
        f"omo 源码不在: {OMO_SRC} —— 先 `git submodule update --init projects/omo`"
        "（缺席属检出形态, 不是回归）",
        allow_module_level=True,
    )

sys.path.insert(0, str(OMO_SRC))

from omo.workflow import diagnostics as diag

POLICY = {
    "mode": "required",
    "adr": "ADR-0203",
    "in_scope_paths": ["docs/**", "bin/**"],
    "exclude_paths": [".omo/state/**"],
}


def test_no_changes_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AGCP_REQUIREMENT_ITERATION_GATE", raising=False)
    monkeypatch.setattr(diag, "staged_files_from_git", list)
    monkeypatch.setattr(diag, "changed_files_from_git", lambda include_untracked=False: [])
    monkeypatch.setattr(diag, "load_run_records", lambda registry: {})
    report = diag.requirement_iteration_report({"requirement_iteration_policy": POLICY})
    assert report["ok"] is True
    assert report["checked"] is True
    assert report["findings"] == []


def test_staged_without_active_run_halts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AGCP_REQUIREMENT_ITERATION_GATE", raising=False)
    monkeypatch.setattr(diag, "staged_files_from_git", lambda: ["docs/closeout/foo.md"])
    monkeypatch.setattr(diag, "changed_files_from_git", lambda include_untracked=False: [])
    monkeypatch.setattr(diag, "load_run_records", lambda registry: {})
    report = diag.requirement_iteration_report({"requirement_iteration_policy": POLICY})
    assert report["ok"] is False
    kinds = {f["kind"] for f in report["findings"]}
    assert "requirement_iteration_no_active_run" in kinds
    assert any(f["severity"] == "halt" for f in report["findings"])


def test_staged_with_active_run_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AGCP_REQUIREMENT_ITERATION_GATE", raising=False)
    monkeypatch.setattr(diag, "staged_files_from_git", lambda: ["docs/closeout/foo.md"])
    monkeypatch.setattr(diag, "changed_files_from_git", lambda include_untracked=False: [])
    monkeypatch.setattr(
        diag,
        "load_run_records",
        lambda registry: {
            "run-1": (Path("x"), {"status": "active"}),
        },
    )
    report = diag.requirement_iteration_report({"requirement_iteration_policy": POLICY})
    assert report["ok"] is True
    assert report["active_runs"] == ["run-1"]


def test_unstaged_only_warns(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AGCP_REQUIREMENT_ITERATION_GATE", raising=False)
    monkeypatch.setattr(diag, "staged_files_from_git", list)
    monkeypatch.setattr(
        diag,
        "changed_files_from_git",
        lambda include_untracked=False: ["docs/closeout/foo.md"],
    )
    monkeypatch.setattr(diag, "load_run_records", lambda registry: {})
    report = diag.requirement_iteration_report({"requirement_iteration_policy": POLICY})
    assert report["ok"] is True  # warn only
    assert any(f["kind"] == "requirement_iteration_dirty_without_run" for f in report["findings"])


def test_bypass_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGCP_REQUIREMENT_ITERATION_GATE", "0")
    monkeypatch.setattr(diag, "staged_files_from_git", lambda: ["docs/closeout/foo.md"])
    monkeypatch.setattr(diag, "changed_files_from_git", lambda include_untracked=False: [])
    monkeypatch.setattr(diag, "load_run_records", lambda registry: {})
    report = diag.requirement_iteration_report({"requirement_iteration_policy": POLICY})
    assert report["ok"] is True
    assert report.get("bypassed") is True
