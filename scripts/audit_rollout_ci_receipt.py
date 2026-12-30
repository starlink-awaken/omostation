#!/usr/bin/env python3
"""Run the monthly audit only over identified sources; publish a distinct receipt.

This does not supply or recreate the retired/missing collector. Its absence is a
real measurement blocker, not a measured drift result. Only structured reports
whose coverage can be checked are published. No production state is read.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from verify_release_sources import ROOT_ID, declarations, observe, path_sources

AUDIT_REPOS = {
    "omostation": ".",
    "gbrain": "projects/knowledge/gbrain",
    "metaos": "projects/metaos",
    "model-driven": "projects/model-driven",
}
OMO = "projects/omo"
COLLECTOR = "scripts/opc_audit_rollout_5repos.py"


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def valid_count(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def classify_rollout(payload, rc: int, expected: dict[str, dict]) -> tuple[str, str]:
    if rc not in (0, 1):
        return "ERROR", "collector_execution_failed"
    if not isinstance(payload, dict) or not isinstance(payload.get("repos"), dict):
        return "NOT_MEASURED", "missing_or_invalid_report"
    repos = payload["repos"]
    if set(repos) != set(expected):
        return "NOT_MEASURED", "repository_coverage_mismatch"
    for name, row in repos.items():
        if not isinstance(row, dict):
            return "NOT_MEASURED", "invalid_repo_measurement"
        # A future collector must identify the actual input revision, not just
        # echo names that were requested. Never infer coverage from legacy stubs.
        if row.get("source_commit") != expected[name].get("observed_sha") or row.get("measured") is not True:
            return "NOT_MEASURED", "unverified_repo_measurement"
        if row.get("partial") is True or not valid_count(row.get("total_records")) or row["total_records"] == 0:
            return "NOT_MEASURED", "empty_or_partial_repo_measurement"
        if not valid_count(row.get("total_drift")) or row["total_drift"] > row["total_records"]:
            return "NOT_MEASURED", "invalid_repo_measurement"
    drift = any(row["total_drift"] for row in repos.values())
    if drift != (rc == 1):
        return "ERROR", "verdict_returncode_mismatch"
    return ("MEASURED_DRIFT", "measured_drift") if drift else ("MEASURED_CLEAN", "measured_clean")


def classify_metrics(payload, rc: int) -> tuple[str, str]:
    if rc not in (0, 1, 2):
        return "ERROR", "metrics_execution_failed"
    if not isinstance(payload, dict) or payload.get("measured") is not True or payload.get("partial") is not False:
        return "NOT_MEASURED", "missing_or_partial_metrics"
    counts = [
        payload.get(key)
        for key in (
            "total_records",
            "measured_records",
            "unmapped_records",
            "invalid_records",
            "drift_count",
            "locked_drift",
            "drift_count_excluding_locked",
        )
    ]
    if not all(valid_count(v) for v in counts):
        return "NOT_MEASURED", "invalid_metrics_counts"
    total, measured, unmapped, invalid, drift, locked, new_debt = counts
    if not measured or total != measured or unmapped or invalid or drift != locked + new_debt or drift > measured:
        return "NOT_MEASURED", "invalid_or_incomplete_metrics_coverage"
    density = payload.get("debt_density")
    if (
        isinstance(density, bool)
        or not isinstance(density, (int, float))
        or not math.isfinite(density)
        or abs(density - new_debt / measured) > 0.000001
    ):
        return "NOT_MEASURED", "invalid_metrics_density"
    grade = payload.get("health_grade")
    ratio = new_debt / measured
    expected_grade = next(
        label
        for limit, label in [
            (0.01, "R0"),
            (0.05, "R1"),
            (0.10, "R2"),
            (0.30, "R3"),
            (0.50, "R4"),
            (1.0, "R5"),
        ]
        if ratio <= limit
    )
    expected_rc = 0 if grade == "R0" else 1 if grade in {"R1", "R2"} else 2
    if grade != expected_grade or rc != expected_rc:
        return "ERROR", "metrics_grade_returncode_mismatch"
    return ("MEASURED_DRIFT", "measured_drift") if drift else ("MEASURED_CLEAN", "measured_clean")


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def checked_sources(root: Path) -> tuple[dict, list[str]]:
    declared = declarations(root)
    root_receipt = observe(root, ".", ROOT_ID, None)
    rows = {".": root_receipt}
    # Inspect every existing declared source read-only, for explicit uv source closure.
    for path, repo in declared.items():
        rows[path] = observe(root, path, repo, None)
    deps = path_sources(root, rows)
    required = {OMO, *AUDIT_REPOS.values()}
    while True:
        added = {row["owner"] for row in deps if row["project"] in required and row.get("owner")} - required
        if not added:
            break
        required.update(added)
    blockers = [
        f"{path}:{rows.get(path, {}).get('status', 'UNDECLARED')}"
        for path in sorted(required)
        if rows.get(path, {}).get("status") != "OBSERVED_UNPINNED"
    ]
    blockers.extend(
        f"{row['project']}:{row.get('package', 'pyproject')}:{row['status']}"
        for row in deps
        if row["project"] in required and row["status"] != "SOURCE_PATH_PRESENT"
    )
    return {p: rows.get(p, {"status": "UNDECLARED"}) for p in sorted(required)}, blockers


def invoke(command: list[str], root: Path, env: dict[str, str]) -> tuple[int, str]:
    try:
        proc = subprocess.run(command, cwd=root, env=env, capture_output=True, text=True, timeout=300)
        return proc.returncode, proc.stdout
    except (OSError, subprocess.SubprocessError):
        return -1, ""


def run(root: Path, output: Path) -> int:
    root = root.resolve()
    output.mkdir(parents=True, exist_ok=False)
    receipt = {
        "schema": "omostation-monthly-audit-receipt/v1",
        "generated_at": datetime.now(UTC).isoformat(),
        "sources": {},
        "rollout": {"status": "NOT_MEASURED", "reason": "not_started"},
        "metrics": {"status": "NOT_MEASURED", "reason": "not_started"},
    }
    try:
        sources, blockers = checked_sources(root)
        receipt["sources"] = sources
        if not (root / COLLECTOR).is_file():
            blockers.append("collector_missing")
        if blockers:
            receipt["preflight_blockers"] = blockers
            receipt["rollout"]["reason"] = "source_preflight_failed"
            receipt["metrics"]["reason"] = "source_preflight_failed"
            return 2
        # Use one canonical root and absolute paths regardless of wrapper subprocess cwd.
        # CI's root is a checkout, not a production state mount.
        env = {**os.environ, "OMOSTATION_STATE_ROOT": str(root), "GIT_TERMINAL_PROMPT": "0"}
        command = ["uv", "run", "--project", str(root / OMO), "--locked", "python", "-m", "omo.cli"]
        raw = output / "rollout-unverified.tmp"
        args = ["audit-rollout"]
        for name, path in AUDIT_REPOS.items():
            args += ["--repos", f"{name}:{(root / path).resolve()}"]
        args += ["--output", str(raw.resolve())]
        rc, _ = invoke(command + args, root, env)
        payload = load_json(raw)
        status, reason = classify_rollout(payload, rc, {n: sources[p] for n, p in AUDIT_REPOS.items()})
        receipt["rollout"] = {"status": status, "reason": reason, "returncode": rc}
        if status.startswith("MEASURED_"):
            write_json(output / "rollout.json", payload)
        raw.unlink(missing_ok=True)
        rc, stdout = invoke(command + ["logs", "audit", "--metrics"], root, env)
        try:
            payload = json.loads(stdout)
        except ValueError:
            payload = None
        status, reason = classify_metrics(payload, rc)
        receipt["metrics"] = {"status": status, "reason": reason, "returncode": rc}
        if status.startswith("MEASURED_"):
            write_json(output / "metrics.json", payload)
        after, after_blockers = checked_sources(root)
        if after != sources or after_blockers:
            receipt["source_readback"] = "CHANGED_OR_UNVERIFIED"
            receipt["rollout"]["status"] = "NOT_MEASURED"
            receipt["rollout"]["reason"] = "source_changed_during_audit"
            receipt["metrics"]["status"] = "NOT_MEASURED"
            receipt["metrics"]["reason"] = "source_changed_during_audit"
            for name in ("rollout.json", "metrics.json"):
                (output / name).unlink(missing_ok=True)
            return 2
        receipt["source_readback"] = "MATCH"
        # Measured drift remains a warning as in the prior schedule; missing,
        # invalid or unexecuted evidence is not a successful measurement.
        for name in ("rollout", "metrics"):
            if receipt[name]["status"] == "MEASURED_DRIFT":
                print(f"::warning::monthly audit {name}: measured drift")
        return 0 if all(receipt[k]["status"].startswith("MEASURED_") for k in ("rollout", "metrics")) else 2
    except (OSError, ValueError, TypeError) as exc:
        receipt["error_type"] = type(exc).__name__
        for key in ("rollout", "metrics"):
            receipt[key]["status"] = "ERROR"
            receipt[key]["reason"] = "audit_runner_error"
            (output / f"{key}.json").unlink(missing_ok=True)
        return 2
    finally:
        # Source/return status only: don't archive raw stderr or unverified data.
        write_json(output / "receipt.json", receipt)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    return run(args.root, args.output_dir.resolve())


if __name__ == "__main__":
    raise SystemExit(main())
