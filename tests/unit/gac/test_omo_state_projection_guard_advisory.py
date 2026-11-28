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
