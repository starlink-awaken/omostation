"""A detached source checkout cannot silently turn an unexecuted gate green."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
GATE = ROOT / "bin/gac/gac-local-gate.py"


def load():
    spec = importlib.util.spec_from_file_location("gac_detached_coverage", GATE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_case(monkeypatch, tmp_path, *, ecos_present=False, measured_fail=False, selected=True):
    module = load()
    monkeypatch.setattr(module, "WORKSPACE", tmp_path)
    if ecos_present:
        path = tmp_path / "projects/ecos/pyproject.toml"
        path.parent.mkdir(parents=True)
        path.write_text("[project]\nname='ecos'\n", encoding="utf-8")
    for rel in ("bin/gac/governance-evolution.py", "bin/x.py"):
        entry = tmp_path / rel
        entry.parent.mkdir(parents=True, exist_ok=True)
        entry.write_text("# test-only entrypoint\n", encoding="utf-8")
    checks = (
        [
            ("governance-evolution", ["bin/gac/governance-evolution.py"]),
            ("x-control", ["bin/x.py"]),
        ]
        if selected
        else []
    )
    seen = []

    def fake_run(items):
        seen.extend(name for name, _ in items)
        return [
            {
                "name": name,
                "command": " ".join(command),
                "ok": not (measured_fail and name == "governance-evolution"),
                "returncode": int(measured_fail and name == "governance-evolution"),
                "skipped": False,
                "stdout": "",
                "stderr": "",
                "duration_ms": 1,
            }
            for name, command in items
        ]

    monkeypatch.setattr(module, "gate_checks", lambda *a, **kw: tuple(checks))
    monkeypatch.setattr(module, "run_checks", fake_run)
    monkeypatch.setattr(module, "change_lane_files_for_scope", lambda *a, **kw: [])
    monkeypatch.setattr(module, "_read_state_fingerprint", lambda: {})
    monkeypatch.setattr(module, "_check_drift", lambda _: None)
    monkeypatch.setattr(module, "_update_drift_topic", lambda *a: None)
    monkeypatch.setattr(module, "extract_finding_topics", lambda _: [])
    monkeypatch.setattr(module, "preflight_report", lambda: {"complete": True, "reasons": []})
    monkeypatch.setattr(module, "projection_read", lambda *a, **kw: (tmp_path / "metrics.jsonl",))
    monkeypatch.setattr(module, "gate_coverage_report", lambda: {"source": "sgf_policy"})
    monkeypatch.setattr(module, "interpreter_roots_report", lambda: {})
    monkeypatch.setattr(module, "POLICY", {"settings": {"output": {"terminal_mode": "slim"}}})
    return module, module.run_gate(scope="files", files=["README.md"], strict=True), seen


def test_missing_ecos_omission_is_reported(monkeypatch, tmp_path, capsys):
    module, report, seen = run_case(monkeypatch, tmp_path)
    assert seen == ["x-control"]
    assert report["ok"] is True  # existing nonblocking policy preserved
    assert report["selected_check_count"] == 2
    assert report["executed_check_count"] == 1
    assert report["coverage_status"] == "INCOMPLETE"
    assert report["not_measured"] == [
        {
            "name": "governance-evolution",
            "reason": "dependencies_unchecked",
            "command": "bin/gac/governance-evolution.py",
            "required_submodules": ["projects/ecos"],
            "unchecked": ["projects/ecos"],
            "executed": False,
        }
    ]
    module.print_human(report)
    output = capsys.readouterr()
    assert "ALL GREEN" not in output.out
    assert "NOT_MEASURED" in output.out
    assert "governance-evolution" in output.err


def test_present_ecos_measured_failure_remains_blocking(monkeypatch, tmp_path):
    _, report, seen = run_case(monkeypatch, tmp_path, ecos_present=True, measured_fail=True)
    assert seen == ["governance-evolution", "x-control"]
    assert report["not_measured"] == []
    assert report["coverage_status"] == "SELECTED_CHECKS_MEASURED"
    assert report["ok"] is False
    assert [row["name"] for row in report["hard_fails"]] == ["governance-evolution"]


def test_zero_selected_not_all_green(monkeypatch, tmp_path, capsys):
    module, report, seen = run_case(monkeypatch, tmp_path, selected=False)
    assert seen == []
    assert report["coverage_status"] == "NO_CHECKS_SELECTED"
    module.print_human(report)
    assert "ALL GREEN" not in capsys.readouterr().out


def test_verbose_missing_input_never_pass(monkeypatch, tmp_path, capsys):
    module, report, _ = run_case(monkeypatch, tmp_path, ecos_present=True)
    report["not_measured"] = [{"name": "x-control", "reason": "missing_input"}]
    report["checks"][-1]["ok"] = True
    report["checks"][-1]["stdout"] = json.dumps({"measured": False, "reason": "missing_input"})
    module.print_human(report, verbose=True)
    out = capsys.readouterr().out
    assert "[NOT_MEASURED] x-control" in out
    assert "[PASS] x-control" not in out
