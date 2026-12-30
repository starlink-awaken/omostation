"""Monthly audit evidence is not allowed to invent missing coverage."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
import audit_rollout_ci_receipt as audit


def expected():
    return {n: {"observed_sha": f"{i + 1:040x}"} for i, n in enumerate(audit.AUDIT_REPOS)}


def report(drift=0):
    return {
        "repos": {
            name: {"source_commit": row["observed_sha"], "measured": True, "total_records": 10, "total_drift": drift}
            for name, row in expected().items()
        }
    }


def metrics(drift=0):
    return {
        "measured": True,
        "partial": False,
        "total_records": 10,
        "measured_records": 10,
        "unmapped_records": 0,
        "invalid_records": 0,
        "drift_count": drift,
        "locked_drift": 0,
        "drift_count_excluding_locked": drift,
        "debt_density": drift / 10,
        "health_grade": "R0" if not drift else "R3",
    }


def test_exit_one_without_artifact_is_not_measured():
    assert audit.classify_rollout(None, 1, expected())[0] == "NOT_MEASURED"
    assert audit.classify_rollout(None, 2, expected())[0] == "ERROR"


def test_rollout_coverage_and_actual_commit_required():
    p = report()
    del p["repos"]["gbrain"]
    assert audit.classify_rollout(p, 0, expected())[0] == "NOT_MEASURED"
    p = report()
    p["repos"]["gbrain"]["source_commit"] = "f" * 40
    assert audit.classify_rollout(p, 0, expected())[0] == "NOT_MEASURED"
    p = report()
    p["repos"]["gbrain"]["total_records"] = 0
    assert audit.classify_rollout(p, 0, expected())[0] == "NOT_MEASURED"


def test_real_clean_drift_and_mismatched_exit():
    assert audit.classify_rollout(report(), 0, expected())[0] == "MEASURED_CLEAN"
    assert audit.classify_rollout(report(1), 1, expected())[0] == "MEASURED_DRIFT"
    assert audit.classify_rollout(report(1), 0, expected())[0] == "ERROR"


def test_metrics_require_measured_nonzero_coverage_and_consistent_grade():
    assert audit.classify_metrics(metrics(), 0)[0] == "MEASURED_CLEAN"
    assert audit.classify_metrics(metrics(2), 2)[0] == "MEASURED_DRIFT"
    assert audit.classify_metrics(metrics(2), 0)[0] == "ERROR"
    for change in (
        {"measured": False},
        {"partial": True},
        {"measured_records": 0},
        {"unmapped_records": 1},
        {"debt_density": 0.9},
    ):
        assert audit.classify_metrics({**metrics(), **change}, 0)[0] == "NOT_MEASURED"


def test_missing_collector_leaves_receipt_without_issuing_command(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "checked_sources", lambda _root: ({}, []))
    monkeypatch.setattr(audit, "invoke", lambda *a: pytest.fail("must not invoke"))
    output = tmp_path / "out"
    assert audit.run(tmp_path, output) == 2
    r = json.loads((output / "receipt.json").read_text())
    assert r["rollout"]["status"] == "NOT_MEASURED"
    assert "collector_missing" in r["preflight_blockers"]
    assert not (output / "rollout.json").exists()
    assert not (output / "metrics.json").exists()


def test_validated_reports_and_absolute_paths(tmp_path, monkeypatch):
    c = tmp_path / audit.COLLECTOR
    c.parent.mkdir(parents=True)
    c.write_text("# fixture, never executed")
    sources = {p: expected()[n] for n, p in audit.AUDIT_REPOS.items()}
    sources[audit.OMO] = {"observed_sha": "a" * 40}
    monkeypatch.setattr(audit, "checked_sources", lambda _root: (sources, []))

    def fake_invoke(cmd, root, env):
        if "audit-rollout" in cmd:
            for name, path in audit.AUDIT_REPOS.items():
                assert f"{name}:{(root / path).resolve()}" in cmd
            out = Path(cmd[cmd.index("--output") + 1])
            assert out.is_absolute()
            out.write_text(json.dumps(report()))
            return 0, ""
        assert env["OMOSTATION_STATE_ROOT"] == str(root)
        return 0, json.dumps(metrics())

    monkeypatch.setattr(audit, "invoke", fake_invoke)
    output = tmp_path / "out"
    assert audit.run(tmp_path, output) == 0
    assert {p.name for p in output.iterdir()} == {"receipt.json", "rollout.json", "metrics.json"}
    assert json.loads((output / "receipt.json").read_text())["source_readback"] == "MATCH"


def test_stale_source_verdict_does_not_publish(tmp_path, monkeypatch):
    c = tmp_path / audit.COLLECTOR
    c.parent.mkdir(parents=True)
    c.write_text("# fixture")
    sources = {p: expected()[n] for n, p in audit.AUDIT_REPOS.items()}
    calls = iter([(sources, []), ({**sources, ".": {"observed_sha": "f" * 40}}, [])])
    monkeypatch.setattr(audit, "checked_sources", lambda _: next(calls))

    def fake(cmd, *args):
        if "audit-rollout" in cmd:
            Path(cmd[cmd.index("--output") + 1]).write_text(json.dumps(report()))
            return 0, ""
        return 0, json.dumps(metrics())

    monkeypatch.setattr(audit, "invoke", fake)
    output = tmp_path / "out"
    assert audit.run(tmp_path, output) == 2
    assert {p.name for p in output.iterdir()} == {"receipt.json"}
    assert json.loads((output / "receipt.json").read_text())["source_readback"] == "CHANGED_OR_UNVERIFIED"
