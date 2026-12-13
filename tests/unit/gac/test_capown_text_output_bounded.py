"""capability-ownership 文本输出收口：info 分组截断，error/warning 全列。

背景（2026-12-14 实测）：本检查扫描面是整个 `bin/`，而注册表面只有
`mof-capabilities.yaml` 13 条（全在 `bin/mof/`）⇒ 一次运行刷出 700+ 条
`IMPL-REGISTERED` info，把**阻断档**门禁的输出整片淹掉。
收口后：文本每组最多 `MAX_LISTED_FINDINGS` 条 info，全量仍在 `--json`。

本文件直接驱动 `main()`，把四个采集函数换成受控输入 —— 不依赖真实注册表状态。
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def capown():
    return _load("capown_out", "bin/gac/check-capability-ownership.py")


def _install(monkeypatch, capown, entries=(), impls=(), bos=()):
    """把采集面换成受控输入；`_absence` 一律判「非输入缺席」（可测）。"""
    monkeypatch.setattr(capown, "_collect_registered", lambda paths: list(entries))
    monkeypatch.setattr(capown, "_collect_projects_capabilities", lambda: [])
    monkeypatch.setattr(capown, "_collect_bos_services", lambda: list(bos))
    monkeypatch.setattr(capown, "_scan_project_impls", lambda: set(impls))
    monkeypatch.setattr(capown, "_absence", lambda rel, root: False)


def _run(monkeypatch, capown, argv):
    monkeypatch.setattr(sys, "argv", ["check-capability-ownership.py", *argv])
    return capown.main()


def _info_lines(out: str, check: str = "IMPL-REGISTERED") -> list[str]:
    return [ln for ln in out.splitlines() if ln.startswith(f"[{check}:info]")]


def test_text_output_bounds_info_per_check(monkeypatch, capown, capsys):
    impls = [f"bin/f{i:03d}.py" for i in range(25)]
    _install(monkeypatch, capown, impls=impls)
    rc = _run(monkeypatch, capown, [])
    out = capsys.readouterr().out

    assert rc == 0
    assert len(_info_lines(out)) == capown.MAX_LISTED_FINDINGS
    assert f"另有 {25 - capown.MAX_LISTED_FINDINGS} 条 info 未列" in out
    # 收口的是行数本身，不只是「另有」那一行
    assert len(out.splitlines()) < 25


def test_json_output_keeps_all_findings(monkeypatch, capown, capsys):
    """截断只发生在文本分支 —— --json 必须全量，否则收口就吞了证据。"""
    impls = [f"bin/f{i:03d}.py" for i in range(25)]
    _install(monkeypatch, capown, impls=impls)
    _run(monkeypatch, capown, ["--json"])
    out = capsys.readouterr().out

    data = json.loads(out)
    assert len(data["findings"]) == 25


def test_bound_comes_from_the_constant_not_a_hardcode(monkeypatch, capown, capsys):
    """变异对照：改 `MAX_LISTED_FINDINGS` 读数必须跟着变，否则「10」是写死的。"""
    impls = [f"bin/f{i:03d}.py" for i in range(25)]
    monkeypatch.setattr(capown, "MAX_LISTED_FINDINGS", 3)
    _install(monkeypatch, capown, impls=impls)
    _run(monkeypatch, capown, [])
    out = capsys.readouterr().out

    assert len(_info_lines(out)) == 3
    assert "另有 22 条 info 未列" in out


def test_error_findings_are_all_listed(monkeypatch, capown, capsys):
    """反证：截断只能砍 info —— error 一条不漏，否则「看起来干净」会吞掉真阻断项。"""
    entries = [
        {
            "capability": f"cap-{i}",
            "path": f"bin/missing-{i}.py",
            "owner": "someone",
            "explicit_owner": True,
            "registered": True,
        }
        for i in range(12)
    ]
    _install(monkeypatch, capown, entries=entries)
    rc = _run(monkeypatch, capown, [])
    out = capsys.readouterr().out

    errors = [ln for ln in out.splitlines() if ln.startswith("[IMPL-EXISTS:error]")]
    assert len(errors) == 12
    assert "另有" not in out
    assert rc == 1
