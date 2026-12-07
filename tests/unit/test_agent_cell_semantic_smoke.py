import importlib.util
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "bin/ssot/agent-cell-semantic-smoke.py"

# `run_smoke` 要 `from omo.resident.task_queue import TaskQueue` 等。`projects/omo`
# 未 init (干净检出) 时脚本自身抛可读的 `RuntimeError: OMO source is unavailable;
# initialize projects/omo` —— 缺席属检出形态, 不是回归, 故跳过并指名备齐命令。
# 同族纪律见 TESTS-UNIT-CLEAN-CHECKOUT-RED (#5382/#5383)。
_requires_omo = pytest.mark.skipif(
    not (ROOT / "projects/omo/src/omo/__init__.py").is_file(),
    reason=(
        "omo 内核缺席 (projects/omo 未 init / 干净检出) —— run_smoke 要 import "
        "omo.resident/omo.workflow; 先 `git submodule update --init projects/omo`"
    ),
)


def _module():
    spec = importlib.util.spec_from_file_location("agent_cell_semantic_smoke", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@_requires_omo
def test_semantic_smoke_persists_and_reloads_role_capsule_mesh_queue(tmp_path, monkeypatch) -> None:
    module = _module()
    monkeypatch.setattr(module, "STATE_DIR", tmp_path)
    report = module.run_smoke()

    assert report["ok"] is True
    assert report["claims_authority_invoked"] is False
    assert report["external_side_effects"] == "none"
    assert report["value_claim"] == "NOT_PROVEN"
    assert (tmp_path / "roles.jsonl").is_file()
    assert (tmp_path / "capsules.jsonl").is_file()
    assert list((tmp_path / ".omo").rglob("events.jsonl"))
    assert (tmp_path / "task-queue.sqlite3").is_file()
    assert (tmp_path / "semantic-smoke-receipts.jsonl").is_file()


@_requires_omo
def test_second_semantic_smoke_reuses_roles_and_chains_receipts(tmp_path, monkeypatch) -> None:
    module = _module()
    monkeypatch.setattr(module, "STATE_DIR", tmp_path)
    first = module.run_smoke()
    second = module.run_smoke()
    verification = module.verify_latest()

    assert first["ok"] and second["ok"]
    assert first["capsule_id"] != second["capsule_id"]
    assert verification["verdict"] == "PASS"
    assert verification["receipt_count"] == 2
    assert verification["chain_ok"] is True
    assert verification["digests_ok"] is True
    assert verification["bindings_ok"] is True
    assert verification["lifecycle_ok"] is True


def test_verify_latest_is_empty_before_first_run(tmp_path, monkeypatch) -> None:
    module = _module()
    monkeypatch.setattr(module, "STATE_DIR", tmp_path)
    report = module.verify_latest()
    assert report == {
        "schema": "agent-cell-semantic-smoke/v1",
        "ok": True,
        "verdict": "EMPTY",
        "receipt_count": 0,
    }


def test_runtime_supports_deployed_root_and_state_overrides(tmp_path, monkeypatch) -> None:
    repo_root = tmp_path / "workspace"
    state_dir = tmp_path / "state"
    monkeypatch.setenv("AGENT_CELL_ROOT", str(repo_root))
    monkeypatch.setenv("AGENT_CELL_STATE_DIR", str(state_dir))
    spec = importlib.util.spec_from_file_location(
        "agent_cell_semantic_runtime_test",
        ROOT / "bin/ssot/agent-cell-semantic-smoke.py",
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.ROOT == repo_root.resolve()
    assert module.STATE_DIR == state_dir.resolve()


@_requires_omo
def test_state_dir_follows_omostation_state_root_declared_after_import(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AGENT_CELL_STATE_DIR", raising=False)
    monkeypatch.delenv("OMOSTATION_STATE_ROOT", raising=False)
    module = _module()
    assert module.STATE_DIR is None
    monkeypatch.setenv("OMOSTATION_STATE_ROOT", str(tmp_path))
    assert module._state_dir().resolve() == (tmp_path / ".omo/state/agent-cell/semantic").resolve()
    report = module.run_smoke()
    assert report["ok"] is True
    assert module.verify_latest()["verdict"] == "PASS"
