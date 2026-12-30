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


def _canonical_report():
    return {
        "ok": True, "scope": "tracked", "no_new_warnings": True,
        "strict": False, "files_scanned": 1, "surfaces": 1,
        "summary": {"errors": 0, "warnings": 1},
        "warning_baseline": {
            "configured": True, "mode": "no-new-warnings", "policy": "no-new-warnings",
            "ok": True, "violations": [], "expired": [], "unbaselined": [], "over_budget": [],
        },
        "findings": [
            {"path": ".omo/standards/a.md", "rule": "stale_review", "severity": "warning",
             "evidence": "age=96d threshold=90d"},
        ],
    }


def _mock_report(monkeypatch, report, rc=0):
    import json
    import subprocess
    monkeypatch.setattr(mod.subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(
        a[0], rc, json.dumps(report), "",
    ))


def test_canonical_exact_path_and_threshold_only(monkeypatch):
    _mock_report(monkeypatch, _canonical_report())
    exact = "[SSOT-STALE] .omo/standards/a.md: SSOT 2026-09-25 未更新 (>90天)"
    other = "[SSOT-STALE] .omo/standards/b.md: SSOT 2026-09-25 未更新 (>90天)"
    wrong_threshold = "[SSOT-STALE] .omo/standards/a.md: SSOT 2026-09-25 未更新 (>30天)"
    hard = "[SSOT-NO-OWNER] .omo/standards/a.md: SSOT 缺少 owner"
    remaining, accepted = mod.reconcile_governed_staleness(
        [exact, other, wrong_threshold, hard], mod.canonical_warning_paths()
    )
    assert accepted == [exact]
    assert remaining == [other, wrong_threshold, hard]


def test_canonical_failure_and_incomplete_reports_fail_closed(monkeypatch):
    import copy

    import pytest
    valid = _canonical_report()
    cases = []
    for key in ("ok", "scope", "files_scanned", "no_new_warnings", "findings"):
        malformed = copy.deepcopy(valid)
        malformed.pop(key)
        cases.append(malformed)
    for key in ("ok", "configured", "policy", "violations", "expired", "unbaselined", "over_budget"):
        malformed = copy.deepcopy(valid)
        malformed["warning_baseline"].pop(key)
        cases.append(malformed)
    for key in ("expired", "unbaselined", "over_budget", "violations"):
        malformed = copy.deepcopy(valid)
        malformed["warning_baseline"][key] = ["not accepted"]
        cases.append(malformed)
    for report in cases:
        _mock_report(monkeypatch, report)
        with pytest.raises(ValueError):
            mod.canonical_warning_paths()
    _mock_report(monkeypatch, valid, 1)
    with pytest.raises(ValueError):
        mod.canonical_warning_paths()


def test_canonical_flag_requires_check_and_preserves_strict(monkeypatch, tmp_path):
    import pytest
    for argv in (
        ["generate-docs-index.py", "--respect-governance-baseline"],
        ["generate-docs-index.py", "--check", "--strict", "--respect-governance-baseline"],
    ):
        monkeypatch.setattr(sys, "argv", argv)
        with pytest.raises(SystemExit) as exc:
            mod.main()
        assert exc.value.code == 2


def test_flag_reports_warning_and_default_still_blocks(monkeypatch, tmp_path, capsys):
    import pytest
    exact = "[SSOT-STALE] .omo/standards/a.md: SSOT 2026-09-25 未更新 (>90天)"
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    monkeypatch.setattr(mod, "scan_md_files", lambda: [])
    monkeypatch.setattr(mod, "check_compliance", lambda _: [exact])
    monkeypatch.setattr(mod, "canonical_warning_paths", lambda: {(".omo/standards/a.md", 90)})
    monkeypatch.setattr(sys, "argv", ["generate-docs-index.py", "--check", "--respect-governance-baseline"])
    mod.main()
    assert "[canonical-warning] " + exact in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["generate-docs-index.py", "--check"])
    with pytest.raises(SystemExit) as exc:
        mod.main()
    assert exc.value.code == 1


def test_governance_evidence_failure_blocks_even_with_empty_index(monkeypatch, tmp_path):
    import pytest
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    monkeypatch.setattr(mod, "scan_md_files", lambda: [])
    def fail():
        raise ValueError("fixture unavailable")
    monkeypatch.setattr(mod, "canonical_warning_paths", fail)
    monkeypatch.setattr(sys, "argv", ["generate-docs-index.py", "--check", "--respect-governance-baseline"])
    with pytest.raises(SystemExit) as exc:
        mod.main()
    assert exc.value.code == 1


def test_json_scan_surface_is_defined(monkeypatch, tmp_path, capsys):
    import json

    monkeypatch.setattr(mod, "ROOT", tmp_path)
    monkeypatch.setattr(mod, "scan_md_files", lambda: [])
    monkeypatch.setattr(mod, "submodule_paths", lambda: ["projects/omo"])
    monkeypatch.setattr(sys, "argv", ["generate-docs-index.py", "--check", "--json"])
    mod.main()
    out = capsys.readouterr().out
    report, _ = json.JSONDecoder().raw_decode(out[out.index("{"):])
    assert report["scan_surface"] == {
        "parent_repo": 0, "submodules": 0, "submodules_checked_out": [],
    }
