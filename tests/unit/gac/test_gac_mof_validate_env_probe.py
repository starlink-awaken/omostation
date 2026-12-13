"""gac-mof-validate 的「环境缺席 vs 真加载失败」分桶判据.

背景 (2026-12-13 实证): `projects/ecos/.git` 存在 (92 字节 gitlink 文件) 但子仓内容
未检出时, 旧判据 `not (.git).exists()` 为假 ⇒ 落到含混的「加载失败」, 把「子仓没检出」
读成 M2 drift。新判据查**内容** (`M2.parent.is_dir()`)。

本文件用 monkeypatch 钉住两侧, 使判据不依赖本机子模块检出状态。
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "bin/gac/gac-mof-validate.py"


@pytest.fixture()
def module():
    spec = importlib.util.spec_from_file_location("gac_mof_validate_env_probe", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_absent_submodule_content_reports_environment_not_drift(
    module, monkeypatch, tmp_path, capsys
) -> None:
    """子仓内容缺席 ⇒ 指明修复动作, 不报含混的「加载失败」."""
    m2 = tmp_path / "projects/ecos/src/ecos/ssot/mof/m2/gac_rule.yaml"
    monkeypatch.setattr(module, "M2", m2)
    monkeypatch.setattr(sys, "argv", ["gac-mof-validate.py", "--json"])
    assert module.main() == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert "未 checkout" in payload["error"]
    assert "git submodule update --init projects/ecos" in payload["error"]


def test_present_parent_but_missing_file_reports_load_failure(
    module, monkeypatch, tmp_path, capsys
) -> None:
    """父目录在场而文件缺席 ⇒ 这是真缺陷, 不该被说成环境问题."""
    m2 = tmp_path / "m2/gac_rule.yaml"
    m2.parent.mkdir(parents=True)
    monkeypatch.setattr(module, "M2", m2)
    monkeypatch.setattr(sys, "argv", ["gac-mof-validate.py", "--json"])
    assert module.main() == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert "加载失败" in payload["error"]
