"""`tests/conftest.py` 宿主零污染守卫的 root 策略判据。

背景 (2026-12-05): 旧实现只在 `canonical != checkout` 时才给 canonical 追加
"created" 条目 ⇒ **在主工作区里跑测试**（最常见的跑法）时该根只剩 "all",
后台写者的修改被报成测试污染, 出现「N passed 却 rc=1」:

    pytest tests/test_agent_clone_hardening.py  →  61 passed, rc=1
    报: M .omo/state/agent-beliefs/{audit.log,index.yaml}

模块 docstring 自己给出的理由 (主工作区是活的生产面, 修改多来自后台写者且不可
归因, 所以只报新增) 与「checkout == canonical 时用 all」是**自相矛盾**的。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CONFTEST = ROOT / "tests" / "conftest.py"


def _conftest():
    spec = importlib.util.spec_from_file_location("_tests_conftest_under_test", CONFTEST)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["_tests_conftest_under_test"] = module
    spec.loader.exec_module(module)
    return module


def _canonical() -> Path:
    sys.path.insert(0, str(ROOT / "bin" / "lib"))
    from repo_root import canonical_root  # noqa: PLC0415

    return Path(canonical_root()).resolve()


def test_canonical_root_always_uses_created_policy() -> None:
    """不管本检出是不是 canonical, canonical 根的策略都必须是 created。"""
    policies = [policy for root, policy in _conftest()._watched_roots() if root == _canonical()]
    assert policies == ["created"], f"canonical 根策略必须是 ['created'], 实测 {policies}"


def test_canonical_checkout_is_not_double_listed() -> None:
    """checkout == canonical 时不许对同一根同时给 all 与 created。"""
    checkout = Path(__file__).resolve().parents[3]
    roots = _conftest()._watched_roots()
    if checkout != _canonical():
        return  # 该情形只在主工作区跑时成立
    assert roots == [(checkout, "created")], f"canonical 检出应只挂 created: {roots}"


def test_worktree_checkout_keeps_all_policy() -> None:
    """非 canonical 的检出 (worktree) 是一次性面, 修改可归因 ⇒ 仍报 all。"""
    checkout = Path(__file__).resolve().parents[3]
    canonical = _canonical()
    if checkout == canonical:
        return  # 在 canonical 里跑时无从对照
    roots = dict(_conftest()._watched_roots())
    assert roots.get(checkout) == "all", f"worktree 检出应挂 all: {roots}"
    assert roots.get(canonical) == "created", f"canonical 应挂 created: {roots}"


def test_canonical_checkout_does_not_report_modifications(monkeypatch) -> None:
    """复现假红现场: 在主工作区跑测试时, 该根不得报 `M`。

    做法: 把模块的 `__file__` 冒充成 canonical 检出的 conftest 路径, 于是
    `parents[1] == canonical_root()` —— 正是「在 ~/Workspace 里跑 pytest」的情形。
    旧实现在此返回 `[(canonical, "all")]`, 后台写者的修改因此被报成测试污染。
    """
    module = _conftest()
    canonical = _canonical()
    monkeypatch.setattr(module, "__file__", str(canonical / "tests" / "conftest.py"))
    assert module._watched_roots() == [(canonical, "created")], (
        "canonical 检出必须挂 created 策略, 否则后台写者的修改会被报成测试污染"
    )
