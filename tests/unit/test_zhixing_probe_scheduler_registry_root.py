"""2027-01-01: probe_scheduler 与 scheduler collector 的 registry root 同口径。

collector (`collectors/scheduler.py`) 的 `registry_root()` 优先 `PANORAMA_CODE_ROOT`
发布者检出、回退工作区 —— 2027-01-01 现场对账发现 refresh.py.asset 的
`probe_scheduler()` 仍钉死 `WORKSPACE` (~左侧主检出), 两棵检出新旧不一时探针与
collector 各说各话。修复: 探针复用 `registry_root()`, 返回值带 `registry_root`
字段便于在驾驶舱看出读数来源。
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ASSET = ROOT / "bin/panorama/assets/host/refresh.py.asset"


def _load():
    if "probe_utils" not in sys.modules:
        stub = types.ModuleType("probe_utils")
        stub.redact_secrets = lambda text: text
        sys.modules["probe_utils"] = stub
    loader = importlib.machinery.SourceFileLoader("refresh_asset_sched_root", str(ASSET))
    spec = importlib.util.spec_from_loader("refresh_asset_sched_root", loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules["refresh_asset_sched_root"] = module
    loader.exec_module(module)
    return module


def _install_fake_collector(monkeypatch, root: Path, seen: dict):
    """替换函数内 `from collectors.scheduler import ...` 的解析目标。"""
    (root / "bin").mkdir(parents=True, exist_ok=True)
    (root / "bin/scheduler-compile.py").write_text("# fake compiler\n", encoding="utf-8")
    pkg = types.ModuleType("collectors")
    sched = types.ModuleType("collectors.scheduler")
    sched.registry_root = lambda: root

    def fake_run_cmd(argv, timeout=20, cwd=None):
        seen["argv"] = argv
        seen["cwd"] = cwd
        return json.dumps({"ok": True, "drift_count": 0, "orphan_count": 0})

    sched._run_cmd = fake_run_cmd
    pkg.scheduler = sched
    monkeypatch.setitem(sys.modules, "collectors", pkg)
    monkeypatch.setitem(sys.modules, "collectors.scheduler", sched)


def test_probe_scheduler_uses_collector_registry_root(monkeypatch, tmp_path) -> None:
    module = _load()
    seen: dict = {}
    _install_fake_collector(monkeypatch, tmp_path, seen)

    payload = module.probe_scheduler()

    assert seen["cwd"] == tmp_path, "探针必须用 collector 的 registry_root 作 cwd"
    assert seen["cwd"] != module.WORKSPACE or tmp_path == module.WORKSPACE
    assert "bin/scheduler-compile.py" in seen["argv"]
    assert payload["registry_root"] == str(tmp_path)
    assert payload["state"] == "OBSERVED"
    assert payload["ok"] is True


def test_probe_scheduler_registry_root_field_reflects_publisher_checkout(
    monkeypatch, tmp_path
) -> None:
    """`registry_root` 字段要如实反映读数来源 —— 发布者检出与工作区检出不同时,
    驾驶舱必须能看出探针读的是哪一棵。"""
    module = _load()
    seen: dict = {}
    publisher = tmp_path / "code-main"
    (publisher / "bin").mkdir(parents=True)
    _install_fake_collector(monkeypatch, publisher, seen)

    payload = module.probe_scheduler()

    assert payload["registry_root"] == str(publisher)
    assert str(module.WORKSPACE) != str(publisher)
