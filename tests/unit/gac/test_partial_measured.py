#!/usr/bin/env python3
"""子检查级的「部分未测成」必须显形 —— 不能把「只查了一半」报成「全查过了」。

背景：`check-dual-track-purity` 是 `gate: true` 的阻断档，但它的两个子检查输入面
不同命：

- `collab-dualtrack.yaml` 被 git 跟踪 ⇒ CI 里在；
- brief 投影在 `.omo/state/runtime/`（gitignore `.gitignore:301`）⇒ CI 干净检出按构造缺席。

它自己早就算出了 `complete` / `status: "skipped"`，但门禁调用不带 `--json` ⇒
那个信号根本没输出；就算输出，`_declared_not_measured` 也只认 `measured`。
⇒ brief 泄漏那半边在 CI 里**结构性不生效**，而报告读起来像「全查过了」。

契约：check 在 `--json` 里报 `partial: true` + `parts`，门禁把它单列进
`partial_checks`（不进总体红、也不丢已跑那半边的真发现）。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


def _load(rel: str, name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _dtp(tmp_path: Path, monkeypatch, *, dualtrack: bool, brief: bool):
    mod = _load("bin/gac/check-dual-track-purity.py", "dtp_partial")
    monkeypatch.setattr(mod, "DUALTRACK_YAML", tmp_path / "collab-dualtrack.yaml")
    monkeypatch.setattr(mod, "brief_md", lambda: tmp_path / "brief.md")
    if dualtrack:
        (tmp_path / "collab-dualtrack.yaml").write_text(
            "throughput_track:\n  silent_loss: 0\n", encoding="utf-8"
        )
    if brief:
        (tmp_path / "brief.md").write_text("# brief\n\n## 产能轨\n\n正常\n", encoding="utf-8")
    return mod


def test_brief_absent_reports_partial(tmp_path, monkeypatch, capsys) -> None:
    mod = _dtp(tmp_path, monkeypatch, dualtrack=True, brief=False)
    assert mod.main(["--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["partial"] is True
    assert payload["parts"]["brief"] == {"measured": False, "reason": "missing_input"}
    assert payload["parts"]["dualtrack"]["measured"] is True


def test_brief_present_is_complete(tmp_path, monkeypatch, capsys) -> None:
    """反证：两面都在位时不该报 partial —— 否则 partial 也变成恒真。"""
    mod = _dtp(tmp_path, monkeypatch, dualtrack=True, brief=True)
    mod.main(["--json"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["partial"] is False
    assert payload["parts"]["brief"]["measured"] is True


def test_partial_does_not_mask_a_real_dualtrack_finding(tmp_path, monkeypatch, capsys) -> None:
    """关键反证：brief 缺席时，dualtrack 那半边仍必须阻断。

    这正是「整check 报 measured:false」会丢掉的東西 —— 所以 partial 只能进
    `partial_checks`，不能翻转阻断语义。
    """
    mod = _dtp(tmp_path, monkeypatch, dualtrack=True, brief=False)
    (tmp_path / "collab-dualtrack.yaml").write_text(
        "throughput_track:\n  silent_loss: 0\n  scenario_total: 5\n", encoding="utf-8"
    )
    assert mod.main(["--json"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["partial"] is True


def test_human_output_says_partial(tmp_path, monkeypatch, capsys) -> None:
    mod = _dtp(tmp_path, monkeypatch, dualtrack=True, brief=False)
    mod.main([])
    out = capsys.readouterr().out
    assert "部分未测成" in out
    assert "brief" in out


@pytest.mark.parametrize("contaminated", [False, True])
def test_gate_wiring_and_partial_surface(tmp_path, monkeypatch, contaminated) -> None:
    """接线 + 消费：门禁给这件补 `--json`，并把 `partial` 收进 `partial_checks`。"""
    spec = importlib.util.spec_from_file_location(
        "gate_partial", ROOT / "bin" / "gac" / "gac-local-gate.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    assert "--json" in mod.REQUIRED_COMMAND_FLAGS.get("check-dual-track-purity", ())
    effective = {g["id"]: g["command"] for g in mod.GATES_LIST}
    assert "--json" in effective["check-dual-track-purity"], "生效命令没带 --json ⇒ 信号读不到"

    result = {
        "name": "check-dual-track-purity",
        "command": "bin/gac/check-dual-track-purity.py --json",
        "ok": not contaminated,
        "returncode": 1 if contaminated else 0,
        "skipped": False,
        "stdout": json.dumps(
            {
                "ok": not contaminated,
                "measured": True,
                "partial": True,
                "parts": {"brief": {"measured": False, "reason": "missing_input"}},
                "findings": [{"kind": "throughput_contamination"}] if contaminated else [],
            }
        ),
        "stderr": "",
        "duration_ms": 1,
    }
    # A detached root may lack ecos, but the tracked dual-track registry is root-local.
    monkeypatch.setattr(mod, "WORKSPACE", tmp_path)
    assert not (tmp_path / "projects" / "ecos" / "pyproject.toml").exists()
    entrypoint = tmp_path / "bin/gac/check-dual-track-purity.py"
    entrypoint.parent.mkdir(parents=True)
    entrypoint.write_bytes((ROOT / "bin/gac/check-dual-track-purity.py").read_bytes())
    monkeypatch.setattr(mod, "gate_checks", lambda *a, **k: (("check-dual-track-purity", result["command"].split()),))
    monkeypatch.setattr(mod, "run_checks", lambda checks: [result] if any(name == result["name"] for name, _ in checks) else [])
    monkeypatch.setattr(mod, "change_lane_files_for_scope", lambda *a, **k: [])
    monkeypatch.setattr(mod, "_read_state_fingerprint", lambda: {})
    monkeypatch.setattr(mod, "_check_drift", lambda snap: None)
    monkeypatch.setattr(mod, "_update_drift_topic", lambda report, drift: None)
    monkeypatch.setattr(mod, "extract_finding_topics", lambda results: [])
    monkeypatch.setattr(
        mod,
        "preflight_report",
        lambda: {"complete": True, "reasons": [], "uninitialized_submodules": []},
    )
    monkeypatch.setattr(mod, "projection_read", lambda *a, **k: (tmp_path / "m.jsonl",))

    report = mod.run_gate(scope="files", files=["README.md"], strict=True)
    assert report["partial_checks"] == [
        {
            "name": "check-dual-track-purity",
            "parts": {"brief": {"measured": False, "reason": "missing_input"}},
        }
    ]
    assert not any(row["name"] == "check-dual-track-purity" for row in report["not_measured"])
    assert report["executed_check_count"] == 1
    assert report["ok"] is (not contaminated)
    assert report["hard_fails"] == ([result] if contaminated else []), "partial 不得翻转阻断语义"
