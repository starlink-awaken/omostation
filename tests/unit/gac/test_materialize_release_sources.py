"""Hermetic source-bundle proof and native CLI boundaries; no external fetch or runtime."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
import materialize_release_sources as m

SPEC = importlib.util.spec_from_file_location("agent_clone_source_test", ROOT / "bin/gac/agent-clone.py")
assert SPEC and SPEC.loader
native = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(native)

PROFILE = ("projects/agora", "projects/cockpit", "projects/ecos", "projects/omo")
ALL = (*PROFILE, "projects/bus-foundation")


def git(path, *args):
    return subprocess.check_output(["git", "-C", str(path), *args], text=True).strip()


def commit(path):
    git(path, "add", ".")
    git(path, "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture")
    return git(path, "rev-parse", "HEAD")


def repo(path, files):
    path.mkdir()
    git(path, "init", "-q")
    for rel, data in files.items():
        f = path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(data)
    return commit(path)


def url(path):
    return "https://github.com/starlink-awaken/omostation-" + path.rsplit("/", 1)[-1] + ".git"


@pytest.fixture
def sources(tmp_path, monkeypatch):
    pool = tmp_path / "pool"
    pool.mkdir()
    originals = {}
    pins = {}
    for rel in ALL:
        p = pool / rel.rsplit("/", 1)[-1]
        contents = {"README.md": rel}
        if rel == "projects/omo":
            contents["pyproject.toml"] = '[tool.uv.sources]\nbus={path="../bus-foundation"}\n'
        pins[rel] = repo(p, contents)
        originals[url(rel)] = p
    r = pool / "root"
    rootpin = repo(
        r,
        {
            ".gitignore": "".join(rel + "/\n" for rel in ALL),
            ".gitmodules": "".join(f'[submodule "{rel}"]\npath={rel}\nurl={url(rel)}\n' for rel in ALL),
            # A fetched verifier must never be executed. The invoking checkout's
            # actual validator runs instead, over data from this fixture root.
            "scripts/verify_release_sources.py": "raise SystemExit('fetched verifier must not run')\n",
        },
    )
    originals[m.ROOT_URL] = r

    def checkout_local(path, authority, pin):
        subprocess.run(["git", "clone", "-q", "--no-local", str(originals[authority]), str(path)], check=True)
        git(path, "remote", "set-url", "origin", authority)
        git(path, "checkout", "-q", "--detach", pin)

    monkeypatch.setattr(m, "checkout_exact", checkout_local)
    dest = tmp_path / "bundle"
    return dest, {"root": rootpin, "projects": pins}, r


def raw(pins):
    return json.dumps(pins).encode()


def test_actual_local_git_closure_and_trusted_verifier(sources):
    dest, pins, _ = sources
    result = m.materialize(dest, raw(pins), list(PROFILE))
    assert result["state"] == "SOURCE_READY"
    assert result["runtime_verified"] is False
    assert result["worker_clone_ready"] is False
    assert result["production_release"] is False
    assert set(result["verification"]["declared_path_closure"]) == set(ALL)
    assert len(result["repos"]) == 5
    marker = json.loads((dest / "READY.json").read_text())
    assert marker["worker_clone_ready"] is False and marker["runtime_verified"] is False
    # No clone identity or readiness claim created.
    assert not (dest / "workspace" / ".omo-agent-clone.json").exists()
    assert (dest / "receipt.json").is_file()
    assert git(dest / "workspace", "rev-parse", "HEAD") == pins["root"]


def test_missing_transitive_pin_fails_closed(sources):
    dest, pins, _ = sources
    pins["projects"].pop("projects/bus-foundation")
    with pytest.raises(m.BundleError, match="SOURCE_CLOSURE_INCOMPLETE"):
        m.materialize(dest, raw(pins), list(PROFILE))
    assert not (dest / "READY.json").exists()
    assert json.loads((dest / "failure.json").read_text())["state"] == "INCOMPLETE"


def test_missing_profile_pin_precedes_any_destination_write(sources):
    dest, pins, _ = sources
    pins["projects"].pop("projects/ecos")
    with pytest.raises(m.BundleError, match="REQUIRED_PIN_MISSING"):
        m.materialize(dest, raw(pins), list(PROFILE))
    assert not dest.exists()


def test_legacy_gitlink_not_shadowed(sources):
    dest, pins, root = sources
    git(root, "update-index", "--add", "--cacheinfo", "160000," + pins["projects"]["projects/omo"] + ",projects/omo")
    git(root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "gitlink")
    pins["root"] = git(root, "rev-parse", "HEAD")
    with pytest.raises(m.BundleError, match="LEGACY_GITLINK"):
        m.materialize(dest, raw(pins), list(PROFILE))
    assert not (dest / "READY.json").exists()


def test_existing_destination_untouched(sources):
    dest, pins, _ = sources
    dest.mkdir()
    (dest / "sentinel").write_text("keep")
    with pytest.raises(FileExistsError):
        m.materialize(dest, raw(pins), list(PROFILE))
    assert sorted(p.name for p in dest.iterdir()) == ["sentinel"]
    assert (dest / "sentinel").read_text() == "keep"


def test_symlink_destination_refused(sources):
    dest, pins, _ = sources
    target = dest.parent / "target"
    dest.symlink_to(target, target_is_directory=True)
    with pytest.raises(m.BundleError, match="DESTINATION_NOT_CANONICAL"):
        m.materialize(dest, raw(pins), list(PROFILE))
    assert not target.exists()


def test_invalid_or_duplicate_pins_rejected():
    pin = "a" * 40
    bad = [
        ('{"root":"' + pin + '","root":"' + pin + '","projects":{}}').encode(),
        raw({"root": pin, "projects": {"projects/../escape": pin}}),
        raw({"root": "main", "projects": {"projects/omo": pin}}),
        raw({"root": pin, "projects": {"projects/omo": "latest"}}),
        raw({"root": pin, "projects": {"projects/omo": pin, "projects/omo/nested": pin}}),
    ]
    for data in bad:
        with pytest.raises(m.BundleError):
            m.validate_pins(data)


def test_unauthorized_declaration_rejected(sources):
    dest, pins, root = sources
    p = root / ".gitmodules"
    p.write_text(
        p.read_text().replace(url("projects/omo"), "https://github.com.example.invalid/starlink-awaken/omo.git")
    )
    pins["root"] = commit(root)
    with pytest.raises(m.BundleError, match="AUTHORITY_NOT_ALLOWED"):
        m.materialize(dest, raw(pins), list(PROFILE))
    assert not (dest / "READY.json").exists()


def test_truncated_or_spoofed_proof_rejected(sources, monkeypatch):
    dest, pins, _ = sources
    run = m.subprocess.run

    def spoof(cmd, *args, **kwargs):
        if len(cmd) > 2 and str(cmd[2]).endswith("verify_release_sources.py"):
            return subprocess.CompletedProcess(cmd, 0, '{"source_pin_check":"MATCH_SELECTED_SCOPE"}', "")
        return run(cmd, *args, **kwargs)

    monkeypatch.setattr(m.subprocess, "run", spoof)
    with pytest.raises(m.BundleError, match="VERIFIER_INCOMPLETE_PROOF"):
        m.materialize(dest, raw(pins), list(PROFILE))
    assert not (dest / "READY.json").exists()


def test_atomic_receipt_never_overwrites(tmp_path):
    path = tmp_path / "receipt.json"
    m.write_exclusive(path, {"first": 1})
    with pytest.raises(FileExistsError):
        m.write_exclusive(path, {"second": 2})
    assert json.loads(path.read_text()) == {"first": 1}


def test_native_cli_profile_sets_and_no_worker_identity(monkeypatch):
    calls = []

    def mock_run(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(
            cmd,
            0,
            json.dumps(
                {
                    "state": "SOURCE_READY",
                    "repos": 11,
                    "manifest_sha256": "a" * 64,
                    "runtime_verified": False,
                    "worker_clone_ready": False,
                    "production_release": False,
                }
            ),
            "",
        )

    monkeypatch.setattr(native.subprocess, "run", mock_run)
    for profile, expected in [
        ("governance", set(PROFILE)),
        ("governance-aetherforge", set(PROFILE) | {"projects/aetherforge"}),
    ]:
        args = native.build_parser().parse_args(
            ["source-bundle", "--profile", profile, "--pins", "pins.json", "--destination", "new"]
        )
        r = args.func(args)
        cmd = calls[-1]
        required = {cmd[i + 1] for i, x in enumerate(cmd) if x == "--require"}
        assert required == expected
        assert r["ok"] and r["worker_clone_ready"] is False and r["runtime_verified"] is False
        assert "ready" not in r and "canonical_root" not in r


def test_native_source_bundle_invalid_proof_and_legacy_profile(monkeypatch):
    def mock_run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 0, '{"state":"SOURCE_READY","ready":true}', "")

    monkeypatch.setattr(native.subprocess, "run", mock_run)
    args = native.build_parser().parse_args(
        ["source-bundle", "--profile", "governance", "--pins", "pins.json", "--destination", "new"]
    )
    with pytest.raises(native.ToolError) as err:
        args.func(args)
    assert err.value.reason == "source_bundle_invalid_receipt"
    with pytest.raises(native.ToolError) as legacy:
        native.resolve_submodule_profile("governance", {})
    assert legacy.value.reason == "profile_gitlink_missing"


def test_actual_native_cli_missing_required_pin_before_io(tmp_path):
    pins = tmp_path / "pins.json"
    pins.write_bytes(raw({"root": "a" * 40, "projects": {"projects/omo": "b" * 40}}))
    dest = tmp_path / "bundle"
    p = subprocess.run(
        [
            sys.executable,
            str(ROOT / "bin/gac/agent-clone.py"),
            "source-bundle",
            "--profile",
            "governance",
            "--pins",
            str(pins),
            "--destination",
            str(dest),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    result = json.loads(p.stdout)
    assert p.returncode != 0 and result["ok"] is False
    assert result["reason"] == "source_bundle_incomplete"
    assert not dest.exists()


def test_worker_guard_does_not_accept_source_only_marker(tmp_path, monkeypatch):
    dest = tmp_path / "bundle"
    work = dest / "workspace"
    work.mkdir(parents=True)
    (dest / "READY.json").write_text(
        json.dumps(
            {
                "state": "SOURCE_READY",
                "worker_clone_ready": False,
                "runtime_verified": False,
            }
        )
    )
    monkeypatch.setenv("AGENT_ID", "source-proof")
    args = native.build_parser().parse_args(
        [
            "guard",
            "--workspace",
            str(work),
            "--integration-root",
            str(tmp_path / "integration"),
            "--require-clone",
        ]
    )
    with pytest.raises(native.ToolError) as err:
        args.func(args)
    assert err.value.reason == "clone_identity_required"
