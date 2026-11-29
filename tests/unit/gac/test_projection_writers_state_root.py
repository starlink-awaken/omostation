"""两个 runtime 投影写手的写面解析（ADR-0456）。

背景: `cross-domain-trend.py` / `predictive-governance.py` 原先用**模块级常量**
`DEFAULT_OUTPUT = WORKSPACE / ".omo/state/runtime/..."` —— import 时就把根冻结,
之后即使声明 `OMOSTATION_STATE_ROOT` 也写不回状态根（AGENTS.md §7「写路径要在调用
时刻解析」）。改为调用时刻经 `repo_root.state_root()` 解析。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = {
    "cross-domain-trend": (
        ROOT / "bin" / "gac" / "cross-domain-trend.py",
        Path(".omo/state/runtime/cross-domain-trend.json"),
    ),
    "predictive-governance": (
        ROOT / "bin" / "gac" / "predictive-governance.py",
        Path(".omo/state/runtime/predictive-governance.json"),
    ),
}


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(f"proj_writer_{name}", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[f"proj_writer_{name}"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_output_follows_declared_state_root(monkeypatch, tmp_path: Path) -> None:
    """声明了状态根 → 写面跟着走（这是本轮修复的目标）。"""
    monkeypatch.setenv("OMOSTATION_STATE_ROOT", str(tmp_path))
    for name, (path, rel) in SCRIPTS.items():
        mod = _load(name, path)
        assert Path(mod.default_output()) == tmp_path / rel, name


def test_output_falls_back_to_checkout_when_undeclared(monkeypatch) -> None:
    """未声明 → 与历史布局逐字节相同（回落检出根, 不是某个写死的绝对路径）。"""
    monkeypatch.delenv("OMOSTATION_STATE_ROOT", raising=False)
    for name, (path, rel) in SCRIPTS.items():
        mod = _load(name, path)
        out = Path(mod.default_output())
        assert out.name == rel.name, name
        assert out == ROOT / rel, name
