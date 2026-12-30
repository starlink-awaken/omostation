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


# Existing linked agent worktree composition: actual local Git and verifier,
# no external network, fetched executable, or worker/PASW authority.
def linked_worktree(sources, tmp_path, *, branch="agent/fixture/t407"):
    _, pins, original = sources
    git(original, "remote", "add", "origin", m.ROOT_URL)
    wt = tmp_path / "linked"
    git(original, "worktree", "add", "-q", "-b", branch, str(wt), pins["root"])
    return wt


def test_attach_existing_linked_worktree_without_recloning_root(sources, tmp_path, monkeypatch):
    dest, pins, _ = sources
    wt = linked_worktree(sources, tmp_path)
    original = m.checkout_exact
    called = []

    def spy(path, authority, pin):
        called.append((path, authority, pin))
        assert authority != m.ROOT_URL
        original(path, authority, pin)

    monkeypatch.setattr(m, "checkout_exact", spy)
    head = git(wt, "rev-parse", "HEAD")
    branch = git(wt, "symbolic-ref", "HEAD")
    result = m.materialize(dest, raw(pins), list(PROFILE), worktree=wt)
    assert result["state"] == "SOURCE_READY"
    assert result["layout"] == "DETACHED_WORKTREE"
    assert not result["pasw_verified"] and not result["worker_clone_ready"] and not result["runtime_verified"]
    assert result["worktree_root"] == str(wt)
    assert len(called) == len(ALL)
    assert git(wt, "rev-parse", "HEAD") == head == pins["root"]
    assert git(wt, "symbolic-ref", "HEAD") == branch
    assert git(wt, "status", "--porcelain") == ""
    assert not (dest / "workspace").exists()
    assert not (wt / ".omo-agent-clone.json").exists()
    marker = json.loads((dest / "READY.json").read_text())
    assert marker["layout"] == "DETACHED_WORKTREE" and marker["pasw_verified"] is False
    assert marker["worktree_root"] == str(wt)
    assert marker["root_pin"] == pins["root"]
    assert result["verification"]["required_source_path_gaps"] == []
    for rel, sha in pins["projects"].items():
        assert git(wt / rel, "rev-parse", "HEAD") == sha
    before = (dest / "receipt.json").read_bytes()
    with pytest.raises((FileExistsError, m.BundleError)):
        m.materialize(dest, raw(pins), list(PROFILE), worktree=wt)
    assert (dest / "receipt.json").read_bytes() == before
    with pytest.raises(m.BundleError, match="PROJECT_DESTINATION_COLLISION"):
        m.materialize(tmp_path / "second-receipt", raw(pins), list(PROFILE), worktree=wt)
    assert len(called) == len(ALL)


@pytest.mark.parametrize(
    "failure", ["dirty", "wrong_branch", "wrong_pin", "wrong_origin", "ordinary_clone", "inside_receipt"]
)
def test_attach_refuses_invalid_root_before_receipt_or_project_creation(sources, tmp_path, failure, monkeypatch):
    dest, pins, original = sources
    if failure == "ordinary_clone":
        wt = original
        git(wt, "remote", "add", "origin", m.ROOT_URL)
    else:
        wt = linked_worktree(
            sources, tmp_path, branch="fixture-not-agent" if failure == "wrong_branch" else "agent/fixture/t407"
        )
    if failure == "dirty":
        (wt / "unexpected.txt").write_text("keep")
    elif failure == "wrong_pin":
        pins["root"] = "a" * 40
    elif failure == "wrong_origin":
        git(wt, "remote", "set-url", "origin", "https://github.com/starlink-awaken/another.git")
    elif failure == "inside_receipt":
        dest = wt / "receipt"
    monkeypatch.setattr(m, "checkout_exact", lambda *a: pytest.fail("must not clone"))
    with pytest.raises(m.BundleError):
        m.materialize(dest, raw(pins), list(PROFILE), worktree=wt)
    assert not dest.exists()
    assert not (wt / "projects/omo").exists()
    if failure == "dirty":
        assert (wt / "unexpected.txt").read_text() == "keep"


@pytest.mark.parametrize("collision", ["file", "ancestor_symlink", "existing_child", "missing_pin"])
def test_attach_preflight_all_destinations_before_clone(sources, tmp_path, collision, monkeypatch):
    dest, pins, _ = sources
    wt = linked_worktree(sources, tmp_path)
    if collision == "ancestor_symlink":
        elsewhere = tmp_path / "outside"
        elsewhere.mkdir()
        (wt / "projects").symlink_to(elsewhere, target_is_directory=True)
        # Ignored path ancestor may appear as untracked; either fails before mutation.
    elif collision == "missing_pin":
        pins["projects"].pop("projects/bus-foundation")
    else:
        path = wt / "projects/omo"
        path.parent.mkdir()
        if collision == "file":
            path.write_text("never clobber")
        else:
            path.mkdir()
            (path / "sentinel").write_text("never clobber")
    monkeypatch.setattr(m, "checkout_exact", lambda *a: pytest.fail("preflight must reject before any clone"))
    with pytest.raises(m.BundleError):
        m.materialize(dest, raw(pins), list(PROFILE), worktree=wt)
    assert not (dest / "READY.json").exists()
    assert not (wt / "projects/agora").exists()
    if collision == "existing_child":
        assert (wt / "projects/omo/sentinel").read_text() == "never clobber"


def test_existing_worktree_rejects_native_gitlink(sources, tmp_path, monkeypatch):
    dest, pins, root = sources
    git(root, "update-index", "--add", "--cacheinfo", "160000," + pins["projects"]["projects/omo"] + ",projects/omo")
    git(root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "gitlink")
    pins["root"] = git(root, "rev-parse", "HEAD")
    wt = linked_worktree(sources, tmp_path)
    monkeypatch.setattr(m, "checkout_exact", lambda *a: pytest.fail("legacy gitlink"))
    with pytest.raises(m.BundleError, match="LEGACY_GITLINK"):
        m.materialize(dest, raw(pins), list(PROFILE), worktree=wt)
    assert not (dest / "READY.json").exists()


def test_partial_attach_is_not_ready_and_reentry_never_clobbers(sources, tmp_path, monkeypatch):
    dest, pins, _ = sources
    wt = linked_worktree(sources, tmp_path)
    original = m.checkout_exact
    calls = []

    def interrupt(path, authority, pin):
        calls.append(path)
        if path.name == "cockpit":
            raise m.BundleError("FIXTURE_INTERRUPTED")
        original(path, authority, pin)

    monkeypatch.setattr(m, "checkout_exact", interrupt)
    with pytest.raises(m.BundleError, match="FIXTURE_INTERRUPTED"):
        m.materialize(dest, raw(pins), list(PROFILE), worktree=wt)
    assert not (dest / "READY.json").exists()
    assert json.loads((dest / "failure.json").read_text())["state"] == "INCOMPLETE"
    old = git(wt / "projects/agora", "rev-parse", "HEAD")
    with pytest.raises(m.BundleError, match="PROJECT_DESTINATION_COLLISION"):
        m.materialize(tmp_path / "new-receipt", raw(pins), list(PROFILE), worktree=wt)
    assert git(wt / "projects/agora", "rev-parse", "HEAD") == old
    assert len(calls) == 3


def test_existing_worktree_busy_lock_rejects_before_clone(sources, tmp_path, monkeypatch):
    dest, pins, _ = sources
    wt = linked_worktree(sources, tmp_path)
    gitdir = m.validate_existing_worktree(wt, pins["root"], dest)
    monkeypatch.setattr(m, "checkout_exact", lambda *a: pytest.fail("busy worktree"))
    with m.composition_lock(gitdir):
        with pytest.raises(m.BundleError, match="WORKTREE_COMPOSITION_BUSY"):
            m.materialize(dest, raw(pins), list(PROFILE), worktree=wt)
    assert not dest.exists()


def test_native_worktree_cli_does_not_promote_pasw(monkeypatch, tmp_path):
    calls = []
    worktree = tmp_path / "agent"

    def mock_run(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(
            cmd,
            0,
            json.dumps(
                {
                    "state": "SOURCE_READY",
                    "repos": 16,
                    "manifest_sha256": "a" * 64,
                    "layout": "DETACHED_WORKTREE",
                    "worktree_root": str(worktree),
                    "pasw_verified": False,
                    "runtime_verified": False,
                    "worker_clone_ready": False,
                    "production_release": False,
                }
            ),
            "",
        )

    monkeypatch.setattr(native.subprocess, "run", mock_run)
    args = native.build_parser().parse_args(
        [
            "source-bundle",
            "--profile",
            "governance",
            "--pins",
            "pins.json",
            "--worktree",
            str(worktree),
            "--destination",
            "external-receipt",
        ]
    )
    result = args.func(args)
    assert f"--worktree={worktree}" in calls[-1]
    assert result["state"] == "SOURCE_READY" and result["pasw_verified"] is False
    assert result["worker_clone_ready"] is False and "canonical_root" not in result


def lock_root(sources):
    dest, pins, root = sources
    git(root, "remote", "add", "origin", m.ROOT_URL)
    lock = root / m.LOCK_PATH
    lock.write_bytes(raw({"schema": m.LOCK_SCHEMA, "projects": pins["projects"]}))
    return dest, pins, root, lock


def test_committed_lock_binds_exact_root_and_existing_verifier(sources):
    dest, pins, root, lock = lock_root(sources)
    sha = commit(root)
    bound, report = m.resolve_release_lock(root)
    assert json.loads(bound) == {"root": sha, "projects": pins["projects"]}
    assert report["state"] == "PIN_INPUTS_READY" and report["declared_count"] == len(ALL)
    assert report["source_verification"] == "NOT_MEASURED"
    assert report["runtime_verified"] is report["worker_clone_ready"] is report["production_release"] is False
    assert git(root, "status", "--porcelain") == ""
    assert m.resolve_release_lock(root) == (bound, report)
    # Root-only changes bind a new manifest, never self-reference the lock.
    (root / "README.md").write_text("new root")
    new_sha = commit(root)
    updated, updated_report = m.resolve_release_lock(root)
    assert json.loads(updated)["root"] == new_sha != sha
    assert updated_report["manifest_sha256"] != report["manifest_sha256"]
    assert updated_report["lock_sha256"] == report["lock_sha256"]
    # Exact composition uses the same bytes and independent closure judge.
    receipt = m.materialize(dest, updated, list(PROFILE))
    assert receipt["state"] == "SOURCE_READY"
    assert updated_report["manifest_sha256"] == receipt["manifest_sha256"]
    assert len(receipt["repos"]) == len(ALL)
    assert lock.read_bytes() == raw({"schema": m.LOCK_SCHEMA, "projects": pins["projects"]})


@pytest.mark.parametrize("defect,reason", [
    ("missing", "FULL_WORKTREE_PINS_REQUIRED"),
    ("extra", "FULL_WORKTREE_PINS_REQUIRED"),
    ("branch", "PIN_INVALID"),
    ("root_self", "RELEASE_LOCK_SHAPE"),
    ("duplicate", "PIN_MANIFEST_DUPLICATE_KEY"),
    ("schema", "RELEASE_LOCK_SHAPE"),
    ("origin", "AUTHORITY_NOT_ALLOWED"),
])
def test_lock_fail_closed_on_committed_bad_inputs(sources, defect, reason):
    dest, pins, root, lock = lock_root(sources)
    data = {"schema": m.LOCK_SCHEMA, "projects": dict(pins["projects"])}
    if defect == "missing":
        data["projects"].pop(ALL[-1])
    elif defect == "extra":
        data["projects"]["projects/not-declared"] = "b" * 40
    elif defect == "branch":
        data["projects"][ALL[0]] = "main"
    elif defect == "root_self":
        data["root"] = pins["root"]
    elif defect == "schema":
        data["schema"] = "unknown"
    elif defect == "origin":
        modules = root / ".gitmodules"
        modules.write_text(modules.read_text().replace(url(ALL[0]), "https://example.invalid/other.git"))
    lock.write_bytes(raw(data) if defect != "duplicate" else b'{"schema":"omo-release-source-lock/v1","projects":{},"projects":{}}')
    commit(root)
    with pytest.raises(m.BundleError, match=reason):
        m.resolve_release_lock(root)
    assert not dest.exists()


def test_lock_root_dirty_or_hidden_change_and_wrong_origin(sources):
    _, _, root, lock = lock_root(sources)
    commit(root)
    original = lock.read_bytes()
    lock.write_bytes(original + b" ")
    with pytest.raises(m.BundleError, match="LOCK_ROOT_DIRTY"):
        m.resolve_release_lock(root)
    git(root, "update-index", "--assume-unchanged", m.LOCK_PATH)
    with pytest.raises(m.BundleError, match="RELEASE_LOCK_NOT_COMMITTED"):
        m.resolve_release_lock(root)
    lock.write_bytes(original)
    git(root, "update-index", "--no-assume-unchanged", m.LOCK_PATH)
    git(root, "remote", "set-url", "origin", "https://example.invalid/omostation.git")
    with pytest.raises(m.BundleError, match="LOCK_ROOT_AUTHORITY_MISMATCH"):
        m.resolve_release_lock(root)


def test_lock_legacy_gitlink_rejected_without_checkout(sources):
    _, pins, root, _ = lock_root(sources)
    commit(root)
    git(root, "update-index", "--add", "--cacheinfo", f"160000,{pins['projects'][ALL[0]]},{ALL[0]}")
    git(root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "legacy gitlink")
    # A real Gitlink can exist in the index with no child checkout.
    (root / ALL[0]).mkdir(parents=True)
    with pytest.raises(m.BundleError, match="LEGACY_GITLINK_PROFILE_REQUIRES_NATIVE_CONTRACT"):
        m.resolve_release_lock(root)


def test_native_release_lock_option_is_explicit_and_exclusive(monkeypatch):
    calls = []

    def mock_run(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, json.dumps({
            "state": "SOURCE_READY", "repos": 16, "manifest_sha256": "a" * 64,
            "runtime_verified": False, "worker_clone_ready": False, "production_release": False,
        }), "")

    monkeypatch.setattr(native.subprocess, "run", mock_run)
    args = ["source-bundle", "--profile", "governance", "--release-lock", "--destination", "new"]
    parsed = native.build_parser().parse_args(args)
    assert parsed.func(parsed)["state"] == "SOURCE_READY"
    assert "--release-lock" in calls[-1]
    assert not any(x.startswith("--pins") for x in calls[-1])
    with pytest.raises(SystemExit):
        native.build_parser().parse_args(args + ["--pins", "other.json"])


def test_lock_preflight_cli_is_read_only(sources, monkeypatch, capsys):
    dest, _, root, _ = lock_root(sources)
    sha = commit(root)
    monkeypatch.setattr(m, "__file__", str(root / "scripts/materialize_release_sources.py"))
    monkeypatch.setattr(sys, "argv", ["materialize_release_sources.py", "--lock-preflight"])
    assert m.main() == 0
    proof = json.loads(capsys.readouterr().out)
    assert proof["root_pin"] == sha and proof["source_verification"] == "NOT_MEASURED"
    assert not dest.exists()
    assert git(root, "status", "--porcelain") == ""
    monkeypatch.setattr(sys, "argv", ["materialize_release_sources.py", "--lock-preflight", "--destination", str(dest)])
    with pytest.raises(SystemExit):
        m.main()
    assert not dest.exists()


def resolved_test_release(sources, monkeypatch):
    dest, _, root, _ = lock_root(sources)
    sha = commit(root)
    manifest, preflight = m.resolve_release_lock(root)
    monkeypatch.setattr(m, "resolve_release_lock", lambda _: (manifest, preflight))
    return dest, sha, manifest, preflight


def test_release_lock_default_full_scope(sources, monkeypatch, capsys):
    dest, sha, _, _ = resolved_test_release(sources, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["materializer", "--release-lock", "--destination", str(dest)])
    assert m.main() == 0
    assert json.loads(capsys.readouterr().out)["state"] == "SOURCE_READY"
    receipt = json.loads((dest / "receipt.json").read_bytes())
    assert receipt["scope"] == sorted(ALL)
    assert sorted(receipt["verification"]["declared_path_closure"]) == sorted(ALL)
    assert receipt["root_pin"] == sha
    assert receipt["runtime_verified"] is False
    monkeypatch.setattr(sys, "argv", ["materializer", "--pins", "manual.json", "--destination", "other"])
    with pytest.raises(SystemExit):
        m.main()


def test_ci_full_closure_actual_git_and_run_bound_digests(sources, monkeypatch, capsys):
    import hashlib

    dest, sha, raw_manifest, preflight = resolved_test_release(sources, monkeypatch)
    monkeypatch.setenv("EXPECTED_ROOT_SHA", sha)
    monkeypatch.setenv("GITHUB_RUN_ID", "123")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    monkeypatch.setattr(sys, "argv", ["materializer", "--ci-closure", "--destination", str(dest)])
    assert m.main() == 0
    proof = json.loads(capsys.readouterr().out)
    assert proof == json.loads((dest / "ci-proof.json").read_bytes())
    assert proof["state"] == "SOURCE_READY" and proof["scope"] == "ALL_DECLARED_SOURCE_REPOS"
    assert proof["run_id"] == "123" and proof["run_attempt"] == "2"
    assert proof["root_pin"] == sha and proof["declared_count"] == len(ALL)
    assert proof["source_verification"] == "MATCH_SELECTED_SCOPE"
    assert proof["runtime_verified"] is proof["worker_clone_ready"] is proof["production_release"] is False
    assert proof["manifest_sha256"] == hashlib.sha256(raw_manifest).hexdigest()
    assert json.loads((dest / "ci-preflight.json").read_bytes()) == preflight
    assert preflight["source_verification"] == "NOT_MEASURED"
    independent = json.loads((dest / "ci-readback.json").read_bytes())
    assert independent["root"]["observed_sha"] == sha
    assert sorted(independent["required"]) == sorted(ALL)
    assert all(row["status"] == "PIN_MATCH" and row["dirty"] is False for row in independent["projects"])
    for filename, field in [
        ("receipt.json", "receipt_sha256"), ("READY.json", "ready_sha256"),
        ("ci-preflight.json", "preflight_sha256"), ("ci-readback.json", "readback_sha256"),
    ]:
        assert hashlib.sha256((dest / filename).read_bytes()).hexdigest() == proof[field]
    original = (dest / "ci-proof.json").read_bytes()
    assert m.main() == 2
    failed = json.loads(capsys.readouterr().out)
    assert failed["state"] == failed["source_verification"] == "INCOMPLETE"
    assert (dest / "ci-proof.json").read_bytes() == original


@pytest.mark.parametrize("bad", ["root", "run", "attempt"])
def test_ci_wrong_context_fails_before_io(sources, monkeypatch, capsys, bad):
    dest, sha, _, _ = resolved_test_release(sources, monkeypatch)
    monkeypatch.setenv("EXPECTED_ROOT_SHA", "a" * 40 if bad == "root" else sha)
    monkeypatch.setenv("GITHUB_RUN_ID", "" if bad == "run" else "123")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "0" if bad == "attempt" else "1")
    monkeypatch.setattr(sys, "argv", ["materializer", "--ci-closure", "--destination", str(dest)])
    assert m.main() == 2
    result = json.loads(capsys.readouterr().out)
    assert result["reason"] == "CI_SOURCE_CONTEXT_MISMATCH"
    assert result["source_verification"] == "NOT_MEASURED"
    assert not dest.exists()


@pytest.mark.parametrize("bad", ["scope", "marker", "duplicate", "dirty"])
def test_ci_binding_rejects_partial_or_tampered_receipt_and_real_drift(sources, monkeypatch, bad):
    dest, sha, manifest, preflight = resolved_test_release(sources, monkeypatch)
    m.materialize(dest, manifest, sorted(ALL))
    filename = "READY.json" if bad == "marker" else "receipt.json"
    data = json.loads((dest / filename).read_bytes())
    if bad == "scope":
        data["scope"].pop()
    elif bad == "marker":
        data["root_pin"] = "a" * 40
    elif bad == "duplicate":
        data["repos"][-1] = data["repos"][0]
    else:
        (dest / "workspace" / ALL[0] / "README.md").write_text("real tracked child drift")
    if bad != "dirty":
        (dest / filename).write_bytes(raw(data))
    with pytest.raises(m.BundleError, match="CI_SOURCE_SCOPE_INCOMPLETE|CI_SOURCE_RECEIPT_MISMATCH|CI_SOURCE_READBACK_FAILED"):
        m.bind_ci_source_proof(dest, preflight, sha, "123", "1")
    assert not (dest / "ci-proof.json").exists()


def test_ci_wiring_full_gate_is_required_and_artifact_has_only_evidence():
    import yaml

    workflow = yaml.safe_load((ROOT / ".github/workflows/governance-check.yml").read_text())
    steps = workflow["jobs"]["governance-verify"]["steps"]
    gate = next(s for s in steps if s.get("id") == "locked-source")
    assert not gate.get("continue-on-error", False) and "if" not in gate
    assert gate["timeout-minutes"] <= 8
    assert "mktemp -d" in gate["run"] and "--ci-closure --destination" in gate["run"]
    assert "pull_request.head.sha" in gate["env"]["EXPECTED_ROOT_SHA"]
    artifact = next(s for s in steps if s.get("name") == "Upload full source-only closure evidence")["with"]
    paths = artifact["path"].splitlines()
    assert {p.rsplit("/", 1)[-1] for p in paths} == {
        "ci-proof.json", "ci-preflight.json", "ci-readback.json", "review-pins.json", "receipt.json", "READY.json"
    }
    assert all("*" not in p and "/workspace/" not in p for p in paths)
    assert artifact["if-no-files-found"] == "error"
