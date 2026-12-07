"""采集器 ↔ 面板消费端的 facet 契约必须对齐，漂移必须有债条背书。

背景（2026-11-29，BET-Y2Q4-T10-369）：
`projects/cockpit` 的 `panorama_adapter.py` 按 facet 名把紧凑观测投影成面板数据。
投影函数对**形态不符**的 facet 一律返回 None（静默丢弃），面板上表现为「该板块
永远没有数据」—— 不报错、不告警。

已知的一例：`launchd_health`
  生产端 `bin/panorama/panorama-collect.py::collect_launchd_health` 产出
  `schema: launchd-health-projection/v1`，
  消费端 `_project_launchd_health` 只接受 `launchd-health-observation/v1`
  ⇒ 整块读数到不了面板。已登记为债条
  `PANORAMA-LAUNCHD-FACET-SCHEMA-MISMATCH`（裁决属 principal）。

本用例把这条「漂移必须有账」立成常驻判据：
  ① 消费端要的 facet，生产端必须真的产出（否则是永远空的板块）；
  ② 消费端声明了 schema 的 facet，生产端 schema 必须一致；
  ③ 不一致时，必须有在册债条背书（漂移不许静默扩大）。

两侧读数都取**源码**（AST 静态解析），不执行采集器、不导入消费端模块：
  - 静态读数不依赖机器态（launchd / registry / 文档树），CI 与本机同口径；
  - 不需要消费端的第三方依赖（httpx 等），干净检出里可直接跑。

判据自证：抽取器必须真的抽出 facet 映射与 schema 期望 ——
否则「没有漂移」可能只是「什么都没读到」（AGENTS §7「按构造就绿」）。
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

def _repo_root() -> Path:
    """向上找仓根：同时含 `bin/` 与 `.omo/` 的那一层。

    不写死 parents 深度 —— 用例在 tests/unit/gac/ 与临时目录下深度不同,
    写死深度会在换目录时静默读到错误的根（判据空转的经典形态）。
    """
    for candidate in Path(__file__).resolve().parents:
        if (candidate / "bin").is_dir() and (candidate / ".omo").is_dir():
            return candidate
    raise AssertionError("找不到仓根（缺 bin/ 或 .omo/）")


ROOT = _repo_root()
CONSUMER_ADAPTER = ROOT / "projects/cockpit/src/cockpit/dashboard/panorama_adapter.py"
PRODUCER_COLLECTOR = ROOT / "bin/panorama/panorama-collect.py"
PRODUCER_OBSERVATION = ROOT / "bin/panorama/compact-observation.py"
DEBT_REGISTRY = ROOT / ".omo/_truth/registry/debt.yaml"

# 契约判据的输入是**消费端源码**。`projects/cockpit` 未 init (干净检出) 时该文件
# 缺席, 断言只能读到空集 —— 那是检出形态, 不是回归, 故跳过并指名备齐命令。
# 同族纪律见 TESTS-UNIT-CLEAN-CHECKOUT-RED (#5382/#5383): 本文件 2026-11-29 新增时
# 漏了这道守卫, 在缺子模块的检出上红 3 条。
_requires_consumer = pytest.mark.skipif(
    not CONSUMER_ADAPTER.is_file(),
    reason=(
        f"消费端适配器缺席: {CONSUMER_ADAPTER.relative_to(ROOT)} —— "
        "先 `git submodule update --init projects/cockpit` (缺席属检出形态, 不是回归)"
    ),
)

# 已知漂移：facet → 背书它的债条 id。债条消失或注销后本用例转红。
KNOWN_DRIFT = {
    "launchd_health": "PANORAMA-LAUNCHD-FACET-SCHEMA-MISMATCH",
}


def _parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _dict_literal(node: ast.AST) -> dict[str, ast.expr] | None:
    if not isinstance(node, ast.Dict):
        return None
    entries: dict[str, ast.expr] = {}
    for key, value in zip(node.keys, node.values):
        if isinstance(key, ast.Constant) and isinstance(key.value, str):
            entries[key.value] = value
    return entries or None


def _consumer_facet_map(tree: ast.Module) -> dict[str, str]:
    """从消费端抽出 `facet 名 → 投影函数名` 的映射。

    映射写在 `_apply_compact_observation` 的 `projectors = {...}` 字面量里 ——
    只认这一个赋值点（文件里还有别的 dict 字面量，全收会把无关键当 facet）。
    """
    for function in ast.walk(tree):
        if not isinstance(function, ast.FunctionDef) or function.name != "_apply_compact_observation":
            continue
        for node in ast.walk(function):
            if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Dict):
                continue
            targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
            if "projectors" not in targets:
                continue
            entries = _dict_literal(node.value) or {}
            return {
                facet: value.id
                for facet, value in entries.items()
                if isinstance(value, ast.Name)
            }
    return {}


def _consumer_expected_schema(tree: ast.Module, function_name: str) -> str | None:
    """抽出投影函数硬编码期望的 schema 字面量（`value.get("schema") != "…"`）。"""
    functions = {
        node.name: node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
    }
    function = functions.get(function_name)
    if function is None:
        return None
    for node in ast.walk(function):
        if (
            isinstance(node, ast.Compare)
            and isinstance(node.left, ast.Call)
            and isinstance(node.left.func, ast.Attribute)
            and node.left.func.attr == "get"
            and node.left.args
            and isinstance(node.left.args[0], ast.Constant)
            and node.left.args[0].value == "schema"
        ):
            for operator, comparator in zip(node.ops, node.comparators):
                if isinstance(operator, ast.NotEq) and isinstance(comparator, ast.Constant):
                    if isinstance(comparator.value, str):
                        return comparator.value
    return None


def _producer_schemas(tree: ast.Module, function_names: dict[str, str]) -> dict[str, str | None]:
    """抽出生产端各 facet 采集函数返回的 schema 字面量。

    同一函数返回多条路径时，若字面量不一致则记为 None（读数不可判定）。
    """
    functions = {
        node.name: node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
    }
    schemas: dict[str, str | None] = {}
    for facet, function_name in function_names.items():
        function = functions.get(function_name)
        if function is None:
            schemas[facet] = None
            continue
        literals: set[str] = set()
        for node in ast.walk(function):
            if not isinstance(node, ast.Dict):
                continue
            for key, value in zip(node.keys, node.values):
                if (
                    isinstance(key, ast.Constant)
                    and key.value == "schema"
                    and isinstance(value, ast.Constant)
                    and isinstance(value.value, str)
                ):
                    literals.add(value.value)
        schemas[facet] = literals.pop() if len(literals) == 1 else None
    return schemas


def _producer_facet_functions(tree: ast.Module) -> dict[str, str]:
    """从 compact-observation 的模块级 `FACET_COLLECTORS` 抽出 facet → 采集函数名。"""
    for node in tree.body:
        if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Dict):
            continue
        targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
        if "FACET_COLLECTORS" not in targets:
            continue
        entries = _dict_literal(node.value) or {}
        return {
            facet: value.value
            for facet, value in entries.items()
            if isinstance(value, ast.Constant) and isinstance(value.value, str)
        }
    return {}


def _debt_item(debt_id: str) -> dict | None:
    path = ROOT / ".omo/debt/items" / f"{debt_id}.yaml"
    if not path.is_file():
        return None
    try:
        import yaml
    except ImportError:  # pragma: no cover - CI 装了 pyyaml
        return None
    try:
        value = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None
    return value if isinstance(value, dict) else None


@_requires_consumer
def test_extractor_reads_both_sides() -> None:
    """抽取器自证：两侧都读到了东西，否则下面的断言全是空转。"""
    consumer_tree = _parse(CONSUMER_ADAPTER)
    producer_tree = _parse(PRODUCER_COLLECTOR)
    observation_tree = _parse(PRODUCER_OBSERVATION)

    facet_map = _consumer_facet_map(consumer_tree)
    assert facet_map, "消费端 facet 映射抽取为空 —— 判据会退化成空绿"
    assert "launchd_health" in facet_map, (
        f"消费端映射里没有 launchd_health，抽取器口径变了: {sorted(facet_map)}"
    )

    constrained = {
        facet: schema
        for facet, function in facet_map.items()
        if (schema := _consumer_expected_schema(consumer_tree, function))
    }
    assert constrained, (
        "消费端没有任何 facet 声明 schema 期望 —— 契约判据会空转 "
        f"(facets={sorted(facet_map)})"
    )

    producer_functions = _producer_facet_functions(observation_tree)
    assert producer_functions, "生产端 FACET_COLLECTORS 抽取为空"
    assert set(facet_map) <= set(producer_functions), (
        "消费端要的 facet 生产端没有对应采集函数: "
        f"{sorted(set(facet_map) - set(producer_functions))}"
    )

    producer_schemas = _producer_schemas(producer_tree, producer_functions)
    assert producer_schemas["launchd_health"], (
        "生产端 launchd_health 采集函数的 schema 字面量没抽到 —— 抽取器口径变了"
    )


@_requires_consumer
def test_no_undocumented_facet_contract_drift() -> None:
    """schema 不一致必须落在已登记的债条里；新漂移一律转红。"""
    consumer_tree = _parse(CONSUMER_ADAPTER)
    producer_tree = _parse(PRODUCER_COLLECTOR)
    observation_tree = _parse(PRODUCER_OBSERVATION)

    facet_map = _consumer_facet_map(consumer_tree)
    producer_functions = _producer_facet_functions(observation_tree)
    producer_schemas = _producer_schemas(producer_tree, producer_functions)

    drift: dict[str, tuple[str, str]] = {}
    for facet, function in facet_map.items():
        expected = _consumer_expected_schema(consumer_tree, function)
        if not expected:
            continue
        actual = producer_schemas.get(facet)
        # 生产端没产出 schema 同样是漂移：消费端按 schema 硬判不等 ⇒ 整块读数被丢弃。
        if actual != expected:
            drift[facet] = (expected, actual or "<生产端未产出 schema>")

    undocumented = {
        facet: pair for facet, pair in drift.items() if facet not in KNOWN_DRIFT
    }
    assert not undocumented, (
        "facet 契约漂移没有债条背书（面板上该板块会被静默丢弃）: "
        f"{undocumented}"
    )


def test_known_drift_is_still_registered() -> None:
    """已知漂移必须仍在册：债条被删/被注销后本用例转红，避免背书消失。"""
    registry_text = DEBT_REGISTRY.read_text(encoding="utf-8")
    for facet, debt_id in KNOWN_DRIFT.items():
        item = _debt_item(debt_id)
        assert item is not None, f"背书债条不在册: {debt_id}（facet={facet}）"
        assert debt_id in registry_text, f"债条未登记进 debt.yaml: {debt_id}"


@_requires_consumer
def test_known_drift_debt_matches_actual_state() -> None:
    """背书必须对得上事实：契约若已被修好，债条就不能还挂在 `identified`。"""
    consumer_tree = _parse(CONSUMER_ADAPTER)
    producer_tree = _parse(PRODUCER_COLLECTOR)
    observation_tree = _parse(PRODUCER_OBSERVATION)

    facet_map = _consumer_facet_map(consumer_tree)
    producer_functions = _producer_facet_functions(observation_tree)
    producer_schemas = _producer_schemas(producer_tree, producer_functions)

    for facet, debt_id in KNOWN_DRIFT.items():
        function = facet_map.get(facet)
        expected = _consumer_expected_schema(consumer_tree, function) if function else None
        actual = producer_schemas.get(facet)
        still_drifted = bool(expected) and actual != expected
        if still_drifted:
            continue
        item = _debt_item(debt_id) or {}
        assert str(item.get("lifecycle_state")) != "identified", (
            f"{facet} 的契约漂移已消失（消费端 {expected} / 生产端 {actual}），"
            f"但债条 {debt_id} 仍挂在 identified —— 请在同一改动里收口债条"
        )
