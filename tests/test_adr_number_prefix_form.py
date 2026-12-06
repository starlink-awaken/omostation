"""ADR 编号提取必须同时认 `NNNN-` 与 `ADR-NNNN-` 两种文件名形态。

债务 OMO-DEBT-ADR-NUMBER-REGEX-MISSES-PREFIX-FORM：5 处同形正则只认 `^(\d{4})-`，
于是 `ADR-0456-xxx.md` 形态在撞号检查 / drift 检查 / 原子防撞号分配器里**全部不可见**
（现网 0456 与 0460 已各铸出同号双文件）。本文件钉住四处正则 + 端到端撞号检测。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "filename,expected",
    [
        ("0456-governance-downshift.md", "0456"),
        ("ADR-0456-governance-downshift.md", "0456"),
        ("ADR-0460-x.md", "0460"),
    ],
)
def test_prefix_form_is_recognized(filename: str, expected: str) -> None:
    mod = _load(ROOT / "bin" / "ssot" / "adr-number-check.py", "_adr_num_check")
    assert mod.ADR_PATTERN.match(filename).group(1) == expected


def test_plain_number_form_still_works() -> None:
    """无前缀形态保持原行为（回归保护）。"""
    mod = _load(ROOT / "bin" / "ssot" / "adr-number-check.py", "_adr_num_check2")
    assert mod.ADR_PATTERN.match("0456-x.md").group(1) == "0456"


def test_duplicate_across_both_forms_is_detected(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    """`0456-a.md` 与 `ADR-0456-b.md` 必须被判为撞号（端到端走 check_adr_numbers）。"""
    (tmp_path / "0456-first.md").write_text("# a\n", encoding="utf-8")
    (tmp_path / "ADR-0456-second.md").write_text("# b\n", encoding="utf-8")
    mod = _load(ROOT / "bin" / "ssot" / "adr-number-check.py", "_adr_num_check3")
    assert mod.check_adr_numbers(tmp_path) == 1
    assert "DUPLICATE" in capsys.readouterr().out


def test_other_regex_sites_accept_prefix_form() -> None:
    """其余站点（_lib / swarm_discipline）也要认前缀形态。"""
    lib = _load(ROOT / "bin" / "adr" / "_lib.py", "_adr_lib_re")
    assert lib.ADR_NUMBER_RE.match("ADR-0460-x.md").group(1) == "0460"
    swarm = _load(ROOT / "bin" / "gac" / "swarm_discipline.py", "_swarm_disc")
    assert swarm.ADR_FILE_RE.match(".omo/_knowledge/decisions/ADR-0460-x.md").group(1) == "0460"
