"""Three-artifact wrapper tests; synthetic files only, no service/network."""

import hashlib
import importlib.util
import json
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("offline_release", ROOT / "scripts/verify_cockpit_offline_release.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def archive(path, entries):
    with zipfile.ZipFile(path, "w") as z:
        for name, raw in entries:
            info = zipfile.ZipInfo(name)
            info.external_attr = 0o100644 << 16
            z.writestr(info, raw)
    return path


@pytest.fixture
def inputs(tmp_path):
    src = tmp_path / "source.tar.gz"
    src.write_bytes(b"synthetic source object fixture")
    wheel = archive(
        tmp_path / "wheel.zip",
        [("wheelhouse-manifest.json", b"{}"), ("requirements-wheelhouse.txt", b""), ("test-1-py3-none-any.whl", b"w")],
    )
    ui = archive(tmp_path / "ui.zip", [("ui-static-manifest.json", b"{}"), ("dist/index.html", b"<html>")])
    return {
        "source_archive": src,
        "source_sha": sha(src),
        "root_pin": "a" * 40,
        "wheelhouse_archive": wheel,
        "wheelhouse_sha": sha(wheel),
        "ui_archive": ui,
        "ui_sha": sha(ui),
        "ui_manifest_sha": "b" * 64,
        "destination": tmp_path / "fresh",
    }


def test_native_authorities_called_exactly_once_after_reviewed_archive_preflight(inputs, monkeypatch):
    calls = []

    def restore(a, d, r, out):
        calls.append(("source", a, d, r))
        prefix = out / "workspace/scripts/release-dependencies"
        prefix.mkdir(parents=True)
        (prefix / "cockpit-manifest.json").write_text(
            json.dumps({"cold_wheelhouse_zip_sha256": inputs["wheelhouse_sha"]})
        )
        return {"state": "SOURCE_READY", "root_pin": r}

    def prepare(bundle, **kwargs):
        calls.append(("deps", bundle, kwargs))
        assert (kwargs["wheelhouse"] / "test-1-py3-none-any.whl").read_bytes() == b"w"
        assert (kwargs["ui_artifact"] / "dist/index.html").read_bytes() == b"<html>"
        assert kwargs["ui_manifest_sha256"] == "b" * 64 and kwargs["stage"] is False
        return {"root_pin": "a" * 40, "wheelhouse_verified": True, "ui_artifact_verified": True}

    monkeypatch.setattr(module.source, "restore", restore)
    monkeypatch.setattr(module.deps, "prepare", prepare)
    r = module.verify_release(**inputs)
    assert r["state"] == "ARTIFACTS_VERIFIED" and r["runtime_verified"] is False
    assert r["install_performed"] is False and len(calls) == 2
    with pytest.raises(ValueError, match="DESTINATION_NOT_FRESH_CANONICAL"):
        module.verify_release(**inputs)
    assert len(calls) == 2


def test_wrong_reviewed_zip_digest_before_destination_write(inputs, monkeypatch):
    monkeypatch.setattr(module.source, "restore", lambda *_: pytest.fail("must not restore"))
    inputs["ui_sha"] = "c" * 64
    with pytest.raises(ValueError, match="ARCHIVE_DIGEST_MISMATCH"):
        module.verify_release(**inputs)
    assert not inputs["destination"].exists()


@pytest.mark.parametrize(
    "entries,reason",
    [
        (
            [("ui-static-manifest.json", b"{}"), ("dist/index.html", b"x"), ("dist/INDEX.HTML", b"y")],
            "ZIP_MEMBER_ALIAS",
        ),
        (
            [("ui-static-manifest.json", b"{}"), ("dist/index.html", b"x"), ("other.txt", b"y")],
            "ZIP_MEMBER_OUTSIDE_ARTIFACT",
        ),
        ([("ui-static-manifest.json", b"{}")], "ZIP_ARTIFACT_MANIFEST_MISSING"),
    ],
)
def test_invalid_static_artifact_refuses_before_any_write(inputs, entries, reason, monkeypatch):
    archive(inputs["ui_archive"], entries)
    inputs["ui_sha"] = sha(inputs["ui_archive"])
    monkeypatch.setattr(module.source, "restore", lambda *_: pytest.fail("must not restore"))
    with pytest.raises(ValueError, match=reason):
        module.verify_release(**inputs)
    assert not inputs["destination"].exists()


def test_wheelhouse_archive_digest_must_match_committed_dependency_manifest(inputs, monkeypatch):
    def restore(_, __, r, out):
        prefix = out / "workspace/scripts/release-dependencies"
        prefix.mkdir(parents=True)
        (prefix / "cockpit-manifest.json").write_text(json.dumps({"cold_wheelhouse_zip_sha256": "c" * 64}))
        return {"state": "SOURCE_READY", "root_pin": r}

    monkeypatch.setattr(module.source, "restore", restore)
    monkeypatch.setattr(module.deps, "prepare", lambda *a, **k: pytest.fail("must not stage"))
    with pytest.raises(ValueError, match="WHEELHOUSE_ARCHIVE_RELEASE_BINDING_MISMATCH"):
        module.verify_release(**inputs, stage=True)
    assert not (inputs["destination"] / "wheelhouse").exists()
    assert not (inputs["destination"] / "ui").exists()
