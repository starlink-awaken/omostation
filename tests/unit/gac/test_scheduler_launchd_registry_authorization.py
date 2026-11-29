"""launchd 登记的授权必须与 services.yaml 一致（BET-Y2Q4-T10-369 常驻判据）。

背景（2026-11-29）：
`.omo/cron/registry.yaml` 里 `resident-launchd-sediment` / `-monitor` / `-heartbeat`
三条登记各自带着 `ssot_conflict`，明写「services.yaml 声明 `enabled=false`，且无受控
产物 ⇒ 故降级为 `proposed`」—— 但三条的 `status` 长期仍是 `active`。于是
`bin/scheduler-compile.py::compile_launchd` 照旧把它们编译进产物，
panorama 的 launchd 健康读数也把它们算成活跃服务。

既有判据 `tests/unit/test_scheduler_compile_launchd_plane.py` 早已写好这一条，
但它**不在任何 CI 白名单**（仓库内 `tests/unit/**` 逐文件点名才会被 CI 跑），
且同文件里另有依赖本机 `~/Library/LaunchAgents` 的用例 —— 整个文件不能进 CI。

本用例只读仓内两份文件（registry + services），是那份既有判据的**可 CI 化子集**：
覆盖面与 `test_active_launchd_entries_are_authorized_by_services_registry` +
`test_downgraded_entries_carry_ssot_conflict_trace` 重叠，属刻意取舍
（lane 隔离使 `tests/unit/**` 与 `.omo/**` 不能同 commit 交付，见 spec 的「已知取舍」）。

授权口径：**只看 `enabled`**。`generate: false` 是 observe-only 合法形态
（本仓不生成该 plist，但服务本就该被安装），不减授权 ——
否则会把本机真实在跑的服务误判成未授权。
"""

from __future__ import annotations

from pathlib import Path

import yaml

def _repo_root() -> Path:
    """向上找仓根：同时含 `bin/` 与 `.omo/` 的那一层（不写死 parents 深度）。"""
    for candidate in Path(__file__).resolve().parents:
        if (candidate / "bin").is_dir() and (candidate / ".omo").is_dir():
            return candidate
    raise AssertionError("找不到仓根（缺 bin/ 或 .omo/）")


ROOT = _repo_root()
REGISTRY = ROOT / ".omo/cron/registry.yaml"
SERVICES = ROOT / ".omo/_truth/registry/services.yaml"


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


def test_registry_has_launchd_plane_entries() -> None:
    """前提自证：登记面确实有 launchd 条目，否则下面两例全是空转。"""
    jobs = _registry_jobs()
    assert jobs, f"读不到登记条目：{REGISTRY}"
    launchd = [
        job
        for job in jobs
        if "launchd" in (job.get("planes") or [])
        and job.get("status", "active") == "active"
    ]
    assert launchd, "登记面没有任何 active 的 launchd 条目 —— 判据前提不成立"


def test_active_launchd_entries_are_authorized_by_services_registry() -> None:
    """active 的 launchd 登记必须在 services.yaml 里获授权（授权只看 enabled）。"""
    services = _services_by_label()
    unauthorized: list[str] = []
    for job in _registry_jobs():
        if "launchd" not in (job.get("planes") or []):
            continue
        if job.get("status", "active") != "active":
            continue
        label = job.get("label") or f"com.omostation.{job['name']}"
        svc = services.get(label)
        if svc is None:
            unauthorized.append(f"{job['name']} -> {label} (services.yaml 无此 label)")
        elif not svc.get("enabled", True):
            unauthorized.append(f"{job['name']} -> {label} (services.yaml enabled=false)")
    assert not unauthorized, (
        "以下 active launchd 登记在 services.yaml 里未获授权 —— 应降级为 proposed:\n"
        + "\n".join(f"  {item}" for item in unauthorized)
    )


def test_downgraded_entries_carry_ssot_conflict_trace() -> None:
    """降级过的条目必须留痕，否则事后无从判断它为何不是 active。"""
    conflicted = [job for job in _registry_jobs() if job.get("ssot_conflict")]
    assert conflicted, "预期存在被 services.yaml 否决而降级的条目"
    for job in conflicted:
        assert job.get("status") != "active", f"{job['name']} 带 ssot_conflict 却仍是 active"
        assert "services.yaml" in job["ssot_conflict"], (
            f"{job['name']} 的 ssot_conflict 未指明依据"
        )
