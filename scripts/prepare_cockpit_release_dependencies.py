#!/usr/bin/env python3
"""Validate or stage the reviewed Cockpit dependency lock in a fresh source bundle.

No installation, network requests, launches, state writes or production changes.
The root release owns the lock; local editable sources remain bound to exact
declared source revisions. This is separate from runtime and build-toolchain proof.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import platform
import re
import sys
import tempfile
import tomllib
import unicodedata
from pathlib import Path


def _trusted_verifier():
    path = Path(__file__).resolve().with_name("verify_release_sources.py")
    if path.is_symlink() or not path.is_file():
        raise ValueError("TRUSTED_SOURCE_VERIFIER_MISSING")
    spec = importlib.util.spec_from_file_location("cockpit_release_source_verifier", path)
    if spec is None or spec.loader is None:
        raise ValueError("TRUSTED_SOURCE_VERIFIER_UNAVAILABLE")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


verifier = _trusted_verifier()


class DependencyError(ValueError):
    pass


def read_bytes(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise DependencyError("REGULAR_FILE_REQUIRED")
    return path.read_bytes()


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def load_json(path: Path) -> dict:
    payload = json.loads(read_bytes(path))
    if not isinstance(payload, dict):
        raise DependencyError("INVALID_JSON_SHAPE")
    return payload


def validate_lock(lock: bytes, manifest: dict, workspace: Path, projects: dict) -> dict:
    if digest(lock) != manifest.get("universal_lock_sha256"):
        raise DependencyError("DEPENDENCY_LOCK_DIGEST_MISMATCH")
    data = tomllib.loads(lock.decode("utf-8"))
    registry_count = 0
    locals_seen = []
    packages = data.get("package")
    if not isinstance(packages, list) or not packages:
        raise DependencyError("INVALID_PACKAGE_LIST")
    for package in packages:
        if not isinstance(package, dict):
            raise DependencyError("INVALID_PACKAGE_RECORD")
        source = package.get("source")
        if not isinstance(source, dict) or len(source) != 1:
            raise DependencyError("INVALID_PACKAGE_SOURCE")
        key, value = next(iter(source.items()))
        if key == "registry":
            registry_count += 1
            if value != "https://pypi.org/simple":
                raise DependencyError("UNREVIEWED_REGISTRY")
            artifacts = [*package.get("wheels", []), *([package["sdist"]] if package.get("sdist") else [])]
            if not artifacts or not all(isinstance(a, dict) and re.fullmatch(r"sha256:[0-9a-f]{64}", str(a.get("hash", ""))) for a in artifacts):
                raise DependencyError("MISSING_DISTRIBUTION_DIGEST")
        elif key in {"editable", "directory"} and isinstance(value, str) and not Path(value).is_absolute():
            path = (workspace / "projects/cockpit" / value).resolve()
            if not path.is_relative_to(workspace) or not (path / "pyproject.toml").is_file():
                raise DependencyError("LOCAL_SOURCE_OUTSIDE_DECLARED_ROOT")
            rel = path.relative_to(workspace).as_posix()
            owners = [p for p in projects if rel == p or rel.startswith(p + "/")]
            if not owners:
                raise DependencyError("LOCAL_SOURCE_WITHOUT_OWNER")
            owner = max(owners, key=len)
            locals_seen.append({"name": package["name"], "path": rel, "owner": owner, "owner_sha": projects[owner]})
        else:
            raise DependencyError("UNREVIEWED_PACKAGE_SOURCE")
    if (len(data.get("package", [])) != manifest.get("package_count")
        or registry_count != manifest.get("registry_package_records")
        or sorted(locals_seen, key=lambda row: row["name"]) != sorted(manifest.get("local_sources", []), key=lambda row: row["name"])):
        raise DependencyError("DEPENDENCY_MANIFEST_COVERAGE_MISMATCH")
    return {"package_count": len(data["package"]), "registry_count": registry_count, "local_count": len(locals_seen)}



def _host_targets_linux_cpython313() -> bool:
    return (sys.platform == "linux" and platform.machine().lower() in {"x86_64", "amd64"}
            and platform.python_implementation() == "CPython" and sys.version_info[:2] == (3, 13))


def _platform_tags_api():
    """Optional read-only PEP 425/Python wheel tag support; never install it implicitly."""
    try:
        from packaging.tags import sys_tags
        from packaging.utils import InvalidWheelFilename, parse_wheel_filename
    except ImportError:
        return None
    return sys_tags, parse_wheel_filename, InvalidWheelFilename


def _wheel_tag_coverage(names: set[str]) -> dict:
    if not _host_targets_linux_cpython313():
        return {"target_platform_compatible": False, "target_platform_verification": "TARGET_MISMATCH",
                "wheel_tags_matched": None, "wheel_tags_unmatched": None}
    api = _platform_tags_api()
    if api is None:
        return {"target_platform_compatible": None, "target_platform_verification": "NOT_MEASURED",
                "wheel_tags_matched": None, "wheel_tags_unmatched": None}
    sys_tags, parse_wheel_filename, invalid_filename = api
    supported = set(sys_tags())
    if not supported:
        return {"target_platform_compatible": None, "target_platform_verification": "NOT_MEASURED",
                "wheel_tags_matched": None, "wheel_tags_unmatched": None}
    matched = 0
    for name in names:
        try:
            *_, tags = parse_wheel_filename(name)
        except invalid_filename as exc:
            raise DependencyError("INVALID_WHEELHOUSE_FILENAME") from exc
        matched += bool(supported.intersection(tags))
    compatible = matched == len(names)
    return {"target_platform_compatible": compatible,
            "target_platform_verification": "WHEEL_TAGS_MATCHED" if compatible else "WHEEL_TAGS_MISMATCH",
            "wheel_tags_matched": matched, "wheel_tags_unmatched": len(names) - matched}


def verify_wheelhouse(directory: Path, manifest: dict) -> dict:
    """Hash-check an extracted, reviewed wheelhouse without installing packages."""
    directory = directory.absolute()
    if directory.resolve() != directory or not directory.is_dir():
        raise DependencyError("WHEELHOUSE_NOT_CANONICAL")
    raw = read_bytes(directory / "wheelhouse-manifest.json")
    if digest(raw) != manifest.get("cold_wheelhouse_manifest_sha256"):
        raise DependencyError("WHEELHOUSE_MANIFEST_DIGEST_MISMATCH")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise DependencyError("INVALID_WHEELHOUSE_MANIFEST")
    if (data.get("schema") != "omo-linux-cpython313-wheelhouse/v1"
        or data.get("target") != "Linux x86_64 CPython 3.13.5"
        or data.get("source_lock_sha256") != manifest.get("source_lock_sha256")
        or data.get("universal_lock_sha256") != manifest.get("universal_lock_sha256")
        or data.get("wheel_count") != manifest.get("cold_offline_install_count")):
        raise DependencyError("WHEELHOUSE_BINDING_MISMATCH")
    requirements = read_bytes(directory / "requirements-wheelhouse.txt")
    if digest(requirements) != data.get("requirements_sha256"):
        raise DependencyError("WHEELHOUSE_REQUIREMENTS_DIGEST_MISMATCH")
    records = data.get("records")
    if not isinstance(records, list) or len(records) != data["wheel_count"]:
        raise DependencyError("WHEELHOUSE_RECORD_COUNT_MISMATCH")
    expected = set()
    for record in records:
        if not isinstance(record, dict):
            raise DependencyError("INVALID_WHEELHOUSE_RECORD")
        name = record.get("wheel")
        if not isinstance(name, str) or Path(name).name != name or not name.endswith(".whl") or name in expected:
            raise DependencyError("INVALID_WHEELHOUSE_FILENAME")
        expected.add(name)
        f = directory / name
        if f.is_symlink() or not f.is_file() or f.stat().st_size != record.get("size"):
            raise DependencyError("WHEELHOUSE_FILE_MISSING_OR_WRONG_SIZE")
        with f.open("rb") as fd:
            h = hashlib.file_digest(fd, "sha256").hexdigest()
        if h != record.get("sha256"):
            raise DependencyError("WHEELHOUSE_FILE_DIGEST_MISMATCH")
    if {f.name for f in directory.glob("*.whl")} != expected:
        raise DependencyError("WHEELHOUSE_UNEXPECTED_FILES")
    return {"wheelhouse_verified": True, "wheel_count": len(expected), "target": data["target"],
            **_wheel_tag_coverage(expected), "installation_performed": False}


UI_MANIFEST_LIMIT = 1024 * 1024
UI_FILES_LIMIT = 10_000
UI_BYTES_LIMIT = 512 * 1024 * 1024


def _unique_json(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise DependencyError("UI_DUPLICATE_MANIFEST_KEY")
        obj[key] = value
    return obj


def _ui_parts(name: str) -> tuple[str, ...]:
    if (not isinstance(name, str) or not name or len(name) > 4096
        or "\\" in name or ":" in name or any(ord(c) < 32 or ord(c) == 127 for c in name)):
        raise DependencyError("UI_NONCANONICAL_PATH")
    parts = tuple(name.split("/"))
    if len(parts) > 128 or any(part in {"", ".", ".."} for part in parts):
        raise DependencyError("UI_NONCANONICAL_PATH")
    return parts


def _ui_file_hash(path: Path, maximum: int, expected_size: int | None = None) -> str:
    if path.resolve() != path or not path.is_file() or path.is_symlink():
        raise DependencyError("UI_REGULAR_FILE_REQUIRED")
    with path.open("rb") as stream:
        first = os.fstat(stream.fileno())
        if first.st_size > maximum or (expected_size is not None and first.st_size != expected_size):
            raise DependencyError("UI_FILE_SIZE_MISMATCH")
        total = 0
        h = hashlib.sha256()
        while block := stream.read(128 * 1024):
            total += len(block)
            if total > maximum:
                raise DependencyError("UI_FILE_SIZE_MISMATCH")
            h.update(block)
        last = os.fstat(stream.fileno())
        if (total != first.st_size or (first.st_ino, first.st_size, first.st_mtime_ns) !=
                (last.st_ino, last.st_size, last.st_mtime_ns)) or path.resolve() != path:
            raise DependencyError("UI_FILE_CHANGED")
    return h.hexdigest()


def verify_ui_artifact(directory: Path, expected_manifest_sha: str, workspace: Path,
                       projects: dict, source_lock_sha: str) -> dict:
    """Verify an extracted UI artifact against an independently supplied digest and exact source.

    This does not build, extract or certify the artifact's runtime or reproducibility.
    Use only a fresh private extracted artifact and verified source bundle.
    """
    directory = directory.absolute()
    manifest_path = directory / "ui-static-manifest.json"
    dist = directory / "dist"
    if (directory.resolve() != directory or not directory.is_dir() or dist.resolve() != dist
            or not dist.is_dir() or not re.fullmatch(r"[0-9a-f]{64}", expected_manifest_sha or "")):
        raise DependencyError("UI_ARTIFACT_AND_EXPECTED_DIGEST_REQUIRED")
    if manifest_path.resolve() != manifest_path or not manifest_path.is_file():
        raise DependencyError("UI_MANIFEST_REQUIRED")
    with manifest_path.open("rb") as stream:
        raw = stream.read(UI_MANIFEST_LIMIT + 1)
    if len(raw) > UI_MANIFEST_LIMIT or digest(raw) != expected_manifest_sha:
        raise DependencyError("UI_MANIFEST_DIGEST_MISMATCH")
    data = json.loads(raw, object_pairs_hook=_unique_json)
    ui = workspace / "projects/cockpit-ui"
    pin = projects.get("projects/cockpit-ui")
    if not isinstance(data, dict) or not isinstance(pin, str) or ui.resolve() != ui:
        raise DependencyError("UI_SOURCE_UNVERIFIED")
    code, tree = verifier.git(ui, "rev-parse", "HEAD^{tree}")
    if (data.get("schema") != "omo-cockpit-ui-static-artifact/v1"
            or data.get("source_release_lock_sha256") != source_lock_sha
            or data.get("source_pin") != pin or code != 0
            or not re.fullmatch(r"[0-9a-f]{40}", tree.strip()) or data.get("source_tree") != tree.strip()
            or data.get("bun_lock_sha256") != _ui_file_hash(ui / "bun.lock", UI_MANIFEST_LIMIT * 8)
            or data.get("package_manifest_sha256") != _ui_file_hash(ui / "package.json", UI_MANIFEST_LIMIT)):
        raise DependencyError("UI_SOURCE_BINDING_MISMATCH")
    files = data.get("files")
    if (not isinstance(files, dict) or not 1 <= len(files) <= UI_FILES_LIMIT
            or type(data.get("file_count")) is not int or data["file_count"] != len(files)
            or "index.html" not in files):
        raise DependencyError("UI_MANIFEST_COVERAGE_MISMATCH")
    aliases = {}
    total = 0
    for name, record in files.items():
        parts = _ui_parts(name)
        for depth in range(1, len(parts) + 1):
            prefix = parts[:depth]
            folded = tuple(unicodedata.normalize("NFC", item).casefold() for item in prefix)
            if aliases.setdefault(folded, prefix) != prefix:
                raise DependencyError("UI_PATH_ALIAS")
        if (not isinstance(record, dict) or type(record.get("size")) is not int or record["size"] < 0
                or not isinstance(record.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", record["sha256"])):
            raise DependencyError("UI_INVALID_FILE_RECORD")
        total += record["size"]
        if total > UI_BYTES_LIMIT:
            raise DependencyError("UI_ARTIFACT_SIZE_LIMIT")
    if type(data.get("total_bytes")) is not int or data["total_bytes"] != total:
        raise DependencyError("UI_MANIFEST_SIZE_MISMATCH")
    observed = set()
    directory_count = 0

    def raise_walk_error(error):
        raise error
    for folder, dirs, names in os.walk(dist, followlinks=False, onerror=raise_walk_error):
        parent = Path(folder)
        directory_count += len(dirs)
        if directory_count > UI_FILES_LIMIT:
            raise DependencyError("UI_DIRECTORY_LIMIT")
        for name in dirs:
            child = parent / name
            if child.resolve() != child or child.is_symlink() or not child.is_dir():
                raise DependencyError("UI_DIRECTORY_NOT_CANONICAL")
        for name in names:
            item = parent / name
            rel = item.relative_to(dist).as_posix()
            if rel not in files or rel in observed:
                raise DependencyError("UI_ARTIFACT_UNEXPECTED_FILE")
            observed.add(rel)
            record = files[rel]
            if _ui_file_hash(item, record["size"], record["size"]) != record["sha256"]:
                raise DependencyError("UI_FILE_DIGEST_MISMATCH")
    if observed != set(files):
        raise DependencyError("UI_ARTIFACT_MISSING_FILE")
    return {"ui_artifact_verified": True, "ui_source_pin": pin,
            "ui_manifest_sha256": expected_manifest_sha, "ui_file_count": len(observed),
            "ui_total_bytes": total, "ui_build_reproducibility_verified": False,
            "ui_browser_verified": False}


def prepare(bundle: Path, *, stage: bool = False, wheelhouse: Path | None = None,
            ui_artifact: Path | None = None, ui_manifest_sha256: str | None = None) -> dict:
    if (ui_artifact is None) != (ui_manifest_sha256 is None):
        raise DependencyError("UI_ARTIFACT_AND_EXPECTED_DIGEST_REQUIRED")
    bundle = bundle.absolute()
    if bundle.resolve() != bundle or not bundle.is_dir():
        raise DependencyError("BUNDLE_NOT_CANONICAL")
    workspace = bundle / "workspace"
    if workspace.resolve() != workspace or not workspace.is_dir():
        raise DependencyError("FRESH_SOURCE_BUNDLE_REQUIRED")
    ready = load_json(bundle / "READY.json")
    receipt = load_json(bundle / "receipt.json")
    raw_pins = read_bytes(bundle / "review-pins.json")
    pins = json.loads(raw_pins)
    if not isinstance(pins, dict) or not isinstance(pins.get("projects"), dict):
        raise DependencyError("INVALID_SOURCE_PIN_MAP")
    projects = pins["projects"]
    if (
        ready.get("schema") != "omo-source-materialization/v1"
        or receipt.get("schema") != ready["schema"]
        or ready.get("state") != "SOURCE_READY"
        or receipt.get("state") != "SOURCE_READY"
        or "layout" in ready or "layout" in receipt
        or ready.get("manifest_sha256") != digest(raw_pins)
        or receipt.get("manifest_sha256") != digest(raw_pins)
        or ready.get("root_pin") != pins.get("root") or receipt.get("root_pin") != pins.get("root")
        or receipt.get("scope") != sorted(projects)
    ):
        raise DependencyError("FULL_FRESH_SOURCE_RECEIPT_REQUIRED")
    source_lock = read_bytes(workspace / "scripts/release-source-lock.json")
    parsed_source_lock = json.loads(source_lock)
    if not isinstance(parsed_source_lock, dict) or parsed_source_lock.get("projects") != projects:
        raise DependencyError("SOURCE_LOCK_PIN_MISMATCH")
    report = verifier.inventory(workspace, {"root": pins["root"], "projects": projects})
    if (report.get("source_pin_check") != "MATCH_SELECTED_SCOPE"
        or report.get("declared_projects") != len(projects)
        or {row.get("path") for row in report.get("projects", [])} != set(projects)
        or any(row.get("status") != "PIN_MATCH" for row in report.get("projects", []))
        or report.get("required_source_path_gaps")):
        raise DependencyError("SOURCE_CLOSURE_UNVERIFIED")
    directory = workspace / "scripts/release-dependencies"
    if directory.resolve() != directory:
        raise DependencyError("DEPENDENCY_DIRECTORY_NOT_CANONICAL")
    manifest = load_json(directory / "cockpit-manifest.json")
    if (manifest.get("schema") != "omostation-cockpit-dependency-candidate/v1"
        or manifest.get("source_lock_sha256") != digest(source_lock)
        or manifest.get("source_projects") != projects):
        raise DependencyError("DEPENDENCY_MANIFEST_SOURCE_MISMATCH")
    lock = read_bytes(directory / "cockpit.uv.lock")
    if digest(read_bytes(directory / "cockpit-requirements.txt")) != manifest.get("requirements_export_sha256"):
        raise DependencyError("REQUIREMENTS_DIGEST_MISMATCH")
    counts = validate_lock(lock, manifest, workspace, projects)
    wheelhouse_report = verify_wheelhouse(wheelhouse, manifest) if wheelhouse is not None else {}
    ui_report = (verify_ui_artifact(ui_artifact, ui_manifest_sha256, workspace, projects, digest(source_lock))
                 if ui_artifact is not None else {})
    target = workspace / "projects/cockpit/uv.lock"
    if target.parent.resolve() != target.parent or target.is_symlink():
        raise DependencyError("LOCK_TARGET_NOT_CANONICAL")
    status, tracked = verifier.git(target.parent, "ls-files", "--", "uv.lock")
    if status != 0 or tracked:
        raise DependencyError("LOCK_TARGET_TRACKED_OR_UNVERIFIED")
    if verifier.git(target.parent, "check-ignore", "-q", "--", "uv.lock")[0] != 0:
        raise DependencyError("LOCK_TARGET_NOT_IGNORED")
    exists = target.exists()
    if exists and digest(read_bytes(target)) != manifest["universal_lock_sha256"]:
        raise DependencyError("LOCK_TARGET_COLLISION")
    if stage and not exists:
        # Exclusive same-directory publication; never replace a concurrently created file.
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".cockpit-lock-", delete=False) as f:
            temp = Path(f.name)
            try:
                f.write(lock)
                f.flush()
                os.fsync(f.fileno())
                os.link(temp, target)
            finally:
                temp.unlink(missing_ok=True)
    return {
        "state": "LOCK_STAGED" if stage or exists else "LOCK_VALIDATED",
        "source_pin_check": "MATCH_SELECTED_SCOPE",
        "root_pin": pins["root"],
        "source_lock_sha256": digest(source_lock),
        "dependency_lock_sha256": digest(lock),
        **counts,
        **wheelhouse_report,
        **ui_report,
        "install_performed": False,
        "runtime_verified": False,
        "production_release": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path, help="Fresh source materializer destination")
    parser.add_argument("--stage", action="store_true", help="Exclusively place uv.lock in the verified clone")
    parser.add_argument("--wheelhouse", type=Path, help="Optional extracted wheelhouse to verify only")
    parser.add_argument("--ui-artifact", type=Path, help="Optional extracted static UI artifact; never extracts or builds")
    parser.add_argument("--ui-manifest-sha256", help="Independently reviewed UI manifest SHA256; required with --ui-artifact")
    args = parser.parse_args()
    try:
        print(json.dumps(prepare(args.bundle, stage=args.stage, wheelhouse=args.wheelhouse,
                                 ui_artifact=args.ui_artifact, ui_manifest_sha256=args.ui_manifest_sha256), indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"state": "BLOCKED", "reason": str(exc) if isinstance(exc, DependencyError) else type(exc).__name__,
                          "install_performed": False, "runtime_verified": False}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
