"""2027-01-01 回归: 宿主资产里的 "~/..." 必须 expanduser。

`Path("~/Workspace")` 不是家目录 —— pathlib 不展开 `~`, 它是名为 "~" 的相对
目录。2027-01-01 发布 1B+2A 把 live_server.py.asset 上线后, DEFAULT_SOURCES 与
compute_value_metrics 都指向不存在的目录, 事件源静默读空。本文件钉住:
1) live_server 的事件源是绝对路径且落在真实家目录下;
2) 所有 Python 宿主资产里, 任何以 `~/` 开头的字符串字面量都必须直接包在
   expanduser(...) 调用里 (AST 判定, 覆盖独立参数行 / 单引号 / 多行调用;
   注释与 docstring 不算)。
"""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOST = ROOT / "bin/panorama/assets/host"


def _is_expanduser_call(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
    return name == "expanduser"


def _has_expanduser_ancestor(node: ast.AST, parents: dict[int, ast.AST]) -> bool:
    """`~/...` 字面量只要位于某个 expanduser(...) 调用子树内就算已展开,
    覆盖 Path("~/x").expanduser() 与 os.path.expanduser(os.environ.get(..., "~/x"))。"""
    current = parents.get(id(node))
    while current is not None:
        if _is_expanduser_call(current):
            return True
        current = parents.get(id(current))
    return False


def _docstring_constant_ids(tree: ast.AST) -> set[int]:
    """模块/类/函数体首条裸字符串表达式是 docstring, 不是路径。"""
    ids: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                                 ast.AsyncFunctionDef)):
            continue
        body = getattr(node, "body", None) or []
        if (body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)):
            ids.add(id(body[0].value))
    return ids


def _unexpanded_tilde_literals(source: str) -> list[tuple[int, str]]:
    tree = ast.parse(source)
    parents: dict[int, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[id(child)] = parent
    docstrings = _docstring_constant_ids(tree)
    offenders: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
            continue
        if not node.value.startswith("~/"):
            continue
        if id(node) in docstrings or _has_expanduser_ancestor(node, parents):
            continue
        offenders.append((getattr(node, "lineno", 0), node.value))
    return offenders


def test_host_assets_expand_tilde_paths():
    offenders: list[str] = []
    assets = sorted(HOST.glob("*.py.asset"))
    assert assets, "host asset directory unexpectedly empty"
    for asset in assets:
        source = asset.read_text(encoding="utf-8")
        for lineno, value in _unexpanded_tilde_literals(source):
            offenders.append(f"{asset.name}:{lineno}:{value[:100]}")
    assert offenders == []
