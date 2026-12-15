#!/usr/bin/env python3
"""读 gitignore 面的检查器在输入缺席时必须自报 `measured: false`，不能报 PASS。

背景：`.omo/_delivery/**` 与 `.omo/state/**` 都是 gitignore 覆盖的（CI 干净检出
按构造缺席）。这三件的旧实现在缺席时打印「OK / PASS」——即 docs/pitfalls.md 点名的
「缺输入 ⇒ PASS 的空绿」，而且其中两件还是**阻断档门禁**（ci-surfaces `gate: true`）
⇒ 在 CI 里恒不失败 = 等于没有门禁。

契约：`--json` 输出 `measured` / `reason`，由 `gac-local-gate` 的
`_declared_not_measured` 归到 `not_measured`。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _load(rel: str, name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _silent_loss(tmp_path: Path, monkeypatch, runs: bool):
    mod = _load("bin/gac/check-silent-loss.py", "silent_loss_measured")
    monkeypatch.setattr(mod, "DUALTRACK_YAML", tmp_path / "collab-dualtrack.yaml")
    monkeypatch.setattr(mod, "RUNS_DIR", tmp_path / "runs")
    if runs:
        (tmp_path / "runs").mkdir()
    return mod


def test_silent_loss_absent_inputs_self_reports_not_measured(tmp_path, monkeypatch, capsys) -> None:
    mod = _silent_loss(tmp_path, monkeypatch, runs=False)
    assert mod.main(["--json"]) == 0  # 没测成不是发现 ⇒ 退出码 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["measured"] is False
    assert payload["reason"] == "missing_input"
    assert payload["findings"] == []


def test_silent_loss_human_output_says_not_measured(tmp_path, monkeypatch, capsys) -> None:
    """只改 --json 不够 —— 人读输出也不得把「没测成」印成 PASS。"""
    mod = _silent_loss(tmp_path, monkeypatch, runs=False)
    mod.main([])
    out = capsys.readouterr().out
    assert "未测成" in out
    assert "PASS" not in out


def test_silent_loss_with_input_is_measured(tmp_path, monkeypatch, capsys) -> None:
    """反证：只要有一个输入面在位就照测，不得连带降级。"""
    mod = _silent_loss(tmp_path, monkeypatch, runs=True)
    mod.main(["--json"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["measured"] is True
    assert payload["reason"] is None


def _adversarial(tmp_path: Path, monkeypatch, scenarios: bool):
    mod = _load("bin/gac/check-adversarial-effectiveness.py", "adversarial_measured")
    monkeypatch.setattr(mod, "DUALTRACK_YAML", tmp_path / "collab-dualtrack.yaml")
    monkeypatch.setattr(mod, "SCENARIOS_DIR", tmp_path / "scenarios")
    if scenarios:
        (tmp_path / "scenarios").mkdir()
    return mod


def test_adversarial_absent_inputs_self_reports_not_measured(tmp_path, monkeypatch, capsys) -> None:
    mod = _adversarial(tmp_path, monkeypatch, scenarios=False)
    mod.main(["--json"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["measured"] is False
    assert payload["reason"] == "missing_input"


def test_adversarial_with_input_is_measured(tmp_path, monkeypatch, capsys) -> None:
    mod = _adversarial(tmp_path, monkeypatch, scenarios=True)
    mod.main(["--json"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["measured"] is True


def test_delivery_value_gate_absent_plane_self_reports_not_measured(tmp_path, monkeypatch, capsys) -> None:
    mod = _load("bin/gac/check-delivery-value-gate.py", "delivery_value_measured")
    monkeypatch.setattr(mod, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(mod, "DELIVERY_DIR", tmp_path / ".omo" / "_delivery")
    mod.main(["--json"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["measured"] is False
    assert payload["reason"] == "missing_input"
    assert payload["violations"] == []


def test_delivery_value_gate_present_plane_is_measured(tmp_path, monkeypatch, capsys) -> None:
    """反证：面在位就要真扫 —— 缺 x3 的交付文件必须被点名。"""
    mod = _load("bin/gac/check-delivery-value-gate.py", "delivery_value_measured2")
    delivery = tmp_path / ".omo" / "_delivery"
    delivery.mkdir(parents=True)
    (delivery / "d.yaml").write_text("title: plain delivery\n", encoding="utf-8")
    monkeypatch.setattr(mod, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(mod, "DELIVERY_DIR", delivery)
    mod.main(["--json"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["measured"] is True
    assert payload["ok"] is False
    assert len(payload["violations"]) == 1


def test_gate_wiring_passes_json_to_the_two_blocking_checks() -> None:
    """接线 pin：两件都是 `gate: true` 的阻断档 —— 不带 `--json` 门禁读不到 measured。

    接在 `REQUIRED_COMMAND_FLAGS`（唯一消费点，submodule 策略 / DEFAULT_POLICY 都生效），
    而不是 DEFAULT_POLICY —— 后者在 sfg-policy 加载时整体被绕过。
    """
    spec = importlib.util.spec_from_file_location("gate_wiring_measured", ROOT / "bin" / "gac" / "gac-local-gate.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    flags = mod.REQUIRED_COMMAND_FLAGS
    effective = {g["id"]: g["command"] for g in mod.GATES_LIST}
    for gate_id in ("check-silent-loss", "check-adversarial-effectiveness"):
        assert "--json" in flags.get(gate_id, ()), f"{gate_id} 未声明归一化旗标"
        assert "--json" in effective[gate_id], f"{gate_id} 生效命令里没有 --json ⇒ 自报读不到"


def test_every_gate_that_emits_measured_gets_the_json_flag() -> None:
    """接线不变量：**任何**会吐 `measured` 的生效门禁，其生效命令必须带 `--json`。

    为什么要有这条：`REQUIRED_COMMAND_FLAGS` 少一条不会有任何反应 —— 2026-12-15
    的 `doc-link-check` 就是这么漏的（DEFAULT_POLICY 写了 `--json`，但 sgf-policy
    优先且没写，生效命令把自报洗成普通 PASS）。逐条点名挡不住新增, 所以按不变量扫。
    """
    spec = importlib.util.spec_from_file_location(
        "gate_wiring_all", ROOT / "bin" / "gac" / "gac-local-gate.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    missing = []
    for gate in mod.GATES_LIST:
        cmd = gate.get("command") or []
        if not cmd:
            continue
        tool = ROOT / cmd[0]
        if not tool.is_file():
            continue
        if '"measured"' not in tool.read_text(encoding="utf-8", errors="replace"):
            continue
        if "--json" not in cmd:
            missing.append((gate["id"], cmd))
    assert missing == [], f"这些门禁会吐 measured 但生效命令没有 --json: {missing}"
