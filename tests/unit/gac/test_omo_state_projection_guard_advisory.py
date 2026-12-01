"""omo-state-projection-guard 的 advisory 语义。

背景: ci-check-runner 对登记项的任何非零退出都计失败（它不认 `gate: false`），
所以「登记进 CI 又只报告不阻断」必须由工具自己的 `--advisory` 表达。
本文件钉住两件事: advisory 恒 exit 0; 且**不是空转** —— 有 halt 时报告里仍在。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TOOL = ROOT / "bin" / "gac" / "omo-state-projection-guard.py"


def _run(*extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(TOOL), *extra],
        cwd=str(ROOT), capture_output=True, text=True, check=False,
    )


def test_advisory_always_exits_zero_and_still_reports() -> None:
    strict = _run()
    advisory = _run("--advisory")

    assert advisory.returncode == 0, advisory.stdout + advisory.stderr
    if strict.returncode != 0:
        # 有真实 halt 时, advisory 不能把发现吞掉（否则等于关掉判据）
        report = _run("--advisory", "--json")
        assert report.returncode == 0
        assert '"ok": false' in report.stdout
        assert "canonical_missing" in report.stdout


def test_strict_mode_still_fails_on_halt() -> None:
    """正反一对: 若当前确有 halt, strict 必须非零 —— 否则 --advisory 的 0 毫无意义。"""
    report = _run("--json")
    if '"ok": true' in report.stdout:
        return  # 平面已干净时无从对照
    assert report.returncode != 0


def test_probe_uses_state_write_plane(monkeypatch, tmp_path: Path) -> None:
    """canonical 的落点是 state 写面 (ADR-0456), 不是检出。

    旧实现探 `WORKSPACE / path` ⇒ 写方按 ADR-0456 落 state 根后, 守卫仍报
    canonical_missing（2026-12-01 实测两条写手已落 state 根仍被报）。
    """
    _run("--advisory")  # 冒烟: 守卫本身要能跑
    import importlib.util
    import os

    spec = importlib.util.spec_from_file_location("guard_probe", TOOL)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["guard_probe"] = mod
    spec.loader.exec_module(mod)

    target = tmp_path / ".omo/state/runtime/demo.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text('{"ok": true}\n', encoding="utf-8")

    monkeypatch.setenv("OMOSTATION_STATE_ROOT", str(tmp_path))
    assert mod.probe(".omo/state/runtime/demo.json")["exists"] is True

    # 只在检出里存在的文件, 按 canonical 语义不算存在（它在旧布局/legacy 面）
    checkout_only = Path(mod.WORKSPACE) / ".omo/state/runtime/checkout-only.json"
    checkout_only.parent.mkdir(parents=True, exist_ok=True)
    checkout_only.write_text("{}\n", encoding="utf-8")
    try:
        assert mod.probe(".omo/state/runtime/checkout-only.json")["exists"] is False
    finally:
        checkout_only.unlink(missing_ok=True)
