"""scene_v2 测试的公共隔离。

这些用例跑 `bin/ssot/journey-engine.py` / `calibration-engine.py`，它们经 subprocess
调 omo / scene-outcome-recorder 写 agent-beliefs（运行态面）。不隔离会把
`.omo/state/agent-beliefs/{audit.log,index.yaml}` 写进检出（读侧根），被零污染守卫拦下。

omo 的 belief 写侧根是 `state_root()`（ADR-0456），故用 env 把写面指向 tmp。
"""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolate_omo_state_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OMOSTATION_STATE_ROOT", str(tmp_path / "omo-state"))
