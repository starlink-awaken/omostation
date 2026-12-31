"""Read-only provenance and exclusive lock staging; no install or network."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("prepare_release_dependencies", ROOT / "scripts/prepare_cockpit_release_dependencies.py")
assert spec and spec.loader
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    b = tmp_path / "bundle"
    w = b / "workspace"
    (w / "projects/cockpit").mkdir(parents=True)
    (w / "projects/cockpit/pyproject.toml").write_text("[project]\nname='cockpit'\n")
    directory = w / "scripts/release-dependencies"
    directory.mkdir(parents=True)
    projects = {"projects/cockpit": "a" * 40}
    pins = {"root": "b" * 40, "projects": projects}
    raw = json.dumps(pins).encode()
    (b / "review-pins.json").write_bytes(raw)
    ready = {"schema": "omo-source-materialization/v1", "state": "SOURCE_READY",
             "root_pin": pins["root"], "manifest_sha256": _sha(raw)}
    (b / "READY.json").write_text(json.dumps(ready))
    (b / "receipt.json").write_text(json.dumps({**ready, "scope": list(projects)}))
    lock = b'version=1\n[[package]]\nname="cockpit"\nversion="1"\nsource={editable="."}\n'
    registry = b'[[package]]\nname="example"\nversion="1"\nsource={registry="https://pypi.org/simple"}\nwheels=[{hash="sha256:' + b'c'*64 + b'"}]\n'
    lock += registry
    source_lock = json.dumps({"projects": projects}).encode()
    (w / "scripts/release-source-lock.json").write_bytes(source_lock)
    req = b"example==1 --hash=sha256:" + b"c"*64
    (directory / "cockpit.uv.lock").write_bytes(lock)
    (directory / "cockpit-requirements.txt").write_bytes(req)
    manifest = {"schema": "omostation-cockpit-dependency-candidate/v1",
                "source_lock_sha256": _sha(source_lock), "source_projects": projects,
                "universal_lock_sha256": _sha(lock), "requirements_export_sha256": _sha(req),
                "package_count": 2, "registry_package_records": 1,
                "local_sources": [{"name": "cockpit", "path": "projects/cockpit", "owner": "projects/cockpit",
                                   "owner_sha": projects["projects/cockpit"]}]}
    (directory / "cockpit-manifest.json").write_text(json.dumps(manifest))
    monkeypatch.setattr(prepare.verifier, "inventory", lambda *a, **k: {
        "source_pin_check": "MATCH_SELECTED_SCOPE", "declared_projects": 1,
        "projects": [{"path": "projects/cockpit", "status": "PIN_MATCH"}],
        "required_source_path_gaps": []})
    monkeypatch.setattr(prepare.verifier, "git", lambda *a, **k: (0, ""))
    return b


def test_dry_check_stage_idempotent_no_clobber(bundle):
    target = bundle / "workspace/projects/cockpit/uv.lock"
    assert prepare.prepare(bundle)["state"] == "LOCK_VALIDATED"
    assert not target.exists()
    result = prepare.prepare(bundle, stage=True)
    assert result["state"] == "LOCK_STAGED" and result["install_performed"] is False
    data = target.read_bytes()
    assert prepare.prepare(bundle, stage=True)["state"] == "LOCK_STAGED"
    assert target.read_bytes() == data
    target.write_text("operator's different lock")
    with pytest.raises(prepare.DependencyError, match="LOCK_TARGET_COLLISION"):
        prepare.prepare(bundle, stage=True)
    assert target.read_text() == "operator's different lock"


@pytest.mark.parametrize("which", ["READY.json", "receipt.json", "review-pins.json"])
def test_receipt_mismatch_is_blocked_without_writes(bundle, which):
    (bundle / which).write_text("{}")
    with pytest.raises(prepare.DependencyError):
        prepare.prepare(bundle, stage=True)
    assert not (bundle / "workspace/projects/cockpit/uv.lock").exists()


def test_source_unverified_and_changed_lock_blocked(bundle, monkeypatch):
    monkeypatch.setattr(prepare.verifier, "inventory", lambda *a, **k: {"source_pin_check": "INCOMPLETE"})
    with pytest.raises(prepare.DependencyError, match="SOURCE_CLOSURE_UNVERIFIED"):
        prepare.prepare(bundle, stage=True)


def test_dependency_bytes_mismatch_blocked(bundle):
    f = bundle / "workspace/scripts/release-dependencies/cockpit.uv.lock"
    f.write_bytes(f.read_bytes() + b"\n")
    with pytest.raises(prepare.DependencyError, match="DEPENDENCY_LOCK_DIGEST_MISMATCH"):
        prepare.prepare(bundle, stage=True)


def test_target_link_and_tracked_file_never_overwritten(bundle, monkeypatch):
    target = bundle / "workspace/projects/cockpit/uv.lock"
    outside = bundle.parent / "outside.lock"
    outside.write_text("untouched")
    target.symlink_to(outside)
    with pytest.raises(prepare.DependencyError, match="LOCK_TARGET_NOT_CANONICAL"):
        prepare.prepare(bundle, stage=True)
    assert outside.read_text() == "untouched"
    target.unlink()
    monkeypatch.setattr(prepare.verifier, "git", lambda *a, **k: (0, "uv.lock"))
    with pytest.raises(prepare.DependencyError, match="LOCK_TARGET_TRACKED_OR_UNVERIFIED"):
        prepare.prepare(bundle, stage=True)
    assert not target.exists()


def test_unreviewed_registry_rejected_even_with_updated_digest(bundle):
    w = bundle / "workspace"
    folder = w / "scripts/release-dependencies"
    lock = (folder / "cockpit.uv.lock").read_bytes().replace(b"https://pypi.org/simple", b"https://example.invalid/simple")
    (folder / "cockpit.uv.lock").write_bytes(lock)
    m = json.loads((folder / "cockpit-manifest.json").read_text())
    m["universal_lock_sha256"] = _sha(lock)
    (folder / "cockpit-manifest.json").write_text(json.dumps(m))
    with pytest.raises(prepare.DependencyError, match="UNREVIEWED_REGISTRY"):
        prepare.prepare(bundle)


def test_wrong_scope_lock_pin_changed_and_stage_worktree_receipt_blocked(bundle):
    receipt = bundle / "receipt.json"
    v = json.loads(receipt.read_text())
    v["layout"] = "DETACHED_WORKTREE"
    receipt.write_text(json.dumps(v))
    with pytest.raises(prepare.DependencyError, match="FULL_FRESH_SOURCE_RECEIPT_REQUIRED"):
        prepare.prepare(bundle, stage=True)
    v.pop("layout")
    receipt.write_text(json.dumps(v))
    f = bundle / "workspace/scripts/release-source-lock.json"
    f.write_text(json.dumps({"projects": {"projects/cockpit": "d"*40}}))
    with pytest.raises(prepare.DependencyError, match="SOURCE_LOCK_PIN_MISMATCH"):
        prepare.prepare(bundle, stage=True)


def test_wheelhouse_verification_checks_exact_bytes_and_extras(bundle, tmp_path):
    manifest_path = bundle / "workspace/scripts/release-dependencies/cockpit-manifest.json"
    m = json.loads(manifest_path.read_text())
    folder = tmp_path / "wheelhouse"
    folder.mkdir()
    fname = "example-1-py3-none-any.whl"
    content = b"fixture wheel bytes"
    (folder / fname).write_bytes(content)
    req = b"example==1 --hash=sha256:" + _sha(content).encode()
    (folder / "requirements-wheelhouse.txt").write_bytes(req)
    wm = {"schema": "omo-linux-cpython313-wheelhouse/v1", "source_lock_sha256": m["source_lock_sha256"],
          "universal_lock_sha256": m["universal_lock_sha256"], "wheel_count": 1,
          "requirements_sha256": _sha(req), "target": "Linux x86_64 CPython 3.13.5",
          "records": [{"wheel": fname, "size": len(content), "sha256": _sha(content)}]}
    raw = json.dumps(wm).encode()
    (folder / "wheelhouse-manifest.json").write_bytes(raw)
    m["cold_wheelhouse_manifest_sha256"] = _sha(raw)
    m["cold_offline_install_count"] = 1
    manifest_path.write_text(json.dumps(m))
    result = prepare.prepare(bundle, wheelhouse=folder)
    assert result["wheelhouse_verified"] is True and result["wheel_count"] == 1
    assert result["install_performed"] is False
    wrong = json.dumps({**wm, "target": "unreviewed platform"}).encode()
    (folder / "wheelhouse-manifest.json").write_bytes(wrong)
    m["cold_wheelhouse_manifest_sha256"] = _sha(wrong)
    manifest_path.write_text(json.dumps(m))
    with pytest.raises(prepare.DependencyError, match="WHEELHOUSE_BINDING_MISMATCH"):
        prepare.prepare(bundle, wheelhouse=folder)
    (folder / "wheelhouse-manifest.json").write_bytes(raw)
    m["cold_wheelhouse_manifest_sha256"] = _sha(raw)
    manifest_path.write_text(json.dumps(m))
    (folder / fname).write_bytes(b"x" * len(content))
    with pytest.raises(prepare.DependencyError, match="WHEELHOUSE_FILE_DIGEST_MISMATCH"):
        prepare.prepare(bundle, wheelhouse=folder, stage=True)
    assert not (bundle / "workspace/projects/cockpit/uv.lock").exists()
    (folder / fname).write_bytes(content)
    (folder / "extra.whl").write_bytes(b"extra")
    with pytest.raises(prepare.DependencyError, match="WHEELHOUSE_UNEXPECTED_FILES"):
        prepare.prepare(bundle, wheelhouse=folder)


def test_wheel_tags_require_real_abi_and_platform_matches(monkeypatch):
    from packaging.tags import Tag
    from packaging.utils import InvalidWheelFilename, parse_wheel_filename

    monkeypatch.setattr(prepare, '_host_targets_linux_cpython313', lambda: True)
    monkeypatch.setattr(prepare, '_platform_tags_api', lambda: (
        lambda: [Tag('cp313', 'cp313', 'manylinux_2_17_x86_64'), Tag('py3', 'none', 'any')],
        parse_wheel_filename, InvalidWheelFilename))
    compatible = {'demo-1-py3-none-any.whl', 'native-1-cp313-cp313-manylinux_2_17_x86_64.whl'}
    r = prepare._wheel_tag_coverage(compatible)
    assert r['target_platform_compatible'] is True and r['wheel_tags_matched'] == 2
    r = prepare._wheel_tag_coverage(compatible | {'native-2-cp313-cp313-manylinux_2_28_x86_64.whl'})
    assert r['target_platform_compatible'] is False and r['wheel_tags_unmatched'] == 1
    assert r['target_platform_verification'] == 'WHEEL_TAGS_MISMATCH'
    with pytest.raises(prepare.DependencyError, match='INVALID_WHEELHOUSE_FILENAME'):
        prepare._wheel_tag_coverage({'bad.whl'})


def test_platform_verification_missing_never_guesses(monkeypatch):
    monkeypatch.setattr(prepare, '_host_targets_linux_cpython313', lambda: True)
    monkeypatch.setattr(prepare, '_platform_tags_api', lambda: None)
    r = prepare._wheel_tag_coverage({'demo-1-py3-none-any.whl'})
    assert r['target_platform_compatible'] is None and r['target_platform_verification'] == 'NOT_MEASURED'
    monkeypatch.setattr(prepare, '_host_targets_linux_cpython313', lambda: False)
    r = prepare._wheel_tag_coverage({'demo-1-py3-none-any.whl'})
    assert r['target_platform_compatible'] is False and r['target_platform_verification'] == 'TARGET_MISMATCH'


@pytest.fixture
def ui_artifact(tmp_path, monkeypatch):
    workspace = tmp_path / "verified-workspace"
    ui = workspace / "projects/cockpit-ui"
    ui.mkdir(parents=True)
    (ui / "bun.lock").write_text("synthetic locked dependencies")
    (ui / "package.json").write_text('{}')
    artifact = tmp_path / "artifact"
    (artifact / "dist/assets").mkdir(parents=True)
    (artifact / "dist/index.html").write_text("<html><script src='/assets/main.js'></script></html>")
    (artifact / "dist/assets/main.js").write_text("const value = 42;")
    files = {f.relative_to(artifact / "dist").as_posix(): {"size": f.stat().st_size, "sha256": _sha(f.read_bytes())}
             for f in (artifact / "dist").rglob("*") if f.is_file()}
    manifest = {"schema": "omo-cockpit-ui-static-artifact/v1", "source_release_lock_sha256": "b" * 64,
                "source_pin": "a" * 40, "source_tree": "c" * 40,
                "bun_lock_sha256": _sha((ui / "bun.lock").read_bytes()),
                "package_manifest_sha256": _sha((ui / "package.json").read_bytes()),
                "file_count": len(files), "total_bytes": sum(f["size"] for f in files.values()), "files": files}
    (artifact / "ui-static-manifest.json").write_text(json.dumps(manifest))
    monkeypatch.setattr(prepare.verifier, "git", lambda *a, **k: (0, "c" * 40))
    return artifact, workspace, manifest


def _ui_verify(fixture, *, rewrite=True, expected=None):
    artifact, workspace, manifest = fixture
    path = artifact / "ui-static-manifest.json"
    if rewrite:
        path.write_text(json.dumps(manifest))
    expected = expected or _sha(path.read_bytes())
    return prepare.verify_ui_artifact(artifact, expected, workspace, {"projects/cockpit-ui": "a" * 40}, "b" * 64)


def test_ui_artifact_exact_byte_match_no_runtime_or_build_proof(ui_artifact):
    artifact, _, _ = ui_artifact
    before = {f: (f.read_bytes(), f.stat().st_mtime_ns) for f in artifact.rglob("*") if f.is_file()}
    result = _ui_verify(ui_artifact, rewrite=False)
    assert result["ui_artifact_verified"] is True and result["ui_file_count"] == 2
    assert result["ui_build_reproducibility_verified"] is False and result["ui_browser_verified"] is False
    assert before == {f: (f.read_bytes(), f.stat().st_mtime_ns) for f in before}


@pytest.mark.parametrize("key,bad", [("source_pin", "d"*40), ("source_tree", "d"*40),
                                      ("source_release_lock_sha256", "d"*64), ("bun_lock_sha256", "d"*64)])
def test_ui_artifact_other_release_pin_tree_or_lock_blocked(ui_artifact, key, bad):
    ui_artifact[2][key] = bad
    with pytest.raises(prepare.DependencyError, match="UI_SOURCE_BINDING_MISMATCH"):
        _ui_verify(ui_artifact)


def test_ui_requires_reviewed_manifest_digest(ui_artifact):
    with pytest.raises(prepare.DependencyError, match="UI_MANIFEST_DIGEST_MISMATCH"):
        _ui_verify(ui_artifact, expected="d"*64)


@pytest.mark.parametrize("variant,reason", [("changed", "UI_FILE_DIGEST_MISMATCH"), ("missing", "UI_ARTIFACT_MISSING_FILE"),
                                           ("extra", "UI_ARTIFACT_UNEXPECTED_FILE"), ("symlink", "UI_DIRECTORY_NOT_CANONICAL")])
def test_ui_file_set_and_bytes_verified(ui_artifact, variant, reason):
    artifact, _, _ = ui_artifact
    target = artifact / "dist/assets/main.js"
    if variant == "changed":
        target.write_bytes(b"x" * target.stat().st_size)
    elif variant == "missing":
        target.unlink()
    elif variant == "extra":
        (artifact / "dist/extra.txt").write_text("extra")
    else:
        (artifact / "dist/external").symlink_to(artifact.parent, target_is_directory=True)
    with pytest.raises(prepare.DependencyError, match=reason):
        _ui_verify(ui_artifact)


def test_ui_case_alias_rejected(ui_artifact):
    manifest = ui_artifact[2]
    manifest["files"]["INDEX.HTML"] = manifest["files"]["index.html"]
    manifest["file_count"] += 1
    manifest["total_bytes"] += manifest["files"]["INDEX.HTML"]["size"]
    with pytest.raises(prepare.DependencyError, match="UI_PATH_ALIAS"):
        _ui_verify(ui_artifact)


def test_ui_both_options_required_before_any_staging(bundle):
    with pytest.raises(prepare.DependencyError, match="UI_ARTIFACT_AND_EXPECTED_DIGEST_REQUIRED"):
        prepare.prepare(bundle, stage=True, ui_artifact=bundle)
    assert not (bundle / "workspace/projects/cockpit/uv.lock").exists()
