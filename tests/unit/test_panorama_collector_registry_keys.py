"""collector 从 registry 取的顶层键, 必须真的存在于该 registry —— 双向相等。

缺陷形态 (2026-12-03): `collect_predictive()` 取 `metrics` / `horizons`, 而
`predictive-governance.yaml` 从来没有这两个键 (实际是 `features` /
`recommendations` / `simulation`)。它进大屏 payload ⇒ 那个面板的两个字段**恒空**。
已登记为债 PANORAMA-COLLECT-REGISTRY-KEY-MISMATCH。

这类「读者找错名字」删死字段是修不好的 —— 必须比对**读者取的键**与**registry
声明的键**。判据只做「读了但不存在的键」这一个方向: 反方向 (声明了没人读) 的集合
太大且大量是 frontmatter (owner/lifecycle/last-reviewed), 不适合当阻塞项。

检测器自身的两条口径, 都是被假阳性逼出来的 (AGENTS.md §7⑧「实测集合 ⊋ 允许清单时
先怀疑检测器」):
  * **只算顶层**: `.get(k)` 的接收者必须是从 `safe_load*` 拿到的文档变量 (或对其
    下标/迭代出的名字)。此前把 `soft_gate.get("enabled")` (嵌套) 与条目
    `i.get("status")` 也算进来, 4 个读数里 2 个是假阳性。
  * **剥壳**: `list(yaml.safe_load_all(...))` 外层的 `list(...)` 要剥掉, 否则
    comprehension 变量 `d` 认不出来, 真的那条也漏 (收窄到 0)。
"""

from __future__ import annotations

import ast
import importlib.util
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
COLLECTOR = ROOT / "bin" / "panorama" / "panorama-collect.py"
REGISTRY_DIR = ROOT / ".omo" / "_truth" / "registry"

# 看过眼的「读了但声明里没有」清单: (函数, registry 文件名) -> (键, 理由)。
# 新增一条必须写理由; 还掉一条就删掉那行 (shrink_only)。
REVIEWED_MISMATCH: dict[tuple[str, str], list[tuple[str, str]]] = {
    ("collect_doc_governance", "document-governance.yaml"): [
        ("id", "旧形态回退: registry 早年是逐 surface 的文档, 现已收成 surfaces 一段; 该分支不再触发"),
    ],
}


def _unwrap(node: ast.AST) -> ast.AST:
    while (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in ("list", "dict", "sorted", "set")
        and node.args
    ):
        node = node.args[0]
    return node


def _string_consts(node: ast.AST) -> list[str]:
    return [
        n.value
        for n in ast.walk(node)
        if isinstance(n, ast.Constant) and isinstance(n.value, str)
    ]


def _doc_names(fn: ast.FunctionDef) -> set[str]:
    """函数里「文档型」变量: 直接从 safe_load* 拿, 或对其下标/迭代而来。"""
    names: set[str] = set()
    changed = True
    while changed:
        changed = False
        for node in ast.walk(fn):
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                name, value = node.targets[0].id, _unwrap(node.value)
                if name in names:
                    continue
                if (
                    isinstance(value, ast.Call)
                    and isinstance(value.func, ast.Attribute)
                    and value.func.attr in ("safe_load", "safe_load_all")
                ):
                    names.add(name)
                    changed = True
                elif (
                    isinstance(value, ast.Subscript)
                    and isinstance(value.value, ast.Name)
                    and value.value.id in names
                ):
                    names.add(name)
                    changed = True
                elif isinstance(value, ast.Name) and value.id in names:
                    names.add(name)
                    changed = True
            elif isinstance(node, (ast.For, ast.comprehension)):
                target, iterable = node.target, getattr(node, "iter", None)
                if (
                    isinstance(target, ast.Name)
                    and isinstance(iterable, ast.Name)
                    and iterable.id in names
                    and target.id not in names
                ):
                    names.add(target.id)
                    changed = True
    return names


def _declared_keys() -> dict[str, set[str]]:
    declared: dict[str, set[str]] = {}
    for path in sorted(REGISTRY_DIR.glob("*.yaml")):
        try:
            docs = [
                d
                for d in yaml.safe_load_all(path.read_text(encoding="utf-8"))
                if isinstance(d, dict)
            ]
        except yaml.YAMLError:
            continue
        if docs:
            declared[path.name] = set().union(*[set(d) for d in docs])
    return declared


def measure() -> dict[tuple[str, str], list[str]]:
    """(函数, registry 名) -> 读了但该 registry 顶层没有的键 (排序)。"""
    tree = ast.parse(COLLECTOR.read_text(encoding="utf-8"))
    declared = _declared_keys()
    found: dict[tuple[str, str], list[str]] = {}
    for fn in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
        regs = {Path(s).name for s in _string_consts(fn) if "_truth/registry/" in s}
        if not regs:
            continue
        names = _doc_names(fn)
        keys: set[str] = set()
        for node in ast.walk(fn):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "get"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id in names
                and node.args
            ):
                arg = node.args[0]
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    keys.add(arg.value)
        for reg in sorted(regs):
            if reg in declared:
                missing = sorted(keys - declared[reg])
                if missing:
                    found[(fn.name, reg)] = missing
    return found


def _as_pairs(found: dict[tuple[str, str], list[str]]) -> set[tuple[str, str, str]]:
    return {(fn, reg, key) for (fn, reg), keys in found.items() for key in keys}


def _reviewed() -> set[tuple[str, str, str]]:
    return {
        (fn, reg, key)
        for (fn, reg), items in REVIEWED_MISMATCH.items()
        for key, _reason in items
    }


def test_collector_registry_key_mismatch_equals_reviewed_list():
    """双向相等: 新增错配即红; 还掉一条不删清单也红。"""
    assert _as_pairs(measure()) == _reviewed()


def test_detector_is_not_a_no_op(tmp_path):
    """自证: 合成一个「读了不存在的顶层键」的函数, 检测器必须点名它。

    直接拿源码里的真实函数改键名会动到被测文件; 这里用 tmp 检出一个最小复现,
    验的是检测器的匹配规则本身。
    """
    src = (
        "import yaml\n"
        "def collect_x():\n"
        "    docs = list(yaml.safe_load_all(open('.omo/_truth/registry/x.yaml')))\n"
        "    return [d.get('nope') for d in docs]\n"
    )
    fn = ast.parse(src).body[1]
    assert isinstance(fn, ast.FunctionDef)
    names = _doc_names(fn)
    assert names == {"docs", "d"}, names
    keys = {
        node.args[0].value
        for node in ast.walk(fn)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and node.func.attr == "get" and node.args
        and isinstance(node.args[0], ast.Constant)
    }
    assert keys == {"nope"}, keys


def test_detector_ignores_nested_get():
    """反证: 嵌套 dict 的 .get 不算顶层 (否则 soft_gate.get('enabled') 会假阳性)。"""
    source = (
        "import yaml\n"
        "def f():\n"
        "    docs = list(yaml.safe_load_all(open('.omo/_truth/registry/x.yaml')))\n"
        "    for d in docs:\n"
        "        soft = d.get('outer')\n"
        "        return soft.get('inner')\n"
    )
    fn = ast.parse(source).body[1]
    assert isinstance(fn, ast.FunctionDef)
    # docs (safe_load) 与 d (迭代 docs) 算文档型; soft 来自 d.get(...), 不算 ——
    # 这正是「嵌套 .get 不假阳性」的那一步。
    assert _doc_names(fn) == {"docs", "d"}
    assert "soft" not in _doc_names(fn)
