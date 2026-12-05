"""E4-host 轴的契约用例 — BET-Y2Q4-T10-392 (单机契约显式化)。

被测对象: bin/mof/gen-service-configs.py 的 reality_check() host 轴
(HOST_KEY / local_hostname / 三态判定)。

契约 (spec 2026-12-04-e4-heavy-bet-t10-392 §方案 1):
- 注册表带 host 键且 == 本机 LocalHostName → 无 host findings
- host 键缺失 → E4 findings 红 (单机契约未显式化)
- host 不匹配本机 → E4 findings 红 (声明被拿到别的机器使用)
- local_hostname() 不可判定 (None) → fail-closed 红, 不得以「测不了」记绿

全部用例 hermetic: 注册表与 launchd_dir 都是 tmp 目录, E1/base 全注入,
不读真机 ~/Library/LaunchAgents。
"""

from __future__ import annotations

import importlib.util
import sys
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).parents[2]
TOOL = REPO_ROOT / "bin" / "mof" / "gen-service-configs.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("_gsc_e4host", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_registry(tmp_path: Path, host: str | None) -> Path:
    docs = "---\nschema: t/v1\n---\n"
    body = "services: []\nlaunchd_namespace:\n  workspace_prefixes:\n  - com.example\n  exempt_labels: []\n"
    if host is not None:
        body = f"host: {host}\n" + body
    registry = tmp_path / f"reg-{uuid.uuid4().hex[:8]}.yaml"
    registry.write_text(docs + body, encoding="utf-8")
    return registry


def _run(mod, registry: Path, tmp_path: Path, local_host: str | None):
    mod.local_hostname = lambda: local_host  # 注入本机名 (None = scutil 失败)
    empty_launchd = tmp_path / "launchd-empty"
    empty_launchd.mkdir(exist_ok=True)
    return mod.reality_check(
        registry_path=registry,
        launchd_dir=empty_launchd,
        e1={"status": "ok", "drift_count": 0, "drifts": []},
        workspace_root=tmp_path,
        base={"head": "x", "origin_main": "x", "relation": "equal"},
        kernel_roots={},
    )


def _host_findings(report: dict) -> list[str]:
    return [f for f in report["findings"] if "host" in f]


def test_host_match_no_finding(tmp_path):
    mod = _load_module()
    report = _run(mod, _make_registry(tmp_path, "mbp-7"), tmp_path, local_host="mbp-7")
    assert _host_findings(report) == [], report["findings"]


def test_host_missing_finds_red(tmp_path):
    mod = _load_module()
    report = _run(mod, _make_registry(tmp_path, None), tmp_path, local_host="mbp-7")
    assert any("host 键缺失" in f for f in _host_findings(report))


def test_host_mismatch_finds_red(tmp_path):
    mod = _load_module()
    report = _run(mod, _make_registry(tmp_path, "mini"), tmp_path, local_host="mbp-7")
    assert any("host 不匹配" in f and "mini" in f and "mbp-7" in f for f in _host_findings(report))


def test_host_undeterminable_fail_closed(tmp_path):
    """scutil 读不到 (None) → fail-closed 红, 「测不了」不得记绿 (反指标)。"""
    mod = _load_module()
    report = _run(mod, _make_registry(tmp_path, "mbp-7"), tmp_path, local_host=None)
    assert any("无法判定" in f and "fail-closed" in f for f in _host_findings(report))
