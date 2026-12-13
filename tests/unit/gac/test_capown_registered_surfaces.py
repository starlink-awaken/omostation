"""capability-ownership 反向断言的「已注册」面 = MOF 注册表 ∪ projects-capabilities ∪ script-registry。

背景（2026-12-14 实测）：扫描面是整个 `bin/`，MOF 能力注册表只覆盖 `bin/mof/`；
`bin/` 下 769 个实现里 731 个登记在 `bin/_registry/scripts/**`。不读这个面，
反向断言会把「已登记、只是登记在另一个面」的脚本全报成孤儿能力（765 条 info）。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def capown():
    return _load("capown_faces", "bin/gac/check-capability-ownership.py")


def test_script_registry_paths_are_collected(capown, tmp_path, monkeypatch):
    reg = tmp_path / "scripts" / "governance"
    reg.mkdir(parents=True)
    (reg / "a.yaml").write_text("id: bin/gac/a.py\n", encoding="utf-8")
    (reg / "b.yaml").write_text("id: bin/gac/b.sh\n", encoding="utf-8")
    (reg / "bad.yaml").write_text("no_id: true\n", encoding="utf-8")
    (reg / "broken.yaml").write_text("::: not yaml [\n", encoding="utf-8")
    monkeypatch.setattr(capown, "SCRIPT_REGISTRY_DIR", tmp_path / "scripts")

    assert capown._collect_script_registry_paths() == {"bin/gac/a.py", "bin/gac/b.sh"}


def test_script_registry_dir_absent_is_empty(capown, tmp_path, monkeypatch):
    """面不在这棵树里 (子模块/生成态缺席) ⇒ 空集, 不是异常。"""
    monkeypatch.setattr(capown, "SCRIPT_REGISTRY_DIR", tmp_path / "absent")
    assert capown._collect_script_registry_paths() == set()


def test_reverse_scan_counts_script_registry_as_registered(monkeypatch, capown, capsys):
    """登记在 script-registry 的脚本不得被报成孤儿能力。"""
    monkeypatch.setattr(capown, "_collect_registered", lambda paths: [])
    monkeypatch.setattr(capown, "_collect_projects_capabilities", lambda: [])
    monkeypatch.setattr(capown, "_collect_bos_services", lambda: [])
    monkeypatch.setattr(capown, "_scan_project_impls", lambda: {"bin/gac/registered.py"})
    monkeypatch.setattr(
        capown, "_collect_script_registry_paths", lambda: {"bin/gac/registered.py"}
    )
    monkeypatch.setattr(sys, "argv", ["check-capability-ownership.py"])
    assert capown.main() == 0
    out = capsys.readouterr().out
    assert "IMPL-REGISTERED" not in out


def test_reverse_scan_still_reports_true_orphan(monkeypatch, capown, capsys):
    """反证：不在任何注册面的实现必须仍被点名，否则这道面会把真孤儿一起吞掉。"""
    monkeypatch.setattr(capown, "_collect_registered", lambda paths: [])
    monkeypatch.setattr(capown, "_collect_projects_capabilities", lambda: [])
    monkeypatch.setattr(capown, "_collect_bos_services", lambda: [])
    monkeypatch.setattr(capown, "_scan_project_impls", lambda: {"bin/gac/orphan.py"})
    monkeypatch.setattr(capown, "_collect_script_registry_paths", lambda: set())
    monkeypatch.setattr(sys, "argv", ["check-capability-ownership.py"])
    assert capown.main() == 0
    out = capsys.readouterr().out
    assert "bin/gac/orphan.py" in out
