"""DEBT-INTEGRITY 的合同测试: debt.yaml::seed_items 与 items 目录的双向一致性。

缺陷背景 (2026-11-09 实锤): 原判据只有**单向** (seed_items → 磁盘存在),
于是「文件存在但未登记」的条目对 ledger 完全不可见 —— `load_debt_ledger`
只遍历 seed_items, 未登记的条目不进 dashboard / metrics / review queue /
action packet, 也没有任何告警。实测 21 个孤儿文件, 其中 7 个 `identified`
(high/medium) + 1 个 `in_progress`, 即「活债务 + 逾期未复审 + 零可见」。

本测试锁住四件事:
1. **反向判据有牙齿**: 从 seed_items 里删掉一条, 必须点名那个孤儿文件并 exit 1;
2. **正向判据仍有牙齿**: 登记一个不存在的文件, 必须点名并 exit 1;
3. **空 seed_items 不被静默放过** (那等于账本整块消失);
4. **对齐状态下常绿**: 真实仓库 exit 0 —— 这条是「检测器没空转」的自证,
   判据在它自己交付的那一刻起必须真的命中过。
"""

from __future__ import annotations

import importlib.util
import io
import json
from contextlib import redirect_stdout
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "bin" / "gac" / "debt-integrity-check.py"


def _load_module(workspace: Path, registry: Path, *, isolate: bool = True):
    spec = importlib.util.spec_from_file_location("debt_integrity_check", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.WORKSPACE = workspace
    module.DEBT_REGISTRY = registry
    if isolate:
        module.state_root = lambda: workspace
    return module


def _run(module) -> tuple[int, str]:
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = module.main()
    return rc, buf.getvalue()


def _run_json(module) -> tuple[int, dict]:
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = module.main(["--json"])
    return rc, json.loads(buf.getvalue())


def _make_workspace(tmp_path: Path, item_names: list[str], seed_names: list[str]) -> tuple[Path, Path]:
    """自建最小工作区: .omo/debt/items/*.yaml + .omo/_truth/registry/debt.yaml。"""
    items_dir = tmp_path / ".omo" / "debt" / "items"
    items_dir.mkdir(parents=True, exist_ok=True)
    for name in item_names:
        (items_dir / name).write_text(
            yaml.safe_dump({"id": name.removesuffix(".yaml"), "lifecycle_state": "identified"}),
            encoding="utf-8",
        )
    registry = tmp_path / ".omo" / "_truth" / "registry" / "debt.yaml"
    registry.parent.mkdir(parents=True, exist_ok=True)
    registry.write_text(
        yaml.safe_dump(
            {
                "items_dir": ".omo/debt/items",
                "seed_items": [f".omo/debt/items/{n}" for n in seed_names],
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return tmp_path, registry


def test_aligned_fixture_is_measured(tmp_path) -> None:
    workspace, registry = _make_workspace(tmp_path, ["A.yaml", "B.yaml"], ["A.yaml", "B.yaml"])
    module = _load_module(workspace, registry)
    rc, report = _run_json(module)
    assert rc == 0 and report["ok"] is True and report["measured"] is True
    assert report["registered_count"] == 2
    assert report["missing"] == report["orphans"] == []


def test_real_repository_is_aligned_and_green() -> None:
    """真实仓库: 两个方向都对齐 —— 检测器没空转的自证。"""
    module = _load_module(ROOT, ROOT / ".omo" / "_truth" / "registry" / "debt.yaml", isolate=False)
    rc, report = _run_json(module)
    if report["measured"] is False:
        assert report["reason"] == "missing_input"
        pytest.skip("Live debt items absent: integrity unmeasured")
    assert rc == 0, report
    assert report["registered_count"] > 0 and report["missing"] == report["orphans"] == []


def test_reverse_direction_names_the_orphan(tmp_path: Path) -> None:
    """文件在、登记不在 → 必须点名那个孤儿并 exit 1。"""
    workspace, registry = _make_workspace(
        tmp_path,
        item_names=["A.yaml", "B.yaml"],
        seed_names=["A.yaml"],  # B.yaml 故意不登记
    )
    module = _load_module(workspace, registry)
    rc, out = _run(module)
    assert rc == 1
    assert ".omo/debt/items/B.yaml" in out
    assert "not registered" in out
    # 正向方向不得因反向失败而沉默 —— 两条都该报
    assert "registered but absent" not in out  # A 存在, 不该有正向违规


def test_forward_direction_names_the_missing_file(tmp_path: Path) -> None:
    """登记一个不存在的文件 → 必须点名并 exit 1 (原有判据未被削弱)。"""
    workspace, registry = _make_workspace(
        tmp_path,
        item_names=["A.yaml"],
        seed_names=["A.yaml", "GHOST.yaml"],
    )
    module = _load_module(workspace, registry)
    rc, out = _run(module)
    assert rc == 1
    assert ".omo/debt/items/GHOST.yaml" in out
    assert "registered but absent" in out


def test_empty_seed_items_is_rejected(tmp_path: Path) -> None:
    """空 seed_items 不得静默通过 (那等于账本整块消失)。"""
    workspace, registry = _make_workspace(tmp_path, item_names=[], seed_names=[])
    module = _load_module(workspace, registry)
    rc, out = _run(module)
    assert rc == 1
    assert "debt system is empty" in out


def test_missing_implicit_state_is_not_measured(tmp_path, monkeypatch):
    workspace, registry = _make_workspace(tmp_path, [], ["A.yaml"])
    (workspace / ".omo" / "debt" / "items").rmdir()
    monkeypatch.delenv("OMOSTATION_STATE_ROOT", raising=False)
    monkeypatch.delenv("OMOSTATION_HOME", raising=False)
    module = _load_module(workspace, registry)
    rc, report = _run_json(module)
    assert rc == 0 and report["measured"] is False
    assert report["reason"] == "missing_input"
    assert report["registered_count"] == 1


def test_declared_missing_state_is_still_defect(tmp_path, monkeypatch):
    workspace, registry = _make_workspace(tmp_path, [], ["A.yaml"])
    (workspace / ".omo" / "debt" / "items").rmdir()
    monkeypatch.setenv("OMOSTATION_STATE_ROOT", str(workspace))
    module = _load_module(workspace, registry)
    rc, report = _run_json(module)
    assert rc == 1 and report["measured"] is True and report["ok"] is False
    assert report["missing"] == [".omo/debt/items/A.yaml"]


def test_gate_consumes_structured_unmeasured_without_hiding_missing_registry(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("debt_gate", ROOT / "bin/gac/gac-local-gate.py")
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    assert "--json" in gate.REQUIRED_COMMAND_FLAGS["debt-integrity-check"]
    effective = {row["id"]: row["command"] for row in gate.GATES_LIST}
    assert "--json" in effective["debt-integrity-check"]

    workspace, registry = _make_workspace(tmp_path, [], ["A.yaml"])
    (workspace / ".omo/debt/items").rmdir()
    monkeypatch.delenv("OMOSTATION_STATE_ROOT", raising=False)
    monkeypatch.delenv("OMOSTATION_HOME", raising=False)
    module = _load_module(workspace, registry)
    rc, report = _run_json(module)
    assert rc == 0
    assert gate._declared_not_measured({"stdout": json.dumps(report)}) == "missing_input"
    registry.unlink()
    rc, report = _run_json(module)
    assert rc == 1
    assert gate._declared_not_measured({"stdout": json.dumps(report)}) is None


def test_configured_state_resolver_failure_does_not_fall_back(tmp_path, monkeypatch):
    workspace, registry = _make_workspace(tmp_path, ["A.yaml"], ["A.yaml"])
    monkeypatch.setenv("OMOSTATION_STATE_ROOT", str(tmp_path / "different"))
    module = _load_module(workspace, registry)
    module.state_root = None
    rc, report = _run_json(module)
    assert rc == 1 and report["findings"] == ["state_root_resolver_unavailable"]


def test_registered_path_must_resolve_to_real_item_in_state_root(tmp_path):
    workspace, registry = _make_workspace(tmp_path / "state", [], ["A.yaml"])
    outside = tmp_path / "A.yaml"
    outside.write_text("id: outside\n")
    item = workspace / ".omo/debt/items/A.yaml"
    item.symlink_to(outside)
    module = _load_module(workspace, registry)
    rc, report = _run_json(module)
    assert rc == 1 and report["measured"] is True
    assert report["missing"] == [".omo/debt/items/A.yaml"]
