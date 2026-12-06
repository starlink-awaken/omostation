"""投影写手存活性判据 (omo-state-projection-guard 的 writer_disabled)。

背景: T393 下线潮把 `cross-domain-trend` / `predictive-governance` 两个投影的
写手退役 (`services.yaml` enabled=false) 之后, 投影面**静默停更** —— 产物分别
陈旧 21 / 25 天, 而守卫只看 canonical 落点, 看不见「写手没了」。

同类现象此前靠**手工 grep** 发现过 (`docs/pitfalls.md`: 「cross-domain-trend
全仓找不到任何调用者」, 2026-11-13)。本文件把那次手工发现钉成常驻判据。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
TOOL = ROOT / "bin" / "gac" / "omo-state-projection-guard.py"


def _load():
    spec = importlib.util.spec_from_file_location("_projection_guard_under_test", TOOL)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["_projection_guard_under_test"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_no_live_writer_is_reported() -> None:
    mod = _load()
    writers = {"x.py": {"services": [{"entrypoint": "bin/gac/x.py", "enabled": False}], "cron": []}}
    result = mod.probe_writer("gac-local-gate --metrics && python3 bin/gac/x.py", writers)
    assert result["checked"] is True
    assert result["live"] is False


def test_active_cron_writer_keeps_projection_live() -> None:
    """反面: 同一脚本另有一个活跃 cron 写者 ⇒ 不许报。

    实证根据: `bin/gac/anomaly-detector.py` 既是一个 enabled=false 的 service 的
    entrypoint, 又是活跃 cron `anomaly-alert-daily` 的命令 —— 只按 service 判会
    造出假阳性 (见 docs/pitfalls.md「核对声明↔接线必须以 tool 路径为键」)。
    """
    mod = _load()
    writers = {
        "anomaly-detector.py": {
            "services": [{"entrypoint": "bin/gac/anomaly-detector.py", "enabled": False}],
            "cron": ["anomaly-alert-daily"],
        }
    }
    result = mod.probe_writer("python3 bin/gac/anomaly-detector.py", writers)
    assert result["checked"] is True
    assert result["live"] is True


def test_script_without_any_writer_is_not_judged() -> None:
    """写手在仓外 / 是 omo 子命令 / 纯手工 ⇒ 不判 (不可判 ≠ 通过, 也不是失败)。"""
    mod = _load()
    assert mod.probe_writer("omo state sync", {"whatever.py": {"services": [], "cron": []}}) == {
        "checked": False
    }
    assert mod.probe_writer("bin/gac/x.py", {}) == {"checked": False}


def test_loader_reads_nested_program_entrypoint(tmp_path: Path, monkeypatch) -> None:
    """`entrypoint` 挂在 `program:` 下, 不在顶层 —— 顶层写法要仍可兜底。"""
    mod = _load()
    services = tmp_path / "services.yaml"
    services.write_text(
        yaml.safe_dump(
            {
                "services": [
                    {"id": "a", "enabled": False, "program": {"entrypoint": "bin/gac/a.py"}},
                    {"id": "b", "enabled": True, "entrypoint": "bin/gac/b.py"},
                ]
            }
        ),
        encoding="utf-8",
    )
    cron = tmp_path / "cron.yaml"
    cron.write_text(
        yaml.safe_dump(
            {
                "jobs": [
                    {"name": "c-daily", "status": "active", "command": "python3 bin/gac/c.py"},
                    {"name": "d-closed", "status": "closed", "command": "python3 bin/gac/d.py"},
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(mod, "SERVICES_REGISTRY", services)
    monkeypatch.setattr(mod, "CRON_REGISTRY", cron)

    writers = mod.load_script_writers()
    assert writers["a.py"]["services"] == [{"entrypoint": "bin/gac/a.py", "enabled": False}]
    assert writers["b.py"]["services"] == [{"entrypoint": "bin/gac/b.py", "enabled": True}]
    assert writers["c.py"]["cron"] == ["c-daily"]
    # 非 active 的 cron 不算写者
    assert "d.py" not in writers


def test_real_registry_flags_exactly_the_unwired_pair() -> None:
    """真实登记面读数: 只有 predictive_governance 无在跑写者。

    这条同时是「判据不是空转」的自证 —— 若哪天所有投影都有了写者, 它会红,
    提醒收紧或撤销本判据。

    2026-12-06 批承载判活: cross_domain_trend (omostation-periodic-batch 6h 槽)
    与 anomaly_events (cron-morning-prep) 自调度面分层复活后经批 step 判活,
    退出 unwired 名单。
    """
    mod = _load()
    writers = mod.load_script_writers()
    registry = mod.load_projection_registry()
    unwired = sorted(
        name
        for name, payload in registry.items()
        if (probe := mod.probe_writer(payload["generator"], writers)).get("checked")
        and probe["live"] is False
    )
    assert unwired == ["predictive_governance"], unwired
