"""`tests/conftest.py` 宿主零污染守卫的 root 策略判据。

背景 (2026-12-05): 旧实现只在 `canonical != checkout` 时才给 canonical 追加
"created" 条目 ⇒ **在主工作区里跑测试**（最常见的跑法）时该根只剩 "all",
后台写者的修改被报成测试污染, 出现「N passed 却 rc=1」:

    pytest tests/test_agent_clone_hardening.py  →  61 passed, rc=1
    报: M .omo/state/agent-beliefs/{audit.log,index.yaml}

模块 docstring 自己给的理由 (主工作区是活的生产面, 修改多来自后台写者且不可
归因, 所以只报新增) 与该分支判断是矛盾的。

**注意策略取决于「这里是不是那个有后台写者的活生产面」, 不是「能不能解析出
canonical」**: CI / 新克隆解析不到 `~/Workspace`, 那里没有后台写者, 检出必须
保持 "all" 的全量守卫 —— 放宽只在 `canonical_root() **解析成功且等于检出**` 时生效。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
CONFTEST = ROOT / "tests" / "conftest.py"


def _conftest():
    spec = importlib.util.spec_from_file_location("_tests_conftest_under_test", CONFTEST)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["_tests_conftest_under_test"] = module
    spec.loader.exec_module(module)
    return module


def _canonical() -> Path | None:
    """canonical 根; 解析不到 (CI / 新克隆) 返回 None。"""
    sys.path.insert(0, str(ROOT / "bin" / "lib"))
    try:
        from repo_root import canonical_root  # noqa: PLC0415

        return Path(canonical_root()).resolve()
    except Exception:  # noqa: BLE001 — 守卫自己也是这么 fail 的
        return None


CHECKOUT = Path(__file__).resolve().parents[3]


def test_unresolvable_canonical_keeps_all_policy(monkeypatch) -> None:
    """解析不到 canonical (CI / 新克隆) ⇒ 检出必须仍按 "all" 全量报。

    这里放宽 = 在**没有后台写者**的环境里放弃对「测试改了运行态面」的守卫。
    用 patch 让 `canonical_root()` 抛错来确定性复现, 不依赖跑在哪台机器上。
    """
    sys.path.insert(0, str(ROOT / "bin" / "lib"))
    import repo_root  # noqa: PLC0415

    def _boom():  # noqa: ANN202
        raise RuntimeError("定位不到规范检出 (CI/新克隆情形)")

    monkeypatch.setattr(repo_root, "canonical_root", _boom)
    assert _conftest()._watched_roots() == [(CHECKOUT, "all")]


def test_worktree_checkout_keeps_all_policy() -> None:
    """worktree (checkout != canonical) 是一次性面, 修改可归因 ⇒ "all"。"""
    canonical = _canonical()
    if canonical is None or canonical == CHECKOUT:
        pytest.skip("需要 checkout != canonical 的 worktree 情形")
    roots = dict(_conftest()._watched_roots())
    assert roots.get(CHECKOUT) == "all", f"worktree 检出应挂 all: {roots}"
    assert roots.get(canonical) == "created", f"canonical 应挂 created: {roots}"


def test_canonical_checkout_uses_created_policy() -> None:
    """本检出**就是** canonical (活的生产面) ⇒ 只报新增。

    旧实现给的是 "all", 后台写者的修改因此被报成测试污染。
    """
    canonical = _canonical()
    if canonical != CHECKOUT:
        pytest.skip("需要在 canonical 检出里跑")
    assert _conftest()._watched_roots() == [(CHECKOUT, "created")]


def test_canonical_checkout_does_not_report_modifications(monkeypatch) -> None:
    """复现假红现场: 在主工作区跑测试时, 该根不得报 `M`。

    做法: 把模块的 `__file__` 冒充成 canonical 检出的 conftest 路径, 于是
    `parents[1] == canonical_root()` —— 正是「在 ~/Workspace 里跑 pytest」的情形。
    """
    canonical = _canonical()
    if canonical is None:
        pytest.skip("本机解析不到 canonical, 该假红只在主工作区出现")
    module = _conftest()
    monkeypatch.setattr(module, "__file__", str(canonical / "tests" / "conftest.py"))
    assert module._watched_roots() == [(canonical, "created")], (
        "canonical 检出必须挂 created 策略, 否则后台写者的修改会被报成测试污染"
    )
