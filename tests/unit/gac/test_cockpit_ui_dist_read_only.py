"""The UI governance judge may read artifacts, never build or activate anything."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "bin/ssot/check-cockpit-ui-dist.py"


def load():
    spec = importlib.util.spec_from_file_location("ui_dist_check", SCRIPT)
    assert spec and spec.loader
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def build(dist, *, icon=False):
    (dist / "assets").mkdir(parents=True)
    (dist / "assets/app.js").write_text("let x=1")
    (dist / "index.html").write_text(
        '<script type="module" src="/assets/app.js"></script>'
        + ('<link rel="icon" href="/favicon.svg">' if icon else "")
    )


def test_absent_source_is_explicitly_unmeasured(tmp_path):
    m = load()
    r = m.check(tmp_path, {})
    assert r["measured"] is False and r["reason"] == "dependencies_unchecked" and not r["ok"]
    assert not r["build_performed"] and not list(tmp_path.iterdir())


def test_materialized_source_missing_dist_stays_blocking_and_never_builds(tmp_path):
    source = tmp_path / "projects/cockpit-ui"
    source.mkdir(parents=True)
    (source / "package.json").write_text("{}")
    m = load()
    r = m.check(tmp_path, {})
    assert r["measured"] is True and r["status"] == "FAIL" and not r["ok"]
    assert not (source / "dist").exists() and not r["build_performed"]


def test_explicit_dist_basename_and_icon_paths_are_checked(tmp_path):
    dist = tmp_path / "prebuilt"
    build(dist, icon=True)
    m = load()
    r = m.check(tmp_path, {"COCKPIT_UI_DIST": "prebuilt"})
    assert r["status"] == "FAIL"  # referenced favicon not built
    (dist / "favicon.svg").write_text("<svg/>")
    before = {p.relative_to(dist): p.read_bytes() for p in dist.rglob("*") if p.is_file()}
    r = m.check(tmp_path, {"COCKPIT_UI_DIST": "prebuilt"})
    assert r["status"] == "PASS" and r["measured"] is True
    assert not r["browser_verified"] and not r["build_performed"]
    assert {p.relative_to(dist): p.read_bytes() for p in dist.rglob("*") if p.is_file()} == before


def test_explicit_missing_dist_is_failure_not_source_skip(tmp_path):
    m = load()
    r = m.check(tmp_path, {"COCKPIT_UI_DIST": "not-built"})
    assert r["status"] == "FAIL" and r["measured"] is True


def test_ui_index_and_icon_links_do_not_follow_outside_dist(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "index.html").write_text('<script type="module" src="/assets/app.js"></script>')
    (dist / "assets").mkdir()
    (dist / "assets/app.js").write_text("let x=1")
    (dist / "index.html").symlink_to(outside / "index.html")
    m = load()
    assert m.check(tmp_path, {"COCKPIT_UI_DIST": "dist"})["status"] == "FAIL"
    (dist / "index.html").unlink()
    (dist / "index.html").write_text(
        '<script type="module" src="/assets/app.js"></script><link rel="icon" href="/favicon.svg">'
    )
    (outside / "icon").write_text("<svg/>")
    (dist / "favicon.svg").symlink_to(outside / "icon")
    assert m.check(tmp_path, {"COCKPIT_UI_DIST": "dist"})["status"] == "FAIL"


def test_real_build_assets_good_but_browser_unmeasured(tmp_path):
    ui = tmp_path / "projects/cockpit-ui"
    ui.mkdir(parents=True)
    (ui / "package.json").write_text("{}")
    build(ui / "dist")
    m = load()
    r = m.check(tmp_path, {})
    assert r["status"] == "PASS" and r["ok"] and not r["browser_verified"]


def test_gac_uses_explicit_json_observation_for_both_policy_sources():
    import ast

    gate = ROOT / "bin/gac/gac-local-gate.py"
    tree = ast.parse(gate.read_text())
    declarations = [
        n
        for n in tree.body
        if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.target.id == "REQUIRED_COMMAND_FLAGS"
    ]
    assert len(declarations) == 1
    flags = ast.literal_eval(declarations[0].value)
    assert flags["check-cockpit-ui-dist"] == ("--json",)
    assert '["bin/ssot/check-cockpit-ui-dist.py", "--json"]' in gate.read_text()


def test_root_static_mount_symlink_and_wrong_module_type_are_rejected(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "static").mkdir()
    (dist / "static/app.js").write_text("fixture")
    (dist / "assets").symlink_to(dist / "static", target_is_directory=True)
    (dist / "index.html").write_text('<script type="module" src="/assets/app.js"></script>')
    m = load()
    assert m.check(tmp_path, {"COCKPIT_UI_DIST": "dist"})["status"] == "FAIL"
    (dist / "assets").unlink()
    (dist / "assets").mkdir()
    (dist / "assets/app.css").write_text("fixture")
    (dist / "index.html").write_text('<script type="module" src="/assets/app.css"></script>')
    assert m.check(tmp_path, {"COCKPIT_UI_DIST": "dist"})["status"] == "FAIL"
