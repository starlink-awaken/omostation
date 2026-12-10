#!/usr/bin/env python3
"""`ci-surfaces.yaml` 的登记面必须覆盖每一个 `check-*` 工具 (hermetic)。

背景 (2026-12-10)：实测 `bin/**/check-*.py` 共 110 个（排除 `bin/_archive`），
其中 **8 个已接线却没登记** —— `check-bin-quota-diff` / `check-conflict-markers` /
`check-pitfall-gat006` / `check-swarm-collision` / `check-task-field-governance` /
`check-test-collection` / `check-test-host-hygiene`（前 7 个由 `gac-local-gate.py`
的 `GATES_LIST` 执行）与 `check-mcptool-impl-drift`（由 `.omo/cron` 的 `cron-nightly`
批 `steps` 执行）。

为什么这是缺陷：`check-ci-surfaces.py` 的 `NO-CI-PLANE` / `UNWIRED` 报告**只对已登记
的工具**做判断 —— 登记面比真值窄时，那些工具既不被报「未接线」也不被报「干净」，
而汇总行的「CI 平面干净」读起来仍然权威。**登记面 ≠ 真值** 是这类 SSOT 最常见的
静默失效：没有任何东西会红，直到有人按登记面去理解执行面。

范围限定：只管 `bin/**/check-*.py`（`bin/_archive/**` 是归档面，不算在册）。
反方向（登记条目指向不存在的工具）由 `bin/gac/check-ci-surfaces.py` 自己的
`orphan_registered` 读数覆盖，不在本文件重复。
"""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = ROOT / ".omo" / "_truth" / "registry" / "ci-surfaces.yaml"


def _in_force_checkers() -> set[str]:
    """在册的 check-* 工具（相对仓根），排除归档面。"""
    return {
        str(p.relative_to(ROOT))
        for p in sorted((ROOT / "bin").rglob("check-*.py"))
        if "_archive" not in p.parts
    }


def _registered_tools() -> set[str]:
    data = yaml.safe_load(REGISTRY.read_text(encoding="utf-8")) or {}
    return {str(e.get("tool")) for e in data.get("surfaces") or [] if e.get("tool")}


def _unregistered(checkers: set[str], registered: set[str]) -> list[str]:
    return sorted(checkers - registered)


def test_every_in_force_checker_is_registered() -> None:
    checkers = _in_force_checkers()
    # 防判据空转: 扫描面本身得是真集合, 否则「差集为空」可能只是没扫到东西
    assert len(checkers) > 50, f"只扫到 {len(checkers)} 个 check-*.py, 判据等于没跑"
    assert REGISTRY.is_file(), REGISTRY
    missing = _unregistered(checkers, _registered_tools())
    assert missing == [], f"以下在册 check-* 工具未登记进 ci-surfaces.yaml: {missing}"


def test_detector_is_not_a_no_op() -> None:
    """合成违规自证: 造一个未登记的检查器 ⇒ 判据必须点名它。"""
    registered = {"bin/gac/check-aaa.py"}
    assert _unregistered({"bin/gac/check-aaa.py", "bin/gac/check-zzz.py"}, registered) == [
        "bin/gac/check-zzz.py"
    ]


def test_registered_checker_is_not_flagged() -> None:
    """反向: 已登记的不算缺口 (与上一条合成对, 防「恒报全部」式空转)。"""
    registered = {"bin/gac/check-aaa.py", "bin/gac/check-bbb.py"}
    assert _unregistered({"bin/gac/check-aaa.py", "bin/gac/check-bbb.py"}, registered) == []
