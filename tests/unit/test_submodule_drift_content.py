"""子模块漂移判据的「内容核对」——指针落后时, 声明面缺口要单独可见.

债 OMO-DEBT-SUBMODULE-DRIFT-GATE-SILENCED-BY-POINTER-MOVE: 旧判据只比 gitlink 与
origin/main 的祖先关系, 于是一次 re-pin 就能让「pin 缺席而 origin/main 存在」的声明
从根仓可见面消失且门禁仍绿。这里钉住 declaration_surface_drift 的行为与 fail-safe。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "bin" / "gac" / "check-submodule-pointer-drift.py"


def _load():
    spec = importlib.util.spec_from_file_location("sub_drift", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["sub_drift"] = module
    spec.loader.exec_module(module)
    return module


def test_unknown_submodule_has_no_declaration_surface() -> None:
    mod = _load()
    assert mod.DECLARATION_SURFACES.get("projects/does-not-exist") is None
    assert mod.declaration_surface_drift("projects/does-not-exist", "a" * 40, "b" * 40) is None


def test_missing_git_objects_are_unverifiable_not_silent() -> None:
    """对象取不到时返回 unverifiable —— 不静默返回 None(那会与「无漂移」同形)。"""
    mod = _load()
    result = mod.declaration_surface_drift("projects/ecos", "0" * 40, "0" * 40)
    # 必须显式报 unverifiable; 静默返回 None 会与「无漂移」同形 (这正是要防的)
    assert result is not None and result.get("unverifiable") is True


def test_ecos_surface_is_declared() -> None:
    mod = _load()
    assert mod.DECLARATION_SURFACES["projects/ecos"].endswith("m1/governance")
