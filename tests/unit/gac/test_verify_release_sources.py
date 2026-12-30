"""Synthetic Git fixtures; no network or production state."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
from verify_release_sources import hub_id, inventory


def git(p, *args):
    return subprocess.check_output(["git", "-C", str(p), *args], text=True).strip()


def make_repo(p, name, files):
    p.mkdir(parents=True, exist_ok=True)
    git(p, "init", "-q")
    git(p, "remote", "add", "origin", "https://github.com/" + name + ".git")
    for rel, data in files.items():
        f = p / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(data)
    git(p, "add", ".")
    git(p, "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture")
    return git(p, "rev-parse", "HEAD")


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "root"
    rootsha = make_repo(
        root,
        "starlink-awaken/omostation",
        {
            ".gitignore": "projects/a/\nprojects/b/\nprojects/c/\n",
            ".gitmodules": "".join(
                '[submodule "projects/'
                + p
                + '"]\n\tpath = projects/'
                + p
                + "\n\turl = https://github.com/starlink-awaken/omostation-"
                + p
                + ".git\n"
                for p in "abc"
            ),
        },
    )
    return root, rootsha


def by_path(report):
    return {r["path"]: r for r in report["projects"]}


def test_missing_and_fake_root_are_distinct(workspace):
    root, sha = workspace
    (root / "projects/a").mkdir(parents=True)
    d = inventory(root)
    assert d["tracked_gitlinks"] == 0 and d["declared_projects"] == 3
    r = by_path(d)
    assert r["projects/a"]["status"] == "NOT_OWN_GIT_ROOT"
    assert r["projects/b"]["status"] == "ABSENT"
    assert d["source_pin_check"] == "INCOMPLETE"


def test_observed_unpinned_then_pinned(workspace):
    root, sha = workspace
    a = make_repo(root / "projects/a", "starlink-awaken/omostation-a", {"README": "a"})
    assert by_path(inventory(root))["projects/a"]["status"] == "OBSERVED_UNPINNED"
    good = inventory(root, {"root": sha, "projects": {"projects/a": a}}, ["projects/a"])
    assert good["source_pin_check"] == "MATCH_SELECTED_SCOPE"
    assert good["runtime_verified"] is False
    bad = inventory(root, {"root": sha, "projects": {"projects/a": "0" * 40}}, ["projects/a"])
    assert by_path(bad)["projects/a"]["status"] == "PIN_MISMATCH"


def test_dirty_and_wrong_repo_do_not_pass(workspace):
    root, sha = workspace
    a = make_repo(root / "projects/a", "starlink-awaken/omostation-a", {"README": "a"})
    b = make_repo(root / "projects/b", "example/wrong", {"README": "b"})
    (root / "projects/a/README").write_text("modified")
    r = by_path(inventory(root, {"root": sha, "projects": {"projects/a": a, "projects/b": b}}))
    assert r["projects/a"]["status"] == "DIRTY"
    assert r["projects/b"]["status"] == "WRONG_OR_UNKNOWN_REPOSITORY"


def test_transitive_source_closure_requires_every_pin(workspace):
    root, sha = workspace
    a = make_repo(
        root / "projects/a", "starlink-awaken/omostation-a", {"pyproject.toml": '[tool.uv.sources]\nb={path="../b"}\n'}
    )
    b = make_repo(
        root / "projects/b", "starlink-awaken/omostation-b", {"pyproject.toml": '[tool.uv.sources]\nc={path="../c"}\n'}
    )
    d = inventory(root, {"root": sha, "projects": {"projects/a": a, "projects/b": b}}, ["projects/a"])
    assert d["declared_path_closure"] == ["projects/a", "projects/b", "projects/c"]
    assert d["source_pin_check"] == "INCOMPLETE"
    assert d["required_source_path_gaps"][0]["target"] == "projects/c"
    c = make_repo(root / "projects/c", "starlink-awaken/omostation-c", {"README": "c"})
    d = inventory(root, {"root": sha, "projects": {"projects/a": a, "projects/b": b, "projects/c": c}}, ["projects/a"])
    assert d["source_pin_check"] == "MATCH_SELECTED_SCOPE"


def test_remote_credentials_never_in_report(workspace):
    root, sha = workspace
    a = make_repo(root / "projects/a", "starlink-awaken/omostation-a", {"README": "a"})
    git(
        root / "projects/a",
        "remote",
        "set-url",
        "origin",
        "https://fixture-token@github.com/starlink-awaken/omostation-a.git",
    )
    report = inventory(root, {"root": sha, "projects": {"projects/a": a}}, ["projects/a"])
    assert report["source_pin_check"] == "MATCH_SELECTED_SCOPE"
    assert "fixture-token" not in json.dumps(report)
    assert hub_id("https://github.com.evil.test/owner/repo.git") is None


def test_escaping_symlink_is_rejected(workspace, tmp_path):
    root, sha = workspace
    dest = tmp_path / "outside"
    dest.mkdir()
    (root / "projects").mkdir()
    (root / "projects/a").symlink_to(dest, target_is_directory=True)
    assert by_path(inventory(root))["projects/a"]["status"] == "OUTSIDE_ROOT"
