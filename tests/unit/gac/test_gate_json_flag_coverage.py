#!/usr/bin/env python3
"""gac-local-gate 的 `--json` 旗标覆盖判据 (hermetic)。

契约: 一个 check 若会吐 `measured`(供 `_declared_not_measured` 归类 not_measured),
门禁就必须以 `--json` 跑它, 否则自报被读丢 —— 门禁把 `measured:false` 当成通过,
「这棵树没测成」这个信息就消失了。

背景 (2026-12-10 实测): `current-state-coherence` 在 DEFAULT_POLICY 里带 `--json`,
但 sgf-policy.yaml 不带, 而它又不在 `REQUIRED_COMMAND_FLAGS` 里 ⇒ sgf 加载时
(CI 与任何含 projects/ecos 的检出) 它的自报被读丢; partial 检出反而正常。
同批发现另外 6 条同样缺旗标。根因是 `normalize_gate_commands` 只作用于
`POLICY["gates"]`, 覆盖不到 root-owned append 与 backfill (实证 `debt-staleness`)。
"""

from __future__ import annotations

import importlib.util
import pathlib

MOD_PATH = pathlib.Path(__file__).resolve().parents[3] / "bin" / "gac" / "gac-local-gate.py"

# 这两条不带 `--json` 也能覆盖: doc-link-check 由 `scoped_doc_link_command` 按模式
# 动态补 (strict 与非 strict 都补)。名单是显式的, 加例外要写理由。
DYNAMIC_FLAG_HANDLERS = frozenset({"doc-link-check"})


def _mod():
    spec = importlib.util.spec_from_file_location("gac_local_gate", MOD_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def self_declaring_gates(gates: list[dict], workspace: pathlib.Path) -> set[str]:
    """gate 的入口脚本里出现 `measured` 字面量 ⇒ 该 gate 会自报 measured。"""
    out: set[str] = set()
    for g in gates:
        cmd = g.get("command") or []
        if not cmd:
            continue
        p = workspace / cmd[0]
        if not (p.is_file() and p.suffix == ".py"):
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        if '"measured"' in text or "'measured'" in text:
            out.add(g["id"])
    return out


def missing_json_flags(gates: list[dict], workspace: pathlib.Path) -> list[str]:
    """会自报 measured 却没带 `--json` 的 gate id (动态补的例外不计)。"""
    emitters = self_declaring_gates(gates, workspace)
    return sorted(
        g["id"]
        for g in gates
        if g["id"] in emitters
        and "--json" not in (g.get("command") or [])
        and g["id"] not in DYNAMIC_FLAG_HANDLERS
    )


def test_real_gate_list_has_full_json_coverage() -> None:
    m = _mod()
    ws = MOD_PATH.parents[3]
    assert missing_json_flags(m.GATES_LIST, ws) == []


def test_detector_is_not_a_no_op(tmp_path: pathlib.Path) -> None:
    """合成违规自证: 造一个会自报 measured 的脚本 + 不带 --json 的 gate ⇒ 必须点名。

    没有这一对正反面, 「覆盖完整」可能只是检测器没命中。
    """
    script = tmp_path / "fake-check.py"
    script.write_text('print({"measured": False, "reason": "x"})\n', encoding="utf-8")
    gates = [
        {"id": "fake-unguarded", "command": ["fake-check.py"]},
        {"id": "fake-guarded", "command": ["fake-check.py", "--json"]},
        {"id": "fake-dynamic", "command": ["fake-check.py"]},
    ]
    # 动态补的例外只对**登记过**的 id 生效 —— 未登记的 fake-dynamic 必须被点名
    assert missing_json_flags(gates, tmp_path) == ["fake-dynamic", "fake-unguarded"]


def test_dynamic_handler_exemption_is_explicit(tmp_path: pathlib.Path) -> None:
    """例外名单里的 id 不报 —— 但名单本身要显式存在, 不能是隐含的。"""
    script = tmp_path / "fake-check.py"
    script.write_text('print({"measured": False})\n', encoding="utf-8")
    gates = [{"id": "doc-link-check", "command": ["fake-check.py"]}]
    assert missing_json_flags(gates, tmp_path) == []
    assert "doc-link-check" in DYNAMIC_FLAG_HANDLERS
