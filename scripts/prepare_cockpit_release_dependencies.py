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

def prepare(bundle: Path, *, stage: bool = False, wheelhouse: Path | None = None) -> dict:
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
        "install_performed": False,
        "runtime_verified": False,
        "production_release": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path, help="Fresh source materializer destination")
    parser.add_argument("--stage", action="store_true", help="Exclusively place uv.lock in the verified clone")
    parser.add_argument("--wheelhouse", type=Path, help="Optional extracted wheelhouse to verify only")
    args = parser.parse_args()
    try:
        print(json.dumps(prepare(args.bundle, stage=args.stage, wheelhouse=args.wheelhouse), indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"state": "BLOCKED", "reason": str(exc) if isinstance(exc, DependencyError) else type(exc).__name__,
                          "install_performed": False, "runtime_verified": False}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
