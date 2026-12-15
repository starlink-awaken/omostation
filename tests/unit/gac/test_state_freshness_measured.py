#!/usr/bin/env python3
"""state-freshness-check 的聚合层诚实: 一个目标都没测到时必须自报未测成。

`STATE_FILES` 的目标**全部**是 `optional` (runtime/生成态), 代码里逐个
「缺失 = OK」是刻意取舍 (见 STATE_FILES 注释: 这些文件在 fresh checkout 按构造
不存在)。但聚合起来, 在 CI 干净检出上等于「一个都没测成却报 PASS」——
门禁永不失败等于没有门禁。

逐个取舍不变, 只是聚合层必须自报 `measured: false`, 由 gac-local-gate
归 `not_measured` (该 check 的门禁命令本就带 `--json`)。
"""

from __future__ import annotations

import importlib.util
import json
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TARGETS = [(".omo/state/governance.jsonl", ("timestamp",), {"optional": True})]


def _load():
    spec = importlib.util.spec_from_file_location(
        "state_freshness_measured", ROOT / "bin" / "gac" / "state-freshness-check.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run(tmp_path: Path, monkeypatch, files: dict[str, str]) -> dict:
    mod = _load()
    monkeypatch.setattr(mod, "STATE_FILES", TARGETS)
    monkeypatch.setattr(mod, "WORKSPACE", tmp_path)
    monkeypatch.setattr(mod, "runtime_state_root", lambda: tmp_path)
    for rel, content in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return mod.run_check()


def test_all_targets_absent_self_reports_not_measured(tmp_path, monkeypatch) -> None:
    report = _run(tmp_path, monkeypatch, {})
    assert report["files_checked"] == 1
    assert report["measured"] is False
    assert report["reason"] == "missing_input"
    assert report["ok"] is True, "逐个 optional 缺失仍算 OK —— 变的是聚合层, 不是逐个取舍"


def test_one_target_present_is_measured(tmp_path, monkeypatch) -> None:
    """反证：只要有一个目标在位就照测, 不得连带降级成「没测成」。"""
    fresh = datetime.now(UTC).isoformat()
    report = _run(
        tmp_path,
        monkeypatch,
        {".omo/state/governance.jsonl": json.dumps({"timestamp": fresh}) + "\n"},
    )
    assert report["measured"] is True
    assert report["reason"] is None
    assert report["files_stale"] == 0


def test_human_output_says_not_measured(tmp_path, monkeypatch, capsys) -> None:
    """只改 --json 不够 —— 人读输出也不得把「没测成」印成 PASS。"""
    mod = _load()
    monkeypatch.setattr(mod, "STATE_FILES", TARGETS)
    monkeypatch.setattr(mod, "WORKSPACE", tmp_path)
    monkeypatch.setattr(mod, "runtime_state_root", lambda: tmp_path)
    report = mod.run_check()
    mod.print_human(report)
    out = capsys.readouterr().out
    assert "未测成" in out


def test_gate_reads_the_not_measured_contract() -> None:
    """接线 pin：门禁命令本就带 --json, 否则 measured 读不到。"""
    spec = importlib.util.spec_from_file_location(
        "gate_state_freshness", ROOT / "bin" / "gac" / "gac-local-gate.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    effective = {g["id"]: g["command"] for g in mod.GATES_LIST}
    assert "--json" in effective["state-freshness-check"]
    assert mod._declared_not_measured(
        {"stdout": json.dumps({"measured": False, "reason": "missing_input"})}
    ) == "missing_input"
