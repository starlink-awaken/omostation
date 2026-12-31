#!/usr/bin/env python3
"""Restore and check the three reviewed offline artifacts into a fresh directory.

This transport helper delegates source/dependency/UI authority to existing
native verifiers. It never installs Python dependencies or launches a service.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import stat
import sys
import unicodedata
import zipfile
from pathlib import Path

MAX_ZIP_BYTES = 2 * 1024**3
MAX_FILE_COUNT = 10_000
SHA = re.compile(r"[0-9a-f]{64}\Z")
PIN = re.compile(r"[0-9a-f]{40}\Z")


def trusted_neighbor(name):
    path = Path(__file__).resolve().with_name(name + ".py")
    if path.is_symlink() or not path.is_file():
        raise ValueError("NATIVE_VERIFIER_MISSING")
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ValueError("NATIVE_VERIFIER_UNAVAILABLE")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


source = trusted_neighbor("source_object_transport")
deps = trusted_neighbor("prepare_cockpit_release_dependencies")


def digest_stream(stream):
    stream.seek(0)
    return hashlib.file_digest(stream, "sha256").hexdigest()


def require_archive(path, expected):
    path = path.absolute()
    if (
        not SHA.fullmatch(expected)
        or path.resolve() != path
        or not path.is_file()
        or path.stat().st_size > MAX_ZIP_BYTES
    ):
        raise ValueError("ARCHIVE_INPUT_INVALID")
    with path.open("rb") as stream:
        if digest_stream(stream) != expected:
            raise ValueError("ARCHIVE_DIGEST_MISMATCH")
    return path


def member_parts(name):
    if not name or len(name) > 4096 or "\\" in name or ":" in name or any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise ValueError("ZIP_MEMBER_NAME_INVALID")
    parts = tuple(name.split("/"))
    if len(parts) > 128 or any(part in {"", ".", ".."} for part in parts):
        raise ValueError("ZIP_MEMBER_NAME_INVALID")
    return parts


def inspect_zip(z, kind):
    entries = z.infolist()
    if not 1 <= len(entries) <= MAX_FILE_COUNT:
        raise ValueError("ZIP_MEMBER_COUNT_INVALID")
    names, aliases, total = set(), {}, 0
    for item in entries:
        parts = member_parts(item.filename)
        mode = stat.S_IFMT(item.external_attr >> 16)
        if (
            item.is_dir()
            or mode not in (0, stat.S_IFREG)
            or item.flag_bits & 1
            or item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
            or item.file_size < 0
            or parts in names
        ):
            raise ValueError("ZIP_MEMBER_TYPE_INVALID")
        if kind == "wheelhouse":
            allowed = len(parts) == 1 and (
                parts[0].endswith(".whl")
                or parts[0] in {"wheelhouse-manifest.json", "requirements-wheelhouse.txt", "README.txt"}
            )
        else:
            allowed = (len(parts) == 1 and parts[0] in {"ui-static-manifest.json", "README.txt"}) or (
                len(parts) > 1 and parts[0] == "dist"
            )
        if not allowed:
            raise ValueError("ZIP_MEMBER_OUTSIDE_ARTIFACT")
        total += item.file_size
        if total > MAX_ZIP_BYTES:
            raise ValueError("ZIP_EXPANDED_SIZE_LIMIT")
        names.add(parts)
        for i in range(1, len(parts) + 1):
            prefix = parts[:i]
            key = tuple(unicodedata.normalize("NFC", name).casefold() for name in prefix)
            if aliases.setdefault(key, prefix) != prefix:
                raise ValueError("ZIP_MEMBER_ALIAS")
    if any(any(parts[:i] in names for i in range(1, len(parts))) for parts in names):
        raise ValueError("ZIP_FILE_ANCESTOR")
    required = (
        {("wheelhouse-manifest.json",), ("requirements-wheelhouse.txt",)}
        if kind == "wheelhouse"
        else {("ui-static-manifest.json",), ("dist", "index.html")}
    )
    if not required <= names:
        raise ValueError("ZIP_ARTIFACT_MANIFEST_MISSING")
    return entries


def check_or_extract(path, expected, kind, destination=None):
    with path.open("rb") as stream:
        if digest_stream(stream) != expected:
            raise ValueError("ARCHIVE_DIGEST_MISMATCH")
        stream.seek(0)
        with zipfile.ZipFile(stream) as z:
            entries = inspect_zip(z, kind)
            if destination is None:
                return len(entries)
            destination.mkdir(exist_ok=False)
            for item in entries:
                target = destination.joinpath(*member_parts(item.filename))
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as out, z.open(item) as inp:
                    written = 0
                    while block := inp.read(128 * 1024):
                        written += len(block)
                        if written > item.file_size:
                            raise ValueError("ZIP_FILE_SIZE_MISMATCH")
                        out.write(block)
                    if written != item.file_size:
                        raise ValueError("ZIP_FILE_SIZE_MISMATCH")
        if digest_stream(stream) != expected:
            raise ValueError("ARCHIVE_CHANGED_DURING_EXTRACTION")
    return len(entries)


def verify_release(
    *,
    source_archive,
    source_sha,
    root_pin,
    wheelhouse_archive,
    wheelhouse_sha,
    ui_archive,
    ui_sha,
    ui_manifest_sha,
    destination,
    stage=False,
):
    if not PIN.fullmatch(root_pin) or not SHA.fullmatch(ui_manifest_sha):
        raise ValueError("EXPECTED_ROOT_AND_UI_MANIFEST_REQUIRED")
    destination = source.canonical_new(destination)
    source_archive = require_archive(source_archive, source_sha)
    wheelhouse_archive = require_archive(wheelhouse_archive, wheelhouse_sha)
    ui_archive = require_archive(ui_archive, ui_sha)
    check_or_extract(wheelhouse_archive, wheelhouse_sha, "wheelhouse")
    check_or_extract(ui_archive, ui_sha, "ui")
    destination.mkdir(exist_ok=False)
    bundle = destination / "source"
    receipt = source.restore(source_archive, source_sha, root_pin, bundle)
    if receipt.get("state") != "SOURCE_READY" or receipt.get("root_pin") != root_pin:
        raise ValueError("SOURCE_RESTORE_UNVERIFIED")
    manifest = deps.load_json(bundle / "workspace/scripts/release-dependencies/cockpit-manifest.json")
    if manifest.get("cold_wheelhouse_zip_sha256") != wheelhouse_sha:
        raise ValueError("WHEELHOUSE_ARCHIVE_RELEASE_BINDING_MISMATCH")
    check_or_extract(wheelhouse_archive, wheelhouse_sha, "wheelhouse", destination / "wheelhouse")
    check_or_extract(ui_archive, ui_sha, "ui", destination / "ui")
    result = deps.prepare(
        bundle,
        stage=stage,
        wheelhouse=destination / "wheelhouse",
        ui_artifact=destination / "ui",
        ui_manifest_sha256=ui_manifest_sha,
    )
    if (
        result.get("root_pin") != root_pin
        or result.get("wheelhouse_verified") is not True
        or result.get("ui_artifact_verified") is not True
    ):
        raise ValueError("ARTIFACT_BINDING_UNVERIFIED")
    return {
        "schema": "omo-offline-artifact-set/v1",
        "state": "ARTIFACTS_VERIFIED",
        "source_archive_sha256": source_sha,
        "wheelhouse_archive_sha256": wheelhouse_sha,
        "ui_archive_sha256": ui_sha,
        "dependency_and_ui_proof": result,
        "install_performed": False,
        "runtime_verified": False,
        "production_release": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source-archive", "wheelhouse-archive", "ui-archive", "destination"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("source-sha", "root-pin", "wheelhouse-sha", "ui-sha", "ui-manifest-sha"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--stage", action="store_true", help="Stage only the existing verified dependency lock")
    try:
        print(json.dumps(verify_release(**vars(parser.parse_args())), indent=2))
        return 0
    except (OSError, ValueError, TypeError, KeyError, zipfile.BadZipFile) as exc:
        print(
            json.dumps(
                {
                    "state": "BLOCKED",
                    "reason": str(exc) if isinstance(exc, ValueError) else type(exc).__name__,
                    "install_performed": False,
                    "runtime_verified": False,
                    "production_release": False,
                }
            )
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
