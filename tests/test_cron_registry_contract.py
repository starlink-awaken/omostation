"""Contract tests for the six-hour Cockpit CLI availability probe."""
from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_cli_probe_is_registered_on_the_six_hour_schedule() -> None:
    cron_registry = yaml.safe_load(
        (ROOT / ".omo/cron/registry.yaml").read_text(encoding="utf-8")
    )
    entries = {
        entry["name"]: entry
        for entry in cron_registry["jobs"]
        if isinstance(entry, dict) and entry.get("name")
    }
    assert "cli-availability-probe-daily" not in entries
    entry = entries["cli-availability-probe-6h"]
    assert entry["schedule"] == "15 */6 * * *"
    # 2026-12-06 调度面分层复活: 独立 crontab 行退役, 探针活动由 cron-6h 批承载
    # (批内 run_step "cli-availability-probe")。钉随宿主承载形态更新。
    assert entry["status"] == "retired"
    assert entry["reality"] == "declared_only"
    batch = entries["cron-6h"]
    assert batch["schedule"] == "15 */6 * * *"
    assert batch["status"] == "active"
    assert batch["reality"] == "installed"
    batch_src = (
        ROOT.parent / ".local/bin/schedulers/cron-6h.sh"
    )
    if batch_src.exists():
        assert "cli-availability-probe" in batch_src.read_text(encoding="utf-8")


def test_cli_probe_script_registry_matches_the_six_hour_contract() -> None:
    script_registry = yaml.safe_load(
        (
            ROOT / "bin/_registry/scripts/governance/cli-availability-probe.yaml"
        ).read_text(encoding="utf-8")
    )
    assert script_registry["maturity"] == "active"
    triggers = [
        trigger
        for trigger in script_registry["triggers"]
        if trigger.get("type") == "cron"
    ]
    assert triggers
    assert all(trigger["schedule"] == "15 */6 * * *" for trigger in triggers)
