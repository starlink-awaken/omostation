#!/usr/bin/env python3
"""gac-local-gate 的子模块依赖声明覆盖判据 (hermetic)。

契约: 一个 gate 的入口脚本若在**live 代码**里写出 `projects/<sub>` 路径, 该子模块
就是它的输入; 它必须出现在 `REQUIRED_SUBMODULES` 里, 否则 partial 检出下该 check
会静默降级 —— 实测 `check-sfop-slots` 在 nodes 目录缺席时只
`warnings.append("skip slot scan")` 就把主任务跳过了, 门禁照常绿。

判据口径 (避免假绿/假红):
  * 只认**非 docstring** 的字符串常量 —— docstring 里的路径是散文, 不是输入。
    用 AST 剔除各作用域首表达式常量, 比文本替换稳。
  * 只认入口在**仓内**的 gate; 入口本身就在 `projects/<sub>` 的由
    `_missing_entrypoint` 结构性兜, 不走这张表。

2026-12-10 由这条判据导出并补登 10 条 (auto-fix-loop / bet-retro-due-check /
check-governance-ratio / check-llm-gateway-only / check-toolbox-ssot /
derived-only-fast-track / gac-compute-onboard-check / m4-mcp-tool-integrity /
p74-silent-workflows / sfop-slots)。
"""

from __future__ import annotations

import ast
import importlib.util
import pathlib
import re

MOD_PATH = pathlib.Path(__file__).resolve().parents[3] / "bin" / "gac" / "gac-local-gate.py"
WORKSPACE = MOD_PATH.parents[2]

SUBMODULES = (
    "aetherforge", "agora", "bus-foundation", "cockpit", "cockpit-ui", "ecos",
    "family-hub", "knowledge/gbrain", "knowledge/kairon", "l4-kernel", "metaos",
    "model-driven", "observability", "omlxc", "omo", "runtime",
)
SUB_PATH_RE = re.compile(r"^projects/(" + "|".join(SUBMODULES) + r")\b")

# 显式豁免: 这些 gate 里的 `projects/<sub>` 是**分类表/展示用**, 不是输入 ——
# 缺席时判定仍然成立 (例: change-lane-check 用一组 cockpit 文件路径决定 lane,
# 少几个文件只是少几条归类, 不是「读不到输入」)。加豁免要写理由。
ALLOWED_UNDECLARED = frozenset({"change-lane-check"})


def _mod():
    spec = importlib.util.spec_from_file_location("gac_local_gate", MOD_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def live_submodule_refs(path: pathlib.Path) -> set[str]:
    """脚本 live 代码里出现的 `projects/<子模块>` 前缀 (剔除各作用域 docstring)。"""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, SyntaxError):
        return set()
    doc_ids: set[int] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
            and ast.get_docstring(node, clean=False) is not None
        ):
            doc_ids.add(id(node.body[0].value))
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in doc_ids:
            m = SUB_PATH_RE.match(node.value.strip())
            if m:
                out.add("projects/" + m.group(1))
    return out


def undeclared_submodule_consumers(
    gates: list[dict], workspace: pathlib.Path, declared: dict[str, tuple[str, ...]]
) -> list[tuple[str, list[str]]]:
    """入口在仓内、live 代码读 `projects/<sub>`、却**完全没有**声明的 gate。

    只看「有没有声明」, 不看「声明得全不全」—— 部分声明要判的是「那个 ref 是
    必需输入还是可选降级」, 静态判据分不出。实证: `agent-workflow-*` 对
    `projects/ecos` 走 `_optional_pkg_src` 可选降级(缺了照样工作), 把它声明成
    required 反而会在 partial 检出下误报 not_measured。
    """
    rows: list[tuple[str, list[str]]] = []
    for g in gates:
        cmd = g.get("command") or []
        if not cmd or cmd[0].startswith("projects/"):
            continue
        entry = workspace / cmd[0]
        if not (entry.is_file() and entry.suffix == ".py"):
            continue
        refs = live_submodule_refs(entry)
        if not refs:
            continue
        if g["id"] not in declared and g["id"] not in ALLOWED_UNDECLARED:
            rows.append((g["id"], sorted(refs)))
    return sorted(rows)


def test_real_gate_list_declares_all_submodule_consumers() -> None:
    m = _mod()
    assert undeclared_submodule_consumers(m.GATES_LIST, WORKSPACE, m.REQUIRED_SUBMODULES) == []


def test_detector_is_not_a_no_op(tmp_path: pathlib.Path) -> None:
    """合成违规自证: live 代码里写 `projects/omo` 却完全没声明 ⇒ 必须点名。"""
    script = tmp_path / "fake-check.py"
    script.write_text('P = "projects/omo/src/omo/x.py"\nprint(P)\n', encoding="utf-8")
    docstring_only = tmp_path / "doc-only.py"
    docstring_only.write_text(
        '"""读 projects/omo/src。"""\nprint("ok")\n', encoding="utf-8"
    )
    gates = [
        {"id": "fake-undeclared", "command": ["fake-check.py"]},
        {"id": "fake-docstring-only", "command": ["doc-only.py"]},
        {"id": "fake-declared", "command": ["fake-check.py"]},
    ]
    declared = {"fake-declared": ("projects/omo",)}
    assert undeclared_submodule_consumers(gates, tmp_path, declared) == [
        ("fake-undeclared", ["projects/omo"])
    ]


def test_allowance_is_explicit_and_narrow() -> None:
    """豁免只对登记过的 id 生效; 未登记的 id 即使同名模式也要被点名。"""
    assert "change-lane-check" in ALLOWED_UNDECLARED
    assert "fake-undeclared" not in ALLOWED_UNDECLARED


def test_empirically_found_consumers_are_declared() -> None:
    """AST 判据的盲区: 子模块路径只写在 docstring 的 gate 由**实证**补 (2026-12-10)。

    在只 init 了 `projects/ecos` 的 worktree 跑 `gac-local-gate --strict`, 这两个
    gate 真的 FAIL（`roles.py not found: <ws>/projects/omo/...`、`bos-services.yaml
    缺 8`）—— 而它们的 `projects/<sub>` 路径只在 docstring 里, 上面的 AST 判据
    （有意剔除 docstring）看不见。名单钉在这里, 删掉声明会红。
    """
    m = _mod()
    for gid in ("resident-mof-sync-check", "resident-bos-check"):
        assert gid in m.REQUIRED_SUBMODULES, gid


def test_dependencies_unchecked_semantics() -> None:
    """声明的依赖未检出 ⇒ 自报 dependencies_unchecked; 未声明 ⇒ 不拦。"""
    m = _mod()
    reason, detail = m._dependencies_unchecked("sfop-slots", {"projects/ecos"})
    assert reason == "dependencies_unchecked"
    assert detail["unchecked"] == ["projects/ecos"]
    # 已检出 ⇒ 不报
    assert m._dependencies_unchecked("sfop-slots", set()) == (None, {})
    # 未声明的 gate 不拦 —— 这正是本判据要防止的静默
    assert m._dependencies_unchecked("no-such-gate", {"projects/omo"}) == (None, {})
