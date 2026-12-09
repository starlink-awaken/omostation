"""orca-r0-verify 的字段形状钉住面 —— 走真实 CLI 子进程 + 假 orca。

为什么不用 import 函数体: 本处要钉的正是**接线**（真实 subprocess → 真实 PATH →
真实 JSON 解析 → 真实判定），抽函数体直接调会绕开 `_run`/`_parse` 与 PATH 解析。
同族口径见 `tests/unit/gac/test_gate_disparity_triage.py` 的 docstring。

背景 (2026-12-09 实测): 本工具 2026-09-11 按当时形状写, 读 `worker-list` 行的
`workerState` 与 `dispatchStatus`, 以及 `worker-show` 的 `result.worker` /
`result.dispatch` / `result.terminal` 三层嵌套。现行 Orca API 返回的是**扁平**
形状 (`state` / `stage` / `terminalState` 直接挂 list 行与 show 的 result)。
只认旧形状时 `by_worker_state` 恒为 `{unknown: N}`、reconciled=0、取不到样本,
A6 门禁**静默永远红** (实测 100/100 unknown)。

判据必须能同时认两种形状, 且对**都不认**的形状必须红 —— 否则把字段再改一次
就等于关掉这道闸 (AGENTS §7「认不出入口必须与不合规在阻塞面同形」)。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
TOOL = REPO / "bin/gac/orca-r0-verify.py"

# 现行 (扁平) 形状: 与 2026-12-09 本机 `orca orchestration ... --json` 逐字段一致
FLAT_WORKERS = [
    {
        "dispatchId": "ctx_flat_1",
        "taskId": "task_flat_1",
        "runId": "run_flat_1",
        "state": "succeeded",
        "stage": "settled",
        "liveness": "exited",
        "terminal": "structworker_flat_1",
        "terminalState": "released",
        "workspace": "ws::/tmp/a",
        "host": "local",
    },
    {
        "dispatchId": "ctx_flat_2",
        "taskId": "task_flat_2",
        "runId": "run_flat_2",
        "state": "failed",
        "terminalState": "retained",
        "host": "local",
    },
]

# 旧形状: 本仓设计 spec (docs/superpowers/specs/2026-09-11-orca-r0-verify-design.md)
# 记录的 `workerState` + `dispatchStatus`, 以及 show 的三层嵌套
LEGACY_WORKERS = [
    {
        "dispatchId": "ctx_legacy_1",
        "taskId": "task_legacy_1",
        "runId": "run_legacy_1",
        "workerState": "succeeded",
        "dispatchStatus": "completed",
        "terminalState": "released",
    },
]

FLAT_SHOW = {
    "ok": True,
    "result": {
        "dispatchId": "ctx_flat_1",
        "taskId": "task_flat_1",
        "runId": "run_flat_1",
        "state": "succeeded",
        "stage": "settled",
        "terminalState": "released",
        "terminal": "structworker_flat_1",
    },
}

LEGACY_SHOW = {
    "ok": True,
    "result": {
        "dispatch": {
            "id": "ctx_legacy_1",
            "runId": "run_legacy_1",
            "taskId": "task_legacy_1",
            "status": "completed",
        },
        "worker": {"state": "succeeded", "stage": "settled"},
        "terminal": {"state": "released"},
    },
}

READY_STATUS = {
    "ok": True,
    "result": {
        "runtime": {"reachable": True, "state": "ready"},
        "app": {"running": True},
    },
}


def _write_fake_orca(bin_dir: Path, workers: list[dict], show: dict) -> None:
    """造一个按 argv 分发的假 orca —— 不联网、不读宿主态。"""
    bin_dir.mkdir(parents=True, exist_ok=True)
    responses = {
        "status": READY_STATUS,
        "orchestration run-list": {"ok": True, "result": {"runs": []}},
        "orchestration worker-list": {"ok": True, "result": {"workers": workers}},
        "orchestration worker-show": show,
        "host list": {"ok": True, "result": {"hosts": []}},
        "environment list": {"ok": True, "result": {"environments": []}},
    }
    (bin_dir / "orca-responses.json").write_text(
        json.dumps(responses), encoding="utf-8"
    )
    script = bin_dir / "orca"
    script.write_text(
        "#!/usr/bin/env python3\n"
        "import json, sys\n"
        "argv = sys.argv[1:]\n"
        "two = ('orchestration', 'host', 'environment')\n"
        "key = ' '.join(argv[:2]) if len(argv) >= 2 and argv[0] in two else (argv[0] if argv else '')\n"
        "table = json.load(open(__file__.replace('orca', 'orca-responses.json')))\n"
        "sys.stdout.write(json.dumps(table.get(key, {'ok': False, 'error': 'unexpected argv'})))\n",
        encoding="utf-8",
    )
    script.chmod(0o755)


def _run_verifier(tmp_path: Path, workers: list[dict], show: dict) -> dict:
    _write_fake_orca(tmp_path / "bin", workers, show)
    env = dict(os.environ)
    env["PATH"] = f"{tmp_path / 'bin'}{os.pathsep}{env.get('PATH', '')}"
    proc = subprocess.run(
        [sys.executable, str(TOOL), "--json"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc.returncode in (0, 1), f"verifier 未按预期退出: {proc.stderr[:400]}"
    return json.loads(proc.stdout)


def test_current_flat_shape_is_accepted(tmp_path: Path) -> None:
    """现行扁平形状: 门禁必须绿, 且 settlement 读到真实 worker 状态。"""
    report = _run_verifier(tmp_path, FLAT_WORKERS, FLAT_SHOW)
    assert report["ok"] is True, json.dumps(report, ensure_ascii=False)[:800]
    assert report["r0_transactions"]["accepted"] == 1
    assert report["settlement"]["reconciled"] >= 1
    assert report["settlement"]["by_worker_state"].get("unknown", 0) == 0


def test_legacy_nested_shape_is_still_accepted(tmp_path: Path) -> None:
    """旧形状 (设计 spec 记录的形态) 不得被打断 —— 两种都认。"""
    report = _run_verifier(tmp_path, LEGACY_WORKERS, LEGACY_SHOW)
    assert report["ok"] is True, json.dumps(report, ensure_ascii=False)[:800]
    assert report["r0_transactions"]["accepted"] == 1


def test_unknown_shape_is_red_not_vacuously_green(tmp_path: Path) -> None:
    """牙齿: 字段两种形状都不认时必须红 —— 否则改一次字段等于关掉这道闸。"""
    workers = [{"dispatchId": "ctx_x", "someFutureField": "succeeded", "terminalState": "released"}]
    report = _run_verifier(tmp_path, workers, {"ok": True, "result": {}})
    assert report["ok"] is False
    assert report["settlement"]["by_worker_state"].get("unknown") == 1
