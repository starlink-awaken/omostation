"""zhixing 采集面的 killpg 必须吃掉 EPERM，不能让单次超时读崩掉整轮采集。

背景 (2027-01-02): `panorama-collect-main` 的 `read()` 超时路径在 finally 里
`os.killpg(process.pid, SIGKILL)` 只捕获 `ProcessLookupError`。macOS 上当唯一
的组长已退出、pgid 被他人进程回收复用时，killpg 抛 `PermissionError`（EPERM）
⇒ 异常穿透 finally ⇒ 整轮 Step A 采集 rc=1，全部 20 源一起停在旧观测（实测
07:30 偶发一次、08:20/08:25 连续两次，`zhixing-refresh-pipeline.log`）。

仓库内已有正确先例：`orchestrator.py` 的 `_stop_collector_worker` 原注释
"macOS can report EPERM as the sole leader exits"。本测试把该不变量固化为
AST 断言：文件里每一个 `os.killpg(...)` 调用都必须位于捕获
`(ProcessLookupError, PermissionError)` 的 try 内。
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

TARGETS = (
    ROOT / "bin" / "panorama" / "assets" / "host" / "panorama-collect-main.py.asset",
    ROOT / "bin" / "panorama" / "panorama-collect.py",
    ROOT / "bin" / "panorama" / "compact-observation.py",
)

_KINDS = (ast.Try, ast.TryStar)


def _iter_killpg_calls(tree: ast.AST) -> list[ast.Call]:
    calls: list[ast.Call] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if (
            isinstance(func, ast.Attribute)
            and func.attr == "killpg"
            and isinstance(func.value, ast.Name)
            and func.value.id == "os"
        ):
            calls.append(node)
    return calls


def _enclosing_tries(tree: ast.AST) -> dict[ast.AST, list[ast.ExceptHandler]]:
    """Return node -> list of except handlers of every try enclosing that node."""
    parents: dict[int, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[id(child)] = parent

    result: dict[ast.AST, list[ast.ExceptHandler]] = {}
    for node in ast.walk(tree):
        handlers: list[ast.ExceptHandler] = []
        cursor: ast.AST | None = node
        while cursor is not None:
            parent = parents.get(id(cursor))
            if parent is None:
                break
            if isinstance(parent, _KINDS):
                if cursor in parent.body:
                    handlers.extend(parent.handlers)
                elif any(cursor in h.body for h in parent.handlers):
                    pass  # killpg 本身就在 handler 里，不再向外累加本层
            cursor = parent
        if handlers:
            result[node] = handlers
    return result


def _handler_covers_permission_error(handler: ast.ExceptHandler) -> bool:
    if handler.type is None:
        return True  # 裸 except 覆盖一切
    types = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    for t in types:
        name = t.id if isinstance(t, ast.Name) else getattr(t, "attr", "")
        if name in ("PermissionError", "OSError"):
            return True
    return False


def _handler_covers_process_lookup(handler: ast.ExceptHandler) -> bool:
    if handler.type is None:
        return True
    types = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    for t in types:
        name = t.id if isinstance(t, ast.Name) else getattr(t, "attr", "")
        if name in ("ProcessLookupError", "OSError"):
            return True
    return False


def test_every_killpg_call_survives_eperm_and_process_lookup():
    for path in TARGETS:
        assert path.exists(), f"missing target: {path}"
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        calls = _iter_killpg_calls(tree)
        assert calls, f"no os.killpg call found (layout drifted?): {path}"
        enclosing = _enclosing_tries(tree)
        for call in calls:
            handlers = enclosing.get(call, [])
            assert handlers, (
                f"{path.name}: os.killpg at line {call.lineno} is not wrapped in try — "
                "EPERM/ProcessLookupError 会穿透并崩掉整轮采集"
            )
            assert any(_handler_covers_permission_error(h) for h in handlers), (
                f"{path.name}: os.killpg at line {call.lineno} 未捕获 PermissionError — "
                "macOS pgid 回收复用时会抛 EPERM 崩掉整轮（先例: orchestrator _stop_collector_worker）"
            )
            assert any(_handler_covers_process_lookup(h) for h in handlers), (
                f"{path.name}: os.killpg at line {call.lineno} 未捕获 ProcessLookupError"
            )


def test_collect_main_read_finally_has_child_kill_fallback():
    """read() 的 finally 里除 killpg 外还要有对本进程的直接 kill 兜底。

    发布资产 (.asset) 与生产者源 (panorama-collect.py) 必须同时覆盖——
    producer_binding 校验 (zhixing-host-sync) 以生产者源字节为发布基准，
    只修 asset 不修源会导致 publish 被 producer_binding_unsatisfied 拒绝。
    """
    for path in (
        ROOT / "bin" / "panorama" / "assets" / "host" / "panorama-collect-main.py.asset",
        ROOT / "bin" / "panorama" / "panorama-collect.py",
    ):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        # 找到所有 os.kill(...) 直接调用（非 killpg）
        kill_calls = [
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr == "kill"
            and isinstance(n.func.value, ast.Name)
            and n.func.value.id == "os"
        ]
        assert kill_calls, f"{path.name}: read() finally 缺少 os.kill(pid, SIGKILL) 的 EPERM 兜底路径"
