"""check-uv-lock-drift 的判据自证 —— 全部在 tmp_path 造 pyproject/lock, 不读真实仓。

背景: `uv run --project <x>` 在 manifest 与 lock 不一致时会**回写 uv.lock** (#6024),
而 dependabot 用 pip 生态时根本不刷 uv.lock —— 漂移会一直留着。本工具把它变成读数。
"""

from __future__ import annotations

import importlib.util
import json
import pathlib

import pytest

MOD_PATH = pathlib.Path(__file__).resolve().parents[3] / "bin" / "gac" / "check-uv-lock-drift.py"


def _mod():
    spec = importlib.util.spec_from_file_location("check_uv_lock_drift", MOD_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _project(root: pathlib.Path, name: str, deps: list[str], lock_specifiers: dict[str, str]) -> pathlib.Path:
    """造一个最小 uv 工程。lock_specifiers 是 lock 记的下限(可以与 manifest 不同)。"""
    proj = root / name
    proj.mkdir(parents=True)
    body = ",\n".join(f'  "{d}"' for d in deps)
    (proj / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\nversion = "0.1.0"\ndependencies = [\n{body},\n]\n',
        encoding="utf-8",
    )
    entries = ",\n".join(f'    {{ name = "{n}", specifier = "{s}" }}' for n, s in lock_specifiers.items())
    (proj / "uv.lock").write_text(
        f'[[package]]\nname = "{name}"\nversion = "0.1.0"\nsource = {{ virtual = "." }}\n'
        f"\n[package.metadata]\nrequires-dist = [\n{entries},\n]\n",
        encoding="utf-8",
    )
    return proj


def test_drift_is_detected(tmp_path: pathlib.Path) -> None:
    m = _mod()
    proj = _project(tmp_path, "demo", ["fastmcp>=4.2.6"], {"fastmcp": ">=4.2.2"})
    r = m.check_project(proj)
    assert r["ok"] is False
    assert r["drift"] == [{"name": "fastmcp", "manifest": ">=4.2.6", "lock": ">=4.2.2"}]


def test_in_sync_project_passes(tmp_path: pathlib.Path) -> None:
    m = _mod()
    proj = _project(tmp_path, "demo", ["fastmcp>=4.2.6"], {"fastmcp": ">=4.2.6"})
    r = m.check_project(proj)
    assert r["ok"] is True and r["drift"] == []


def test_editable_and_directory_sources_are_skipped(tmp_path: pathlib.Path) -> None:
    """缺 specifier 的条目(editable/directory/无约束)不参与比较 —— 它们本来就没有下限。"""
    m = _mod()
    proj = tmp_path / "demo"
    proj.mkdir()
    (proj / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "0.1.0"\ndependencies = ["ecos"]\n',
        encoding="utf-8",
    )
    (proj / "uv.lock").write_text(
        '[[package]]\nname = "demo"\nversion = "0.1.0"\n\n'
        '[package.metadata]\nrequires-dist = [\n    { name = "ecos", directory = "../ecos" },\n]\n',
        encoding="utf-8",
    )
    assert m.check_project(proj)["ok"] is True


def test_main_reports_and_exit_codes(tmp_path: pathlib.Path, capsys) -> None:
    """有漂移 ⇒ exit 1; 加 --advisory ⇒ exit 0 且仍然报出来。"""
    m = _mod()
    _project(tmp_path, "drifty", ["x>=2"], {"x": ">=1"})
    rc = m.main(["--root", str(tmp_path)])
    out = capsys.readouterr().out
    assert rc == 1 and "1 条漂移" in out

    rc_adv = m.main(["--root", str(tmp_path), "--advisory"])
    out_adv = capsys.readouterr().out
    assert rc_adv == 0 and "1 条漂移" in out_adv


def test_json_shape(tmp_path: pathlib.Path, capsys) -> None:
    m = _mod()
    _project(tmp_path, "drifty", ["x>=2"], {"x": ">=1"})
    assert m.main(["--root", str(tmp_path), "--json"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False and payload["drift_total"] == 1
    assert payload["results"], "results 为空 ⇒ 上面的断言是空转"


@pytest.mark.parametrize(
    ("deps", "lock_spec", "expected"),
    [
        (["x>=2"], {"x": ">=2"}, True),
        (["x>=2"], {"x": ">=1"}, False),
        (["x[socks]>=2"], {"x": ">=2"}, True),  # manifest 带 extras, lock 单列 extras
        (["x>=2", "y>=3"], {"x": ">=2", "y": ">=3"}, True),
    ],
)
def test_specifier_matching(tmp_path: pathlib.Path, deps, lock_spec, expected) -> None:
    m = _mod()
    proj = _project(tmp_path, "demo", deps, lock_spec)
    assert m.check_project(proj)["ok"] is expected
