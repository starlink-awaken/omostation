"""Object transport fixtures: local Git only, explicit archive hash, no runtime actions."""

import hashlib
import importlib.util
import json
import subprocess
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/source_object_transport.py"
spec = importlib.util.spec_from_file_location("source_object_transport", SCRIPT)
assert spec and spec.loader
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def git(path, *args):
    return subprocess.check_output(
        ["git", "-C", str(path), *map(str, args)], text=True, stderr=subprocess.DEVNULL
    ).strip()


def commit(path, files):
    path.mkdir()
    git(path, "init", "--quiet", "--template=")
    git(path, "config", "user.name", "fixture")
    git(path, "config", "user.email", "fixture@example.invalid")
    for name, data in files.items():
        p = path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(data)
    git(path, "add", "--", *files)
    git(path, "commit", "-qm", "fixture")
    return git(path, "rev-parse", "HEAD")


@pytest.fixture
def fresh_bundle(tmp_path):
    child = tmp_path / "child"
    child_pin = commit(child, {"pyproject.toml": '[project]\nname="fixture"\nversion="1"\n'})
    lock = {"schema": "omo-release-source-lock/v1", "projects": {"projects/cockpit": child_pin}}
    origin = tmp_path / "root"
    root_pin = commit(
        origin,
        {
            ".gitignore": "projects/cockpit/\n",
            ".gitmodules": '[submodule "projects/cockpit"]\n path = projects/cockpit\n url = https://github.com/starlink-awaken/fixture.git\n',
            "scripts/release-source-lock.json": json.dumps(lock),
            "docs/project-registry.yaml": "fixture: true\n",
        },
    )

    def checkout(src, dest, pin, url):
        dest.mkdir()
        m.local_git("init", "--template=", cwd=dest)
        m.local_git("remote", "add", "origin", url, cwd=dest)
        m.local_git("fetch", "--depth=1", "--no-tags", src.as_uri(), pin, cwd=dest)
        m.local_git("checkout", "--detach", pin, cwd=dest)

    bundle = tmp_path / "bundle"
    bundle.mkdir()
    workspace = bundle / "workspace"
    checkout(origin, workspace, root_pin, m.mat.ROOT_URL)
    (workspace / "projects").mkdir()
    checkout(child, workspace / "projects/cockpit", child_pin, "https://github.com/starlink-awaken/fixture.git")
    raw = m.raw_json({"root": root_pin, "projects": lock["projects"]})
    (bundle / "review-pins.json").write_bytes(raw)
    ready = {
        "schema": "omo-source-materialization/v1",
        "state": "SOURCE_READY",
        "root_pin": root_pin,
        "manifest_sha256": hashlib.sha256(raw).hexdigest(),
        "runtime_verified": False,
        "worker_clone_ready": False,
        "production_release": False,
    }
    (bundle / "READY.json").write_text(json.dumps(ready))
    (bundle / "receipt.json").write_text(json.dumps({**ready, "scope": sorted(lock["projects"])}))
    return bundle, root_pin


def test_local_pack_restore_reuses_native_source_ready_receipt(tmp_path, fresh_bundle):
    bundle, pin = fresh_bundle
    archive = tmp_path / "objects.tar.gz"
    packed = m.pack(bundle, archive)
    assert packed["repositories"] == 2 and not packed["archived_links_config_hooks"]
    with tarfile.open(archive) as t:
        names = t.getnames()
        assert all(x.isfile() or x.isdir() for x in t.getmembers())
        assert not any("config" in x or "hooks" in x for x in names)
    dest = tmp_path / "restored"
    result = m.restore(archive, packed["archive_sha256"], pin, dest)
    assert (
        result["state"] == "SOURCE_READY"
        and result["transport_provenance"]["local_only"] is True
        and result["runtime_verified"] is False
    )
    assert json.loads((dest / "READY.json").read_text())["root_pin"] == pin
    assert git(dest / "workspace", "rev-parse", "HEAD") == pin
    assert not git(dest / "workspace/projects/cockpit", "status", "--porcelain")
    with pytest.raises(ValueError, match="DESTINATION_NOT_FRESH_CANONICAL"):
        m.restore(archive, packed["archive_sha256"], pin, dest)


def test_untrusted_digest_and_wrong_root_never_create_destination(tmp_path, fresh_bundle):
    bundle, pin = fresh_bundle
    archive = tmp_path / "objects.tar.gz"
    r = m.pack(bundle, archive)
    dest = tmp_path / "not-created"
    with pytest.raises(ValueError, match="ARCHIVE_DIGEST_MISMATCH"):
        m.restore(archive, "0" * 64, pin, dest)
    assert not dest.exists()
    with pytest.raises(ValueError, match="OBJECT_MANIFEST_ROOT_MISMATCH"):
        m.restore(archive, r["archive_sha256"], "a" * 40, dest)
    assert not dest.exists()


def test_extra_archive_member_and_symlink_are_rejected_before_checkout(tmp_path, fresh_bundle):
    bundle, pin = fresh_bundle
    archive = tmp_path / "objects.tar.gz"
    m.pack(bundle, archive)
    for kind in (tarfile.REGTYPE, tarfile.SYMTYPE):
        modified = tmp_path / f"changed-{kind.hex()}.tar.gz"
        with tarfile.open(archive) as old, tarfile.open(modified, "w:gz") as new:
            for item in old.getmembers():
                new.addfile(item, old.extractfile(item) if item.isfile() else None)
            item = tarfile.TarInfo("source-objects/unexpected")
            item.type = kind
            if kind == tarfile.SYMTYPE:
                item.linkname = "manifest.json"
            new.addfile(item)
        dest = tmp_path / f"dest-{kind.hex()}"
        with pytest.raises(ValueError, match="OBJECT_ARCHIVE_MEMBER_SET_MISMATCH|ARCHIVE_MEMBER_INVALID"):
            m.restore(modified, m.file_sha(modified), pin, dest)
        assert not dest.exists()


def test_source_local_config_not_archived_or_executed(tmp_path, fresh_bundle):
    bundle, _ = fresh_bundle
    git(bundle / "workspace/projects/cockpit", "config", "core.sshCommand", "not-a-real-command")
    archive = tmp_path / "unsafe-source.tar.gz"
    with pytest.raises(ValueError, match="SOURCE_GIT_CONFIG_UNREVIEWED"):
        m.pack(bundle, archive)
    assert not archive.exists()


def test_pack_payload_digest_mismatch_before_any_destination(tmp_path, fresh_bundle):
    import io

    bundle, pin = fresh_bundle
    archive = tmp_path / "objects.tar.gz"
    m.pack(bundle, archive)
    changed = tmp_path / "changed.tar.gz"
    did_change = False
    with tarfile.open(archive) as old, tarfile.open(changed, "w:gz") as new:
        for item in old.getmembers():
            if item.isfile():
                data = old.extractfile(item).read()
                if item.name.endswith(".pack") and not did_change:
                    data = bytes([data[0] ^ 1]) + data[1:]
                    did_change = True
                new.addfile(item, io.BytesIO(data))
            else:
                new.addfile(item)
    assert did_change
    dest = tmp_path / "not-created"
    with pytest.raises(ValueError, match="OBJECT_ARCHIVE_MEMBER_DIGEST_MISMATCH"):
        m.restore(changed, m.file_sha(changed), pin, dest)
    assert not dest.exists()
