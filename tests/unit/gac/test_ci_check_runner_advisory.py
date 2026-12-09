"""ci-check-runner 必须把 advisory(gate:false) 工具的读数**显出来**。

背景（2026-12-09 实证）: `run_surfaces` 只在工具**失败**时填 `detail`，而 `main` 的
人读输出又只在**失败**时打印 `detail` ⇒ 两边一叠加，**登记在册的 advisory 工具的读数
在 CI 日志里一条都看不到**（实测 omo-state-projection-guard 的 10 条 finding、
check-uv-lock-drift 的 8 条漂移、debt-review-scheduler 的 7 条逾期, 全是 `detail: ''`）。

「登记了但看不见」等于没登记 —— 这正是 `tests/unit/gac/test_omo_state_projection_guard_advisory.py`
只验了「工具自己仍在报告」而漏掉的那一半。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

MOD_PATH = Path(__file__).resolve().parents[3] / "bin" / "gac" / "ci-check-runner.py"


def _load_runner():
    spec = importlib.util.spec_from_file_location("ci_check_runner", MOD_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["ci_check_runner"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_advisory_detail_is_captured(monkeypatch) -> None:
    mod = _load_runner()
    fake = {
        "surfaces": [
            {
                "id": "syn-advisory",
                "tool": "bin/gac/check-uv-lock-drift.py",
                "workflow": "governance-check.yml",
                "gate": False,
                "args": ["--advisory"],
                "status": "active",
            }
        ]
    }
    monkeypatch.setattr(mod, "_load_yaml", lambda *a, **k: fake)
    report = mod.run_surfaces("governance-check.yml")
    (r,) = report["results"]
    assert r["ok"] is True and r["advisory"] is True
    assert "漂移" in r["detail"], "advisory 的读数被整段丢弃 ⇒ 登记等于没登记"


def test_non_advisory_passing_detail_stays_empty(monkeypatch) -> None:
    """反面: 非 advisory 且通过的工具不该把 stdout 灌进 detail（保持输出干净）。"""
    mod = _load_runner()
    fake = {
        "surfaces": [
            {
                "id": "syn-normal",
                "tool": "bin/gac/check-uv-lock-drift.py",
                "workflow": "governance-check.yml",
                "gate": True,
                "args": ["--advisory"],
                "status": "active",
            }
        ]
    }
    monkeypatch.setattr(mod, "_load_yaml", lambda *a, **k: fake)
    report = mod.run_surfaces("governance-check.yml")
    (r,) = report["results"]
    assert r["ok"] is True and r["advisory"] is False
    assert r["detail"] == ""


def test_main_prints_advisory_detail(monkeypatch, capsys) -> None:
    """人读输出同样要带出 advisory 读数（否则 CI 日志里还是没有）。"""
    mod = _load_runner()
    monkeypatch.setattr(
        mod,
        "run_surfaces",
        lambda wf: {
            "ok": True,
            "workflow": wf,
            "selected": 1,
            "failures": 0,
            "results": [
                {"tool": "bin/gac/demo.py", "ok": True, "advisory": True, "detail": "关键读数: 7 条逾期未复审"}
            ],
        },
    )
    monkeypatch.setattr(sys, "argv", ["ci-check-runner", "--workflow", "governance-check.yml"])
    assert mod.main() == 0
    out = capsys.readouterr().out
    assert "关键读数: 7 条逾期未复审" in out, out


def test_main_keeps_failure_format(monkeypatch, capsys) -> None:
    """失败行的既有格式（`— 末行`）不变。"""
    mod = _load_runner()
    monkeypatch.setattr(
        mod,
        "run_surfaces",
        lambda wf: {
            "ok": False,
            "workflow": wf,
            "selected": 1,
            "failures": 1,
            "results": [
                {"tool": "bin/gac/demo.py", "ok": False, "advisory": False, "detail": "boom"}
            ],
        },
    )
    monkeypatch.setattr(sys, "argv", ["ci-check-runner", "--workflow", "governance-check.yml"])
    assert mod.main() == 1
    assert "— boom" in capsys.readouterr().out
