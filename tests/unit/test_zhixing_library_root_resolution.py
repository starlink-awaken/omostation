"""2027-01-01 回归: 文档库域化重组后 LIBRARY 解析必须自动落到带 registry 的根。

`~/Documents/@学习进化/_archive/.../织星主权智能操作系统文档库` 被扁平化后,
带 `.library/registry.yaml` 的库迁到 `@管理域/04-记录与归档/@学习进化/_archive/...`;
写死旧路径会让 documents 归零、strategy 阻断。两个资产都按候选顺序取第一个带
registry 的根, 并支持 ZHIXING_LIBRARY_ROOT 显式覆盖。
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOST = ROOT / "bin/panorama/assets/host"

LEGACY_REL = Path(
    "Documents/@学习进化/_archive/基建架构-织星系统文档库/织星主权智能操作系统文档库"
)
MIRROR_REL = Path(
    "Documents/@管理域/04-记录与归档/@学习进化/_archive/"
    "基建架构-织星系统文档库/织星主权智能操作系统文档库"
)


def _stub_probe_utils():
    if "probe_utils" not in sys.modules:
        stub = types.ModuleType("probe_utils")
        stub.redact_secrets = lambda text: text
        sys.modules["probe_utils"] = stub


def _load(asset_name: str, module_name: str):
    _stub_probe_utils()
    loader = importlib.machinery.SourceFileLoader(module_name, str(HOST / asset_name))
    spec = importlib.util.spec_from_loader(module_name, loader)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _make_library(root: Path) -> Path:
    (root / ".library").mkdir(parents=True)
    (root / ".library" / "registry.yaml").write_text("documents: []\n", encoding="utf-8")
    return root


def test_refresh_library_prefers_mirror_when_legacy_flat(monkeypatch, tmp_path):
    monkeypatch.delenv("ZHIXING_LIBRARY_ROOT", raising=False)
    mod = _load("refresh.py.asset", "refresh_asset_library_resolution")
    home = tmp_path / "home"
    mirror = _make_library(home / MIRROR_REL)
    (home / LEGACY_REL).mkdir(parents=True)  # 扁平化残留: 无 .library/registry.yaml
    assert mod._resolve_library_root(home) == mirror


def test_refresh_library_prefers_legacy_when_it_has_registry(monkeypatch, tmp_path):
    monkeypatch.delenv("ZHIXING_LIBRARY_ROOT", raising=False)
    mod = _load("refresh.py.asset", "refresh_asset_library_resolution_legacy")
    home = tmp_path / "home"
    legacy = _make_library(home / LEGACY_REL)
    _make_library(home / MIRROR_REL)
    assert mod._resolve_library_root(home) == legacy


def test_library_env_override_wins(monkeypatch, tmp_path):
    override = tmp_path / "override-lib"
    monkeypatch.setenv("ZHIXING_LIBRARY_ROOT", str(override))
    for asset, name in (
        ("refresh.py.asset", "refresh_asset_library_env"),
        ("strategy_sources.py.asset", "strategy_asset_library_env"),
    ):
        module = _load(asset, name)
        assert module._resolve_library_root(tmp_path / "home") == override


def test_strategy_sources_library_falls_back_to_mirror(monkeypatch, tmp_path):
    monkeypatch.delenv("ZHIXING_LIBRARY_ROOT", raising=False)
    module = _load("strategy_sources.py.asset", "strategy_asset_library_resolution")
    home = tmp_path / "home"
    mirror = _make_library(home / MIRROR_REL)
    (home / LEGACY_REL).mkdir(parents=True)
    assert module._resolve_library_root(home) == mirror
