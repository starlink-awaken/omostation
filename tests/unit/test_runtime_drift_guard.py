"""运行态面漂移守卫（tests/conftest.py）的自证 —— 检测器不得是空转的。

本文件在 CI 白名单里（`governance-check.yml`），所以「守卫被删了/不生效了」这件事
由本文件的存废兜底；但「守卫在但不咬人」只能由这里咬。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFTEST = ROOT / "tests" / "conftest.py"


def _load():
    spec = importlib.util.spec_from_file_location("runtime_drift_guard", CONFTEST)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["runtime_drift_guard"] = module
    spec.loader.exec_module(module)
    return module


def test_guard_module_is_present_and_exposes_the_hooks():
    module = _load()
    assert CONFTEST.is_file(), "tests/conftest.py 不在了 —— 守卫本体消失"
    for hook in ("pytest_sessionstart", "pytest_sessionfinish"):
        assert callable(getattr(module, hook, None)), hook


def test_snapshot_detects_a_modified_file(tmp_path):
    """检测器自证: 同一 tmp 根, 改一个字节, 快照必须不同。"""
    module = _load()
    state = tmp_path / ".omo" / "state"
    state.mkdir(parents=True)
    target = state / "x.json"
    target.write_text("a", encoding="utf-8")

    before = module._snapshot_roots([tmp_path])
    assert any(k.endswith("x.json") for k in before), before

    target.write_text("b", encoding="utf-8")
    after = module._snapshot_roots([tmp_path])

    assert before != after, "改了一个字节而快照不变 —— 检测器是空转的"


def test_snapshot_detects_a_created_file(tmp_path):
    module = _load()
    state = tmp_path / ".omo" / "state"
    state.mkdir(parents=True)
    before = module._snapshot_roots([tmp_path])

    (state / "new.json").write_text("{}", encoding="utf-8")
    after = module._snapshot_roots([tmp_path])

    assert len(after) == len(before) + 1


def test_snapshot_absent_plane_is_empty_not_an_error(tmp_path):
    """缺席即诚实: 干净检出里没有运行态面时返回空, 不抛。"""
    module = _load()
    assert module._snapshot_roots([tmp_path]) == {}
