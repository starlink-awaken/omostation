from __future__ import annotations

import importlib.util
import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "bin" / "gac" / "gac-local-gate.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("gac_local_gate_purity", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("scope", "files", "run_id", "strict", "ci"),
    [
        ("staged", None, "", False, False),
        ("files", ["bin/gac/gac-local-gate.py"], "", False, False),
        ("run", None, "missing-run", False, False),
        ("staged", None, "", True, False),
        ("staged", None, "", True, True),
    ],
)
def test_automatic_gate_never_selects_explicit_ops(
    monkeypatch: pytest.MonkeyPatch,
    scope: str,
    files: list[str] | None,
    run_id: str,
    strict: bool,
    ci: bool,
) -> None:
    module = _load_module()
    monkeypatch.setattr(module, "staged_files_git", lambda: [])
    monkeypatch.setattr(module, "_is_ci_env", lambda: ci)

    assert "install-watch-agent" in module.OPS_ONLY_CHECKS
    selected = module.gate_checks(scope, files, run_id, strict)

    assert "install-watch-agent" not in {name for name, _command in selected}


def test_human_output_emits_events_only_when_explicitly_requested(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()
    emitted: list[tuple[bool, object, object]] = []
    monkeypatch.setattr(
        module,
        "_emit_gate_events",
        lambda ok, hard, soft: emitted.append((ok, hard, soft)),
    )
    report = {
        "ok": True,
        "scope": "files",
        "change_lane_files": [],
        "checks": [],
        "hard_fails": [],
        "soft_warns": [],
        "finding_topics": [],
    }

    module.print_human(report)
    assert emitted == []

    module.print_human(report, emit_events=True)
    assert emitted == [(True, [], [])]

    failed_report = {
        **report,
        "ok": False,
        "checks": [
            {
                "name": "example-check",
                "ok": False,
                "command": ["example-check"],
                "stdout": "",
                "stderr": "failed",
            }
        ],
        "hard_fails": [{"name": "example-check"}],
    }
    module.print_human(failed_report, verbose=True)
    assert emitted == [(True, [], [])]

    module.print_human(failed_report, verbose=True, emit_events=True)
    assert emitted[-1] == (False, [{"name": "example-check"}], [])


@pytest.mark.parametrize("json_mode", [False, True])
@pytest.mark.parametrize("emit_events", [False, True])
def test_cli_event_flag_is_independent_of_output_format(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    json_mode: bool,
    emit_events: bool,
) -> None:
    module = _load_module()
    report = {
        "ok": True,
        "scope": "files",
        "change_lane_files": [],
        "checks": [],
        "hard_fails": [],
        "soft_warns": [],
        "finding_topics": [],
    }
    emitted: list[tuple[bool, object, object]] = []
    monkeypatch.setattr(module, "run_gate", lambda *args, **kwargs: report)
    monkeypatch.setattr(
        module,
        "_emit_gate_events",
        lambda ok, hard, soft: emitted.append((ok, hard, soft)),
    )
    argv = [str(SCRIPT)]
    if json_mode:
        argv.append("--json")
    if emit_events:
        argv.append("--emit-events")
    monkeypatch.setattr(sys, "argv", argv)

    assert module.main() == 0
    output = capsys.readouterr().out
    if json_mode:
        assert json.loads(output)["ok"] is True
    expected = [(True, [], [])] if emit_events else []
    assert emitted == expected


def test_make_target_expands_to_read_only_gate_command() -> None:
    result = subprocess.run(
        ["make", "-n", "gac-local-gate"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    commands = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    assert len(commands) == 1
    tokens = shlex.split(commands[0])
    assert tokens[-1] == "bin/gac/gac-local-gate.py"
    assert "git" not in tokens
    assert all("submodule" not in token for token in tokens)


def test_conflict_marker_gate_scans_all_tracked_files() -> None:
    module = _load_module()
    commands = {gate["id"]: gate["command"] for gate in module.GATES_LIST}

    assert commands["check-conflict-markers"] == [
        "bin/gac/check-conflict-markers.py",
        "--all",
    ]


def test_mof_schema_validate_has_explicit_ci_safe_timeout() -> None:
    module = _load_module()

    assert module._CHECK_TIMEOUTS["mof-schema-validate"] == 45


def test_runtime_final_tree_gate_is_root_owned_and_blocking() -> None:
    module = _load_module()
    runtime_gates = [gate for gate in module.GATES_LIST if gate["id"] == "omo-runtime-final-tree"]
    assert len(runtime_gates) == 1
    assert runtime_gates[0]["command"] == [
        "bin/gac/omo-runtime-stamp-policy.py",
        "--treeish",
        "HEAD",
        "--json",
    ]
    assert "omo-runtime-final-tree" not in module.SOFT_CHECKS
    assert "omo-runtime-final-tree" not in module.CI_ONLY_CHECKS
    assert "omo-runtime-final-tree" not in module.OPS_ONLY_CHECKS


# 门禁的「生效组合」= (CI, strict)。一条**只在单一组合下跑**的门禁, 通常是 flag
# 互相抵消 —— 最典型的形状是同条目里 `ci_only: true` 与 `ci_skip: true` 并存:
# 两者在 `gate_checks()` 里**顺序相反**, 于是「CI 跳过」把「只在 CI 跑」抵消掉,
# 生效组合只剩 `非CI + strict` ⇒ **CI 实际路径（CI+strict）下反而被跳过**。
#
# 2026-12-08 全量 100 条里曾有 4 条命中: 3 条是该形状 ——
# `gac-consensus-inject-check` / `zones-check` / `state-freshness-check`,
# 三条的注释都写着「CI strict 跑」, 与各自实际行为**正好相反**
# （债: GATE-CI-ONLY-PLUS-CI-SKIP-NEVER-RUNS）。已修在子仓 sgf-policy.yaml
# （摘 `ci_skip`、保留 `ci_only`）, 三条现均为 {(CI,strict),(非CI,strict)};
# 回潮由 `test_formerly_cancelled_gates_now_run_in_ci_strict` 拦。第 4 条是**故意**的。
#
# 本清单被测试钉住: 新增任何「只在单一组合下跑」的门禁 ⇒ 当场红, 必须先补理由。
SINGLE_COMBO_GATES = {
    # 故意: 只有 ci_skip + agent_workflow_only, 无 ci_only、无注释矛盾 (运维诊断)
    "agent-workflow-doctor",
}


def _effective_combos(module, monkeypatch: pytest.MonkeyPatch) -> dict[str, set[tuple[bool, bool]]]:
    """每条门禁在 {CI,非CI} × {strict,非strict} 四组合里各出现在哪些。"""
    combos: dict[str, set[tuple[bool, bool]]] = {}
    for ci in (False, True):
        for strict in (False, True):
            monkeypatch.setattr(module, "staged_files_git", lambda: [])
            monkeypatch.setattr(module, "_is_ci_env", lambda ci=ci: ci)
            selected = module.gate_checks("staged", None, "", strict)
            for name, _command in selected:
                combos.setdefault(name, set()).add((ci, strict))
    return combos


def _skip_if_policy_fallback(module) -> None:
    """sgf-policy 缺席 ⇒ 活跃门禁面是 `DEFAULT_POLICY` 兜底, 与 CI 面不是同一套。

    本文件下面两条断言（single-combo 清单、三条门禁在 CI strict 生效）都是**对 CI 面**
    成立的：兜底面的 gate 集合本就不同（2026-12-14 干净检出实测：`mof-schema-validate`
    只在兜底面是单组合、`zones-check` 在兜底面根本不存在）。判据不能靠「碰巧子模块在位」
    才成立 —— 那正是债 TESTS-UNIT-CLEAN-CHECKOUT-RED 的形状。
    """
    if not module.SGF_POLICY_YAML.is_file():
        pytest.skip(
            "sgf-policy.yaml 缺席 (projects/ecos 未检出) —— 活跃面是 DEFAULT_POLICY 兜底, "
            "不是 CI 门禁面; 本断言只对 CI 面成立"
        )


def test_single_combo_gates_are_explicitly_allowlisted(monkeypatch) -> None:
    """只在单一 (CI, strict) 组合下跑的门禁必须显式登记并写明理由。

    判据本体: 把四组合各跑一遍统计可执行组合数 —— 比「看当前跑没跑」可靠,
    因为 `ci_only` / `ci_skip` / `agent_workflow_only` / `ops_only` 六个维度
    共同决定生效面, 任何单份文件都看不全。
    """
    module = _load_module()
    _skip_if_policy_fallback(module)
    combos = _effective_combos(module, monkeypatch)
    assert combos, "未解析到任何生效门禁"
    single = {gid for gid, c in combos.items() if len(c) == 1}
    assert single == SINGLE_COMBO_GATES, (
        "「只在单一组合下跑」的门禁集合变了 —— 新增项必须先在 SINGLE_COMBO_GATES "
        "里补理由（是故意？还是 flag 互相抵消？后者是缺陷）"
    )


def test_formerly_cancelled_gates_now_run_in_ci_strict(monkeypatch) -> None:
    """曾互相抵消的三条门禁必须真的在 CI strict 生效 —— 防 `ci_skip` 回潮。

    2026-12-08 修: 子仓 sgf-policy.yaml 摘掉三条的 `ci_skip`（保留 `ci_only`）。
    修前生效组合是 {(非CI, strict)} —— CI 实际路径下全被跳过, 与各自注释
    「CI strict 跑」正好相反（债 GATE-CI-ONLY-PLUS-CI-SKIP-NEVER-RUNS）。
    本条把「修好后的形状」写死: 谁再把 `ci_skip` 加回去, 这里当场红。
    """
    module = _load_module()
    _skip_if_policy_fallback(module)
    combos = _effective_combos(module, monkeypatch)
    for gid in ("gac-consensus-inject-check", "zones-check", "state-freshness-check"):
        assert (True, True) in combos.get(gid, set()), (
            f"{gid} 在 CI strict 下未生效 —— `ci_skip` 回潮? 请核子仓 sgf-policy.yaml"
        )
