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


def test_canonical_root_reports_creations_but_not_modifications(tmp_path):
    """主工作区只报新增/删除, 不报修改。

    依据 (2026-12-03 实测): `~/Workspace/.omo/state` 下 128 个文件只有 1 个被
    services.yaml / cron registry 的 outputs 覆盖 ⇒ 修改几乎都来自未登记的后台
    写者, 报修改必然假阳性; 而全量 tests/unit 跑完该面**零新增**, 报新增是干净的。
    """
    module = _load()
    live = tmp_path / "live"
    state = live / ".omo" / "state"
    state.mkdir(parents=True)
    existing = state / "rule-vitality.jsonl"
    existing.write_text("a", encoding="utf-8")
    key = f"{live}:{existing.relative_to(live)}"

    before = {key: "a"}
    existing.write_text("b", encoding="utf-8")  # 后台写者改一下
    # 策略 "created": 修改不报 (后台写者主导)
    changed, created, removed = module._drift(before, {key: "b"}, {live: "created"})
    assert (changed, created, removed) == ([], [], [])

    # 策略 "created": 删除也不报 (SQLite -wal/-shm 这类瞬时文件会自己来去)
    changed, created, removed = module._drift(
        {**before, f"{live}:.omo/state/task-queue.sqlite3-wal": "x"},
        before,
        {live: "created"},
    )
    assert (changed, created, removed) == ([], [], [])

    # 策略 "all": 修改与删除都报 (检出侧, 确定性强)
    changed, created, removed = module._drift(before, {key: "b"}, {live: "all"})
    assert changed == [key]

    (state / "new.json").write_text("{}", encoding="utf-8")
    after = {key: "b", f"{live}:.omo/state/new.json": "c"}
    changed, created, removed = module._drift(before, after, {live: "created"})
    assert created and not changed
