"""launchd 登记的授权状态必须与 services.yaml 对齐，且未授权项必须有人负责（BET-Y2Q4-T10-369）。

背景（2026-11-29）：
`bin/scheduler-compile.py::compile_launchd` 以 `status=active` 决定 launchd 平面的活跃集，
而 launchd 服务的**授权口径**在 `.omo/_truth/registry/services.yaml`（`enabled`）。
两个面对不齐时，登记面会把「声明面未授权」的服务照旧编进产物，于是矛盾被静默吞掉。

本用例只读仓内两份文件（registry + services）+ 债条目录，不碰机器态：

- **(a) 未声明**：active 的 launchd 登记在 services.yaml 里查无此 label ⇒ 红灯。
  登记面声明了授权面不存在的服务。
- **(b) 未授权但在跑**：active 的 launchd 登记，其 services.yaml 记录 `enabled=false`
  ⇒ 允许存在（机器实装事实与授权事实是两个面，本用例不判谁对），但必须带 `ssot_conflict`
  说明，并且该冲突文本必须引用一条**在册债条**（`.omo/debt/items/` 下确有对应文件）。
  即「未授权但在跑」这件事必须落到某个负责人名下，不允许静默。
- (c) `proposed` 却 `reality=installed` 之类由既有不变式负责
  （`tests/unit/test_cron_registry_reality_invariants.py` 的 i2），本用例不重复。

授权口径：**只看 `enabled`**。`generate: false` 是 observe-only 合法形态
（本仓不生成该 plist，但服务本就该被安装），不减授权 ——
否则会把本机真实在跑的服务误判成未授权。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

DEBT_ITEM_GLOB = "*.yaml"
DEBT_ID_PATTERN = re.compile(r"\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+\b")


def _repo_root() -> Path:
    """向上找仓根：同时含 `bin/` 与 `.omo/` 的那一层（不写死 parents 深度）。"""
    for candidate in Path(__file__).resolve().parents:
        if (candidate / "bin").is_dir() and (candidate / ".omo").is_dir():
            return candidate
    raise AssertionError("找不到仓根（缺 bin/ 或 .omo/）")


ROOT = _repo_root()
REGISTRY = ROOT / ".omo/cron/registry.yaml"
SERVICES = ROOT / ".omo/_truth/registry/services.yaml"
DEBT_ITEMS = ROOT / ".omo/debt/items"


def _registry_jobs() -> list[dict]:
    jobs: list[dict] = []
    for doc in yaml.safe_load_all(REGISTRY.read_text(encoding="utf-8")):
        if isinstance(doc, dict):
            jobs.extend(job for job in (doc.get("jobs") or []) if isinstance(job, dict))
    return jobs


def _services_by_label() -> dict[str, dict]:
    """services.yaml → label → 声明。

    两种形态都收：顶层 `services:` 可能是 list，也可能是 id → 声明 的映射。
    """
    services: dict[str, dict] = {}
    for doc in yaml.safe_load_all(SERVICES.read_text(encoding="utf-8")):
        if not isinstance(doc, dict):
            continue
        raw = doc.get("services")
        if isinstance(raw, dict):
            iterable = [dict(value or {}, id=key) for key, value in raw.items()]
        elif isinstance(raw, list):
            iterable = [item for item in raw if isinstance(item, dict)]
        elif doc.get("id"):
            iterable = [doc]
        else:
            continue
        for svc in iterable:
            label = svc.get("label")
            if isinstance(label, str) and label:
                services[label] = svc
    return services


def _registered_debt_ids() -> set[str]:
    """在册债条 id —— 取自 `.omo/debt/items/*.yaml` 的 `id` 字段（不是文件名）。"""
    ids: set[str] = set()
    for path in sorted(DEBT_ITEMS.glob(DEBT_ITEM_GLOB)):
        try:
            doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError:
            continue
        if isinstance(doc, dict) and isinstance(doc.get("id"), str):
            ids.add(doc["id"])
    return ids


def _active_launchd_jobs() -> list[dict]:
    return [
        job
        for job in _registry_jobs()
        if "launchd" in (job.get("planes") or []) and job.get("status", "active") == "active"
    ]


def test_registry_has_launchd_plane_entries() -> None:
    """前提自证：登记面确实有 active 的 launchd 条目，否则下面两例全是空转。

    2026-12-05 (T393): launchd 面可以合法清零 —— 2026-12-04 下线潮把散装 launchd
    全量迁去 ~/.local/bin/schedulers/ 统一调度面后, registry 里零 active launchd
    条目是宿主现实。前提自证不再硬 assert 非空, 改为空时 skip (判据空转是现实,
    不是登记面坏了); (a)(b) 两例同 skip。
    """
    launchd = _active_launchd_jobs()
    if not launchd:
        pytest.skip("launchd 面已无 active 条目 (2026-12-04 下线潮全量迁移, BET-Y2Q4-T10-393) —— 判据空转是宿主现实")


def test_active_launchd_entries_are_declared_in_services_registry() -> None:
    """(a) active 的 launchd 登记必须在 services.yaml 里有对应 label。"""
    launchd = _active_launchd_jobs()
    if not launchd:
        pytest.skip("launchd 面已无 active 条目 (BET-Y2Q4-T10-393) —— 判据空转是宿主现实")
    services = _services_by_label()
    undeclared = [
        f"{job['name']} -> {job.get('label') or 'com.omostation.' + job['name']}"
        for job in _active_launchd_jobs()
        if (job.get("label") or f"com.omostation.{job['name']}") not in services
    ]
    assert not undeclared, (
        "以下 active launchd 登记在 services.yaml 里查无此 label —— 登记面声明了授权面没有的服务:\n"
        + "\n".join(f"  {item}" for item in undeclared)
    )


def test_unauthorized_active_launchd_entries_are_owned_by_a_registered_debt() -> None:
    """(b) active 但 services.yaml enabled=false 的登记，必须带 ssot_conflict 并引用在册债条。"""
    launchd = _active_launchd_jobs()
    if not launchd:
        pytest.skip("launchd 面已无 active 条目 (BET-Y2Q4-T10-393) —— 判据空转是宿主现实")
    services = _services_by_label()
    debt_ids = _registered_debt_ids()
    problems: list[str] = []
    for job in _active_launchd_jobs():
        label = job.get("label") or f"com.omostation.{job['name']}"
        svc = services.get(label)
        if svc is None or svc.get("enabled", True):
            continue
        conflict = job.get("ssot_conflict")
        if not conflict:
            problems.append(f"{job['name']} -> {label} (services.yaml enabled=false, 但登记面无 ssot_conflict)")
            continue
        cited = set(DEBT_ID_PATTERN.findall(str(conflict)))
        owned = cited & debt_ids
        if not owned:
            problems.append(
                f"{job['name']} -> {label} (ssot_conflict 未引用任何在册债条; "
                f"文中 id={sorted(cited) or '无'})"
            )
    assert not problems, (
        "以下 active launchd 登记在 services.yaml 里未获授权，且未落到在册债条名下 —— "
        "「未授权但在跑」必须有人负责:\n" + "\n".join(f"  {item}" for item in problems)
    )


def test_debt_registry_is_readable() -> None:
    """前提自证：债条目录读得到 id，否则上一例会把所有引用判成悬空。"""
    debt_ids = _registered_debt_ids()
    assert debt_ids, f"读不到在册债条 id：{DEBT_ITEMS}"
