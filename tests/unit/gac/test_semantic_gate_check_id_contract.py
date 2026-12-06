"""`governance-semantic-gate` 子检查 id 与顶层门禁 id 的命名契约。

同一个 id 同时出现在 `gac-local-gate.GATES_LIST` 与
`governance-semantic-gate.check_definitions()` 时, 它必须指向**同一条命令**。
否则名字指错对象: CI 红时报告里的 id 会把人导去一个从不在 CI 跑的检查,
而真正阻断合并的那条检查反而没有名字对应。

实证 (2026-12-06): 子检查 `service-config-drift` 跑
`bin/mof/gen-service-configs.py --validate` (注册自洽, blocking=True), 而顶层
同名 id 跑 `--check` (本机 ~/Library/LaunchAgents plist 比对) 且标了 `ci_skip`
—— CI 阻断时报告指向一个 CI 从不执行的检查。同族历史事故(该同名子检查翻转
整个治理门禁)记在 `bin/mof/gen-service-configs.py` 的 `_which_stable` docstring。

判据自带正控制: `test_collision_detector_is_not_a_no_op` 用合成输入证明检测器
真的会红, 防「把定义表改空即绿」。
"""

from __future__ import annotations

import importlib.util
import shlex
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SEMANTIC = ROOT / "bin" / "gac" / "governance-semantic-gate.py"
LOCAL_GATE = ROOT / "bin" / "gac" / "gac-local-gate.py"


def _load(module_name: str, path: Path):
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


def _normalize(command: object) -> tuple[str, ...]:
    """把命令归一成可比较形式: 去掉解释器前缀与 `--json`。

    子检查表用 `_command()` 展开成 `[sys.executable, script, *args]`, 顶层表写
    `[script, *args]` —— 两者只差解释器, 语义是同一个命令。
    """
    if isinstance(command, str):
        parts = shlex.split(command)
    elif isinstance(command, (list, tuple)):
        parts = [str(x) for x in command]
    else:
        return ()
    if parts and Path(parts[0]).name.startswith("python"):
        parts = parts[1:]
    return tuple(p for p in parts if p != "--json")


def _collisions(sem_defs, top_gates) -> list[tuple[str, tuple[str, ...], tuple[str, ...]]]:
    """返回 (id, 子检查命令, 顶层命令) —— 同名但命令不同的对。"""
    top_by_id = {gate["id"]: gate for gate in top_gates}
    out: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = []
    for check_id, command, *_rest in sem_defs:
        top = top_by_id.get(check_id)
        if top is None:
            continue
        sem_cmd = _normalize(command)
        top_cmd = _normalize(top.get("command"))
        if sem_cmd != top_cmd:
            out.append((check_id, sem_cmd, top_cmd))
    return out


def _semantics():
    sem = _load("gsem_contract", SEMANTIC)
    glg = _load("glg_contract", LOCAL_GATE)
    return sem.check_definitions(release=False), glg.GATES_LIST


def test_real_definition_tables_are_not_empty() -> None:
    """正控制: 两个定义表都非空, 且确实存在同名对 (检测器有真实样本)。"""
    sem_defs, top_gates = _semantics()
    assert sem_defs, "子检查定义表为空 —— 检测器将无样本可测"
    assert top_gates, "顶层门禁表为空"
    same_id = {d[0] for d in sem_defs} & {g["id"] for g in top_gates}
    assert same_id, "两表无同名 id —— 本契约将退化为空转"


def test_colliding_ids_name_the_same_command() -> None:
    sem_defs, top_gates = _semantics()
    bad = _collisions(sem_defs, top_gates)
    assert bad == [], (
        "以下 id 在两个层面指向不同命令, 名字指错对象: "
        + "; ".join(f"{cid}: semantic={sem} vs top={top}" for cid, sem, top in bad)
    )


def test_service_config_ids_split_by_what_they_measure() -> None:
    """具体钉住本次修复的语义: drift 是本机 plist 比对(ci_skip), validate 是注册自洽(阻断)。"""
    sem_defs, top_gates = _semantics()
    sem_ids = {d[0] for d in sem_defs}
    top_by_id = {g["id"]: g for g in top_gates}

    assert "service-config-drift" in top_by_id
    assert _normalize(top_by_id["service-config-drift"]["command"]) == (
        "bin/mof/gen-service-configs.py",
        "--check",
    ), "service-config-drift 应始终是本机 plist 比对 (--check)"
    assert top_by_id["service-config-drift"].get("ci_skip") is True, (
        "本机 plist 比对在 CI 无宿主状态, 必须保持 ci_skip"
    )

    assert "service-config-validate" in sem_ids, (
        "CI 阻断的注册自洽检查必须叫 service-config-validate, 不得借用 drift 的名字"
    )
    assert "service-config-drift" not in sem_ids, (
        "子检查不得沿用一个 ci_skip 顶层检查的 id —— 那会让 CI 失败指向不执行的检查"
    )


def test_collision_detector_is_not_a_no_op() -> None:
    """合成输入自证: 同名不同命令必须被检测出, 同名同命令必须放行。"""
    top = [{"id": "x", "command": ["bin/x.py", "--check"]}]
    different = [("x", ["python3", "bin/x.py", "--validate", "--json"], None, "error", True)]
    same = [("x", ["python3", "bin/x.py", "--check", "--json"], None, "error", True)]

    assert _collisions(different, top) == [
        ("x", ("bin/x.py", "--validate"), ("bin/x.py", "--check"))
    ], "同名不同命令必须被检测出"
    assert _collisions(same, top) == [], "同名同命令不得误报"
