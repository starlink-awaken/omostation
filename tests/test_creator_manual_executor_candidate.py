from __future__ import annotations

import importlib.util
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / ".omo" / "_truth" / "registry" / "workers.yaml"


def _load_supervisor():
    spec = importlib.util.spec_from_file_location(
        "candidate_orca_codex_supervisor",
        ROOT / "bin" / "gac" / "orca-codex-supervisor.py",
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_contract():
    spec = importlib.util.spec_from_file_location("candidate_bet_ledger", ROOT / "bin" / "plan" / "bet-ledger.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_registry(tmp_path: Path, *, enabled: bool, admission_state: str, mutate=None) -> Path:
    documents = list(yaml.safe_load_all(REGISTRY.read_text(encoding="utf-8")))
    registry = next(document for document in documents if isinstance(document, dict) and "workers" in document)
    worker = next(worker for worker in registry["workers"] if worker.get("id") == "creator-manual")
    worker["enabled"] = enabled
    worker["admission_state"] = admission_state
    if mutate is not None:
        mutate(worker)
    root = tmp_path / "workspace"
    target = root / ".omo" / "_truth" / "registry"
    target.mkdir(parents=True)
    (target / "workers.yaml").write_text(
        "\n---\n".join(yaml.safe_dump(document, sort_keys=False).strip() for document in documents) + "\n",
        encoding="utf-8",
    )
    return root


def test_creator_manual_candidate_is_disabled_until_explicit_promotion(tmp_path: Path) -> None:
    contract = _load_contract()
    root = _write_registry(tmp_path, enabled=False, admission_state="declared")
    profiles = contract.load_provider_attempt_profiles(workspace=root)
    assert "creator_manual" not in profiles


def test_creator_manual_l2_profile_requires_human_gated_failure_path(tmp_path: Path) -> None:
    contract = _load_contract()
    root = _write_registry(tmp_path, enabled=True, admission_state="admitted")
    profile = contract.load_provider_attempt_profiles(workspace=root)["creator_manual"]
    assert profile["operation_level"] == "L2"
    assert profile["write_scope"] == "human_gated"
    assert "awaiting_human_action" in profile["states"]
    assert "failed" in profile["states"]

    def make_unsafe(worker: dict) -> None:
        worker["transports"]["manual_confirm"]["provider_conformance"]["write_scope"] = "bounded"

    unsafe_root = _write_registry(tmp_path / "unsafe", enabled=True, admission_state="admitted", mutate=make_unsafe)
    with pytest.raises(contract.ProviderConformanceError, match="INVALID"):
        contract.load_provider_attempt_profiles(workspace=unsafe_root)


def _binding(supervisor):
    return supervisor._binding(
        workflow_run_id="workflow-001",
        omo_task_id="TASK-CB8452C1-R1",
        packet_id="packet-001",
        packet_hash="sha256:" + "a" * 64,
        omo_dispatch_id="dispatch-001",
        prompt_ref="prompts/task.md",
        prompt_digest="sha256:" + "b" * 64,
    )


def _approval(supervisor, path: Path, *, expires_at: str | None = None) -> tuple[Path, str]:
    approval = {
        "version": 1,
        "approval_id": "approval-001",
        "task_id": "TASK-CB8452C1-R1",
        "approval_status": "granted",
        "approval_scope": "task.promote_apply",
        "requested_operation_level": "L2",
        "expires_at": expires_at
        or (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat().replace("+00:00", "Z"),
        "approved_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "signed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "principal_id": "principal:creator",
        "executor_id": "creator-manual",
        "signature": "creator-signature-placeholder-for-isolated-test",
        "revoked": False,
    }
    path.write_text(yaml.safe_dump(approval, sort_keys=False), encoding="utf-8")
    raw = path.read_bytes()
    return path, "sha256:" + hashlib.sha256(raw).hexdigest()


def _confirmation(supervisor, path: Path, *, expires_at: str | None = None, mutate=None, approval_ref: Path | None = None) -> tuple[Path, Path]:
    binding = _binding(supervisor)
    assert binding is not None
    approval_path = path.parent / ".omo" / "workers" / "runs" / "approval.yaml"
    approval_path.parent.mkdir(parents=True, exist_ok=True)
    approval_path, approval_digest = _approval(supervisor, approval_path)
    if approval_ref is not None:
        approval_path = approval_ref
        approval_digest = "sha256:" + hashlib.sha256(approval_path.read_bytes()).hexdigest()
    payload = {
        "schema": supervisor.HUMAN_CONFIRMATION_SCHEMA,
        "status": "approved",
        "confirmed_by": "creator",
        "confirmation_id": "creator-confirmation-001",
        "signature_ref": "creator://manual-approval/001",
        "workflow_run_id": binding["workflow_run_id"],
        "omo_task_id": binding["omo_task_id"],
        "omo_dispatch_id": binding["omo_dispatch_id"],
        "packet_id": binding["packet_id"],
        "packet_hash": binding["packet_hash"],
        "prompt_digest": binding["prompt_digest"],
        "operation_level": "L2",
        "provider_transport": "creator_manual",
        "omo_approval_ref": str(approval_path),
        "omo_approval_digest": approval_digest,
        "expires_at": expires_at
        or (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat().replace("+00:00", "Z"),
    }
    if mutate is not None:
        mutate(payload)
    payload["confirmation_digest"] = supervisor._digest_payload(payload)
    path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
    return path, approval_path


def test_creator_manual_start_rejects_missing_confirmation_before_runner(tmp_path: Path, monkeypatch) -> None:
    supervisor = _load_supervisor()
    monkeypatch.setenv("OMO_TRUSTED_ROOT", str(tmp_path / ".omo"))
    calls: list[tuple[tuple[str, ...], float]] = []

    def runner(command, timeout):
        calls.append((command, timeout))
        return 0, "{}", ""

    receipt = supervisor.start_supervised_codex(
        workflow_run_id="workflow-001",
        omo_task_id="TASK-CB8452C1-R1",
        packet_id="packet-001",
        packet_hash="sha256:" + "a" * 64,
        omo_dispatch_id="dispatch-001",
        workspace_root=str(tmp_path),
        prompt_ref="prompts/task.md",
        prompt_digest="sha256:" + "b" * 64,
        agent_id="creator-manual",
        codex_executable="/usr/local/bin/codex",
        provider_transport="creator_manual",
        runner=runner,
    )
    assert receipt["ok"] is False
    assert receipt["stage"] == "human_gate"
    assert receipt["reason"] == "human_confirmation_missing"
    assert calls == []


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda payload: payload.update({"omo_dispatch_id": "other-dispatch"}), "human_confirmation_scope_mismatch"),
        (lambda payload: payload.update({"signature_ref": "tampered-after-digest"}), "human_confirmation_digest_mismatch"),
    ],
)
def test_creator_manual_start_rejects_mismatched_confirmation_before_runner(tmp_path: Path, mutate, expected: str, monkeypatch) -> None:
    supervisor = _load_supervisor()
    monkeypatch.setenv("OMO_TRUSTED_ROOT", str(tmp_path / ".omo"))
    confirmation, approval = _confirmation(supervisor, tmp_path / "confirmation.json", mutate=mutate)
    if expected == "human_confirmation_digest_mismatch":
        payload = json.loads(confirmation.read_text(encoding="utf-8"))
        payload["signature_ref"] = "creator://manual-approval/001"
        payload["confirmation_digest"] = "sha256:" + "0" * 64
        confirmation.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
    calls: list[tuple[tuple[str, ...], float]] = []

    def runner(command, timeout):
        calls.append((command, timeout))
        return 0, "{}", ""

    receipt = supervisor.start_supervised_codex(
        workflow_run_id="workflow-001",
        omo_task_id="TASK-CB8452C1-R1",
        packet_id="packet-001",
        packet_hash="sha256:" + "a" * 64,
        omo_dispatch_id="dispatch-001",
        workspace_root=str(tmp_path),
        prompt_ref="prompts/task.md",
        prompt_digest="sha256:" + "b" * 64,
        agent_id="creator-manual",
        codex_executable="/usr/local/bin/codex",
        provider_transport="creator_manual",
        human_confirmation_ref=str(confirmation),
        omo_approval_ref=str(approval),
        omo_root=str(tmp_path / ".omo"),
        runner=runner,
    )
    assert receipt["ok"] is False
    assert receipt["stage"] == "human_gate"
    assert receipt["reason"] == expected
    assert calls == []


def test_creator_manual_start_rejects_expired_confirmation_before_runner(tmp_path: Path, monkeypatch) -> None:
    supervisor = _load_supervisor()
    monkeypatch.setenv("OMO_TRUSTED_ROOT", str(tmp_path / ".omo"))
    expired = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
    confirmation, approval = _confirmation(supervisor, tmp_path / "expired.json", expires_at=expired)

    def runner(command, timeout):
        raise AssertionError("runner must not be called before the human gate")

    receipt = supervisor.start_supervised_codex(
        workflow_run_id="workflow-001",
        omo_task_id="TASK-CB8452C1-R1",
        packet_id="packet-001",
        packet_hash="sha256:" + "a" * 64,
        omo_dispatch_id="dispatch-001",
        workspace_root=str(tmp_path),
        prompt_ref="prompts/task.md",
        prompt_digest="sha256:" + "b" * 64,
        agent_id="creator-manual",
        codex_executable="/usr/local/bin/codex",
        provider_transport="creator_manual",
        human_confirmation_ref=str(confirmation),
        omo_approval_ref=str(approval),
        omo_root=str(tmp_path / ".omo"),
        runner=runner,
    )
    assert receipt["ok"] is False
    assert receipt["stage"] == "human_gate"
    assert receipt["reason"] == "human_confirmation_expired"


@pytest.mark.parametrize("case", ["missing", "expired", "scope_mismatch", "digest_mismatch"])
def test_creator_manual_collect_rejects_before_runner(tmp_path: Path, case: str, monkeypatch) -> None:
    supervisor = _load_supervisor()
    monkeypatch.setenv("OMO_TRUSTED_ROOT", str(tmp_path / ".omo"))
    confirmation_ref = None
    approval_ref = None
    if case == "expired":
        expired = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
        confirmation, approval = _confirmation(supervisor, tmp_path / "expired.json", expires_at=expired)
        confirmation_ref, approval_ref = str(confirmation), str(approval)
    elif case == "scope_mismatch":
        confirmation, approval = _confirmation(
            supervisor,
            tmp_path / "scope.json",
            mutate=lambda payload: payload.update({"omo_dispatch_id": "other-dispatch"}),
        )
        confirmation_ref, approval_ref = str(confirmation), str(approval)
    elif case == "digest_mismatch":
        confirmation, approval = _confirmation(
            supervisor,
            tmp_path / "digest.json",
            mutate=lambda payload: payload.update({"signature_ref": "tampered-after-digest"}),
        )
        payload = json.loads(confirmation.read_text(encoding="utf-8"))
        payload["signature_ref"] = "creator://manual-approval/001"
        payload["confirmation_digest"] = "sha256:" + "0" * 64
        confirmation.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
        confirmation_ref, approval_ref = str(confirmation), str(approval)

    def runner(command, timeout):
        raise AssertionError("runner must not be called before the collect human gate")

    receipt = supervisor.collect_supervised_codex(
        workflow_run_id="workflow-001",
        omo_task_id="TASK-CB8452C1-R1",
        packet_id="packet-001",
        packet_hash="sha256:" + "a" * 64,
        omo_dispatch_id="dispatch-001",
        workspace_root=str(tmp_path),
        prompt_ref="prompts/task.md",
        prompt_digest="sha256:" + "b" * 64,
        agent_id="creator-manual",
        canonical_root_digest="sha256:" + "c" * 64,
        guard_receipt_digest="sha256:" + "d" * 64,
        orca_worktree_id="repo::/tmp/worktree",
        orca_run_id="orca-run-001",
        orca_task_id="orca-task-001",
        orca_dispatch_id="orca-dispatch-001",
        terminal_handle="terminal-001",
        previous_provider_attempt={},
        provider_transport="creator_manual",
        human_confirmation_ref=confirmation_ref,
        omo_approval_ref=approval_ref,
        omo_root=str(tmp_path / ".omo"),
        runner=runner,
    )
    assert receipt["ok"] is False
    assert receipt["stage"] == "human_gate"
    expected = {
        "missing": "human_confirmation_missing",
        "expired": "human_confirmation_expired",
        "scope_mismatch": "human_confirmation_scope_mismatch",
        "digest_mismatch": "human_confirmation_digest_mismatch",
    }
    assert receipt["reason"] == expected[case]


def test_creator_manual_rejects_approval_outside_declared_omo_root(tmp_path: Path, monkeypatch) -> None:
    supervisor = _load_supervisor()
    monkeypatch.setenv("OMO_TRUSTED_ROOT", str(tmp_path / ".omo"))
    confirmation, approval = _confirmation(supervisor, tmp_path / "confirmation.json")

    def runner(command, timeout):
        raise AssertionError("runner must not be called before the path gate")

    receipt = supervisor.start_supervised_codex(
        workflow_run_id="workflow-001",
        omo_task_id="TASK-CB8452C1-R1",
        packet_id="packet-001",
        packet_hash="sha256:" + "a" * 64,
        omo_dispatch_id="dispatch-001",
        workspace_root=str(tmp_path),
        prompt_ref="prompts/task.md",
        prompt_digest="sha256:" + "b" * 64,
        agent_id="creator-manual",
        codex_executable="/usr/local/bin/codex",
        provider_transport="creator_manual",
        human_confirmation_ref=str(confirmation),
        omo_approval_ref=str(approval),
        omo_root=str(tmp_path / "different-omo-root"),
        runner=runner,
    )
    assert receipt["ok"] is False
    assert receipt["stage"] == "human_gate"
    assert receipt["reason"] == "omo_approval_ref_unsafe"
