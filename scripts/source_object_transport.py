#!/usr/bin/env python3
"""Pack/restore a reviewed source-only release using local Git pack objects.

No archive config, hooks, symlinks, network checkout or runtime activation. The
existing trusted materializer still owns source closure and READY receipt issuance.
"""

from __future__ import annotations

import argparse
import configparser
import gzip
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

SCHEMA = "omo-source-objects-minimal/v1"
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
PACKFILE = re.compile(r"pack-[0-9a-f]{40}\.(pack|idx|rev)\Z")
OBJECTS_DIR = re.compile(r"repo-[0-9]{2}\Z")
MAX_BYTES = 2 * 1024**3
MAX_FILES = 256
MAX_MANIFEST = 256 * 1024


def _materializer():
    path = Path(__file__).resolve().with_name("materialize_release_sources.py")
    if path.is_symlink() or not path.is_file():
        raise ValueError("TRUSTED_MATERIALIZER_MISSING")
    spec = importlib.util.spec_from_file_location("trusted_release_materializer", path)
    if spec is None or spec.loader is None:
        raise ValueError("TRUSTED_MATERIALIZER_UNAVAILABLE")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mat = _materializer()


def file_sha(p: Path) -> str:
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def local_git(*args: str | Path, cwd: Path | None = None) -> str:
    """Local file-only Git; never execute archived config/hooks or network transport."""
    env = mat.git_env()
    env["GIT_LFS_SKIP_SMUDGE"] = "1"
    env["GIT_ATTR_NOSYSTEM"] = "1"
    result = subprocess.run(
        [
            "git",
            "-c",
            "protocol.allow=never",
            "-c",
            "protocol.file.allow=always",
            "-c",
            f"core.hooksPath={os.devnull}",
            "-c",
            "core.fsmonitor=false",
            *map(str, args),
        ],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if result.returncode:
        raise ValueError("LOCAL_GIT_FAILED")
    return result.stdout.strip()


def canonical_new(dest: Path) -> Path:
    dest = dest.absolute()
    if dest.parent.resolve() != dest.parent or not dest.parent.is_dir() or dest.exists() or dest.is_symlink():
        raise ValueError("DESTINATION_NOT_FRESH_CANONICAL")
    return dest


def manifest_pins(manifest: dict, expected_root: str) -> dict:
    if not isinstance(manifest, dict) or manifest.get("schema") != SCHEMA or manifest.get("root_pin") != expected_root:
        raise ValueError("OBJECT_MANIFEST_ROOT_MISMATCH")
    mat.require_sha(expected_root)
    if not isinstance(manifest.get("release_source_lock_sha256"), str) or not SHA256.fullmatch(
        manifest["release_source_lock_sha256"]
    ):
        raise ValueError("OBJECT_MANIFEST_LOCK_DIGEST_INVALID")
    if manifest.get("runtime_verified") is not False or manifest.get("production_release") is not False:
        raise ValueError("OBJECT_MANIFEST_OPERATIONAL_CLAIM_INVALID")
    rows = manifest.get("repositories")
    if not isinstance(rows, list) or not 2 <= len(rows) <= 64:
        raise ValueError("OBJECT_MANIFEST_REPOSITORY_COUNT")
    projects = {}
    dirs = set()
    count = 2
    total = 0
    for i, row in enumerate(rows):
        if (
            not isinstance(row, dict)
            or row.get("objects_dir") != f"repo-{i:02}"
            or not OBJECTS_DIR.fullmatch(row["objects_dir"])
        ):
            raise ValueError("OBJECT_MANIFEST_DIRECTORY_INVALID")
        rel = row.get("path")
        if not isinstance(rel, str):
            raise mat.BundleError("OBJECT_MANIFEST_PROJECT_INVALID")
        pin = mat.require_sha(row.get("pin"))
        mat.require_sha(row.get("tree"))
        url = row.get("source_url")
        if not isinstance(url, str) or not mat.AUTHORITY.fullmatch(url) or row.get("shallow") is not True:
            raise ValueError("OBJECT_MANIFEST_REPOSITORY_INVALID")
        if i == 0:
            if rel != "." or pin != expected_root or url != mat.ROOT_URL:
                raise ValueError("OBJECT_MANIFEST_ROOT_MISMATCH")
        else:
            if rel in projects:
                raise ValueError("OBJECT_MANIFEST_DUPLICATE_PROJECT")
            projects[rel] = pin
        dirs.add(row["objects_dir"])
        files = row.get("files")
        if not isinstance(files, list) or not files:
            raise ValueError("OBJECT_MANIFEST_FILES_INVALID")
        names = set()
        for item in files:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("name"), str)
                or not PACKFILE.fullmatch(item["name"])
                or item["name"] in names
            ):
                raise ValueError("OBJECT_MANIFEST_PACKFILE_INVALID")
            if (
                not isinstance(item.get("sha256"), str)
                or not SHA256.fullmatch(item["sha256"])
                or type(item.get("size")) is not int
                or item["size"] <= 0
            ):
                raise ValueError("OBJECT_MANIFEST_FILE_DIGEST_INVALID")
            names.add(item["name"])
            total += item["size"]
            count += 1
        prefixes = {name.rsplit(".", 1)[0] for name in names}
        if any({prefix + ".pack", prefix + ".idx"} - names for prefix in prefixes):
            raise ValueError("OBJECT_MANIFEST_PACK_INDEX_MISSING")
        count += 1
    if count > MAX_FILES or total > MAX_BYTES:
        raise ValueError("OBJECT_ARCHIVE_LIMIT")
    return mat.validate_pins(json.dumps({"root": expected_root, "projects": projects}).encode())


def raw_json(obj: dict) -> bytes:
    return json.dumps(obj, sort_keys=True, indent=2).encode() + b"\n"


def bounded_file(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_MANIFEST:
        raise ValueError("SOURCE_RECEIPT_FILE_INVALID")
    return path.read_bytes()


def source_git_config(source: Path) -> None:
    # Only the clean exact materializer's repository-local config is accepted.
    # A source commit does not bind local config, hooks, alternates or upload hooks.
    gitdir = source / ".git"
    cfgpath = gitdir / "config"
    if (
        gitdir.is_symlink()
        or not gitdir.is_dir()
        or cfgpath.is_symlink()
        or not cfgpath.is_file()
        or any((gitdir / part).is_symlink() for part in ("objects", "objects/info", "objects/info/alternates"))
        or (gitdir / "objects/info/alternates").exists()
    ):
        raise ValueError("SOURCE_GIT_METADATA_UNTRUSTED")
    cfg = configparser.ConfigParser(interpolation=None, strict=True)
    cfg.read_string(bounded_file(cfgpath).decode("utf-8"))
    allowed = {
        "core": {
            "repositoryformatversion",
            "filemode",
            "bare",
            "logallrefupdates",
            "ignorecase",
            "precomposeunicode",
            "symlinks",
        },
        'remote "origin"': {"url", "fetch"},
    }
    if (
        set(cfg.sections()) != set(allowed)
        or any(set(cfg[section]) - allowed[section] for section in cfg.sections())
        or cfg.get("core", "bare", fallback="true").lower() != "false"
    ):
        raise ValueError("SOURCE_GIT_CONFIG_UNREVIEWED")


def pack(bundle: Path, destination: Path) -> dict:
    bundle = bundle.absolute()
    if bundle.resolve() != bundle or not bundle.is_dir():
        raise ValueError("SOURCE_BUNDLE_NOT_CANONICAL")
    dest = canonical_new(destination)
    root = bundle / "workspace"
    if root.resolve() != root or not root.is_dir():
        raise ValueError("SOURCE_BUNDLE_NOT_CANONICAL")
    source_git_config(root)
    pins_raw, preflight = mat.resolve_release_lock(root)
    pins = mat.validate_pins(pins_raw)
    urls = mat.declarations(root, pins["projects"], require_all=True)
    for path in pins["projects"]:
        source = root / path
        if source.resolve() != source or not source.is_dir():
            raise ValueError("SOURCE_PROJECT_NOT_CANONICAL")
        source_git_config(source)
    raw_pins = bounded_file(bundle / "review-pins.json")
    stored = mat.validate_pins(raw_pins)
    ready = mat.parse_unique_json(bounded_file(bundle / "READY.json"))
    receipt = mat.parse_unique_json(bounded_file(bundle / "receipt.json"))
    if (
        stored != pins
        or not isinstance(receipt, dict)
        or receipt.get("scope") != sorted(pins["projects"])
        or any(
            not isinstance(row, dict)
            or row.get("schema") != "omo-source-materialization/v1"
            or row.get("state") != "SOURCE_READY"
            or row.get("root_pin") != pins["root"]
            or "layout" in row
            or row.get("manifest_sha256") != hashlib.sha256(raw_pins).hexdigest()
            or any(
                row.get(flag) is not False for flag in ("runtime_verified", "worker_clone_ready", "production_release")
            )
            for row in (ready, receipt)
        )
    ):
        raise ValueError("SOURCE_BUNDLE_RECEIPT_MISMATCH")
    verifier = Path(__file__).resolve().with_name("verify_release_sources.py")
    if verifier.is_symlink() or not verifier.is_file():
        raise ValueError("TRUSTED_VERIFIER_MISSING")
    check = subprocess.run(
        [sys.executable, "-I", str(verifier), "--root", str(root), "--pins", str(bundle / "review-pins.json")],
        capture_output=True,
        text=True,
        env=mat.git_env(),
        check=False,
        timeout=180,
    )
    if check.returncode:
        raise ValueError("SOURCE_CLOSURE_INCOMPLETE")
    mat.validate_proof(json.loads(check.stdout), pins, list(pins["projects"]), urls)
    with tempfile.TemporaryDirectory(prefix=".object-pack-", dir=dest.parent) as td:
        base = Path(td)
        rows = []
        files_by_name = {}
        for i, (rel, pin) in enumerate([(".", pins["root"]), *sorted(pins["projects"].items())]):
            source = root / rel
            bare = base / f"repo-{i:02}.git"
            local_git("clone", "--bare", "--no-hardlinks", "--no-tags", source, bare)
            if (
                local_git("--git-dir", bare, "rev-parse", "HEAD") != pin
                or (bare / "shallow").read_text().strip() != pin
            ):
                raise ValueError("SHALLOW_OBJECT_PIN_MISMATCH")
            tree = mat.require_sha(local_git("--git-dir", bare, "rev-parse", "HEAD^{tree}"))
            local_git("--git-dir", bare, "fsck", "--full", "--no-reflogs")
            folder = f"repo-{i:02}"
            records = []
            for f in sorted((bare / "objects/pack").iterdir()):
                if f.is_symlink() or not f.is_file() or not PACKFILE.fullmatch(f.name):
                    raise ValueError("OBJECT_PACK_FILE_INVALID")
                records.append({"name": f.name, "size": f.stat().st_size, "sha256": file_sha(f)})
                files_by_name[f"source-objects/{folder}/{f.name}"] = f
            rows.append(
                {
                    "path": rel,
                    "pin": pin,
                    "tree": tree,
                    "source_url": mat.ROOT_URL if i == 0 else urls[rel],
                    "objects_dir": folder,
                    "shallow": True,
                    "files": records,
                }
            )
        manifest = {
            "schema": SCHEMA,
            "root_pin": pins["root"],
            "release_source_lock_sha256": preflight["lock_sha256"],
            "repositories": rows,
            "runtime_verified": False,
            "production_release": False,
        }
        if manifest_pins(manifest, pins["root"]) != pins:
            raise ValueError("OBJECT_MANIFEST_PIN_MISMATCH")
        tmp = base / "transport.tar.gz"
        with (
            tmp.open("xb") as stream,
            gzip.GzipFile(fileobj=stream, mode="wb", mtime=0, filename="") as gz,
            tarfile.open(fileobj=gz, mode="w|") as tar,
        ):

            def add_dir(name):
                info = tarfile.TarInfo(name)
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                tar.addfile(info)

            add_dir("source-objects")
            payload = raw_json(manifest)
            info = tarfile.TarInfo("source-objects/manifest.json")
            info.size = len(payload)
            info.mode = 0o644
            import io

            tar.addfile(info, io.BytesIO(payload))
            for row in rows:
                add_dir("source-objects/" + row["objects_dir"])
            for name, f in sorted(files_by_name.items()):
                info = tarfile.TarInfo(name)
                info.size = f.stat().st_size
                info.mode = 0o644
                with f.open("rb") as data:
                    tar.addfile(info, data)
        archive_sha = file_sha(tmp)
        size = tmp.stat().st_size
        os.link(tmp, dest)
    return {
        "schema": SCHEMA,
        "state": "PACKED_SOURCE_OBJECTS",
        "root_pin": pins["root"],
        "archive_sha256": archive_sha,
        "archive_bytes": size,
        "repositories": len(rows),
        "archived_links_config_hooks": False,
        "runtime_verified": False,
    }


def restore(archive: Path, expected_sha: str, expected_root: str, destination: Path) -> dict:
    dest = canonical_new(destination)
    if (
        not SHA256.fullmatch(expected_sha)
        or archive.is_symlink()
        or not archive.is_file()
        or archive.stat().st_size > MAX_BYTES
    ):
        raise ValueError("ARCHIVE_INPUT_INVALID")
    with tempfile.TemporaryDirectory(prefix=".object-restore-", dir=dest.parent) as td, archive.open("rb") as stream:
        scratch = Path(td)
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected_sha:
            raise ValueError("ARCHIVE_DIGEST_MISMATCH")
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r:gz") as tar:
            members = {}
            total = 0
            for member in tar:
                if (
                    member.name in members
                    or len(members) >= MAX_FILES
                    or not (member.isdir() or (member.isfile() and not member.issparse()))
                ):
                    raise ValueError("ARCHIVE_MEMBER_INVALID")
                total += member.size
                if member.size < 0 or total > MAX_BYTES:
                    raise ValueError("OBJECT_ARCHIVE_LIMIT")
                members[member.name] = member
            mm = members.get("source-objects/manifest.json")
            if mm is None or not mm.isfile() or mm.size > MAX_MANIFEST:
                raise ValueError("OBJECT_ARCHIVE_MANIFEST_INVALID")
            raw = tar.extractfile(mm).read(MAX_MANIFEST + 1)
            manifest = mat.parse_unique_json(raw)
            pins = manifest_pins(manifest, expected_root)
            expected = {"source-objects": "directory", "source-objects/manifest.json": "file"}
            for row in manifest["repositories"]:
                prefix = "source-objects/" + row["objects_dir"]
                expected[prefix] = "directory"
                for record in row["files"]:
                    expected[prefix + "/" + record["name"]] = "file"
            if set(members) != set(expected) or any(
                (members[n].isdir()) != (k == "directory") for n, k in expected.items()
            ):
                raise ValueError("OBJECT_ARCHIVE_MEMBER_SET_MISMATCH")
            for row in manifest["repositories"]:
                directory = scratch / row["objects_dir"]
                directory.mkdir()
                for record in row["files"]:
                    name = "source-objects/" + row["objects_dir"] + "/" + record["name"]
                    member = members[name]
                    if member.size != record["size"]:
                        raise ValueError("OBJECT_ARCHIVE_MEMBER_SIZE_MISMATCH")
                    f = directory / record["name"]
                    with f.open("xb") as out, tar.extractfile(member) as inp:
                        shutil.copyfileobj(inp, out)
                    if f.stat().st_size != record["size"] or file_sha(f) != record["sha256"]:
                        raise ValueError("OBJECT_ARCHIVE_MEMBER_DIGEST_MISMATCH")
        stream.seek(0)
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected_sha:
            raise ValueError("ARCHIVE_CHANGED_DURING_READ")
        rows = {r["path"]: r for r in manifest["repositories"]}
        workspace = dest / "workspace"

        def checkout(path, url, pin):
            rel = "." if path == workspace else path.relative_to(workspace).as_posix()
            row = rows.get(rel)
            if row is None or (row["pin"], row["source_url"]) != (pin, url):
                raise mat.BundleError("OBJECT_TRANSPORT_AUTHORITY_MISMATCH")
            src = scratch / row["objects_dir"]
            bare = scratch / (row["objects_dir"] + ".git")
            local_git("init", "--bare", "--template=", bare)
            for f in sorted(src.iterdir()):
                shutil.copyfile(f, bare / "objects/pack" / f.name)
            (bare / "shallow").write_text(pin + "\n")
            local_git("--git-dir", bare, "update-ref", "--no-deref", "HEAD", pin)
            local_git("--git-dir", bare, "fsck", "--full", "--no-reflogs")
            if local_git("--git-dir", bare, "rev-parse", "HEAD^{tree}") != row["tree"]:
                raise mat.BundleError("OBJECT_TRANSPORT_TREE_MISMATCH")
            local_git("clone", "--no-checkout", "--no-hardlinks", "--no-tags", bare, path)
            local_git("-C", path, "remote", "set-url", "origin", url)
            local_git("-C", path, "checkout", "--detach", pin)
            if local_git("-C", path, "rev-parse", "HEAD") != pin or local_git("-C", path, "status", "--porcelain"):
                raise mat.BundleError("OBJECT_TRANSPORT_CHECKOUT_MISMATCH")
            if rel == ".":
                locked, current = mat.resolve_release_lock(path)
                if (
                    mat.validate_pins(locked) != pins
                    or current["lock_sha256"] != manifest["release_source_lock_sha256"]
                ):
                    raise mat.BundleError("OBJECT_TRANSPORT_COMMITTED_LOCK_MISMATCH")

        return mat._materialize(
            dest,
            raw_json(pins),
            list(pins["projects"]),
            checkout=checkout,
            transport_provenance={"schema": SCHEMA, "archive_sha256": expected_sha, "local_only": True},
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    p = sub.add_parser("pack")
    p.add_argument("--bundle", type=Path, required=True)
    p.add_argument("--destination", type=Path, required=True)
    r = sub.add_parser("restore")
    r.add_argument("--archive", type=Path, required=True)
    r.add_argument("--expected-sha256", required=True)
    r.add_argument("--expected-root", required=True)
    r.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = (
            pack(args.bundle, args.destination)
            if args.action == "pack"
            else restore(args.archive, args.expected_sha256, args.expected_root, args.destination)
        )
    except (
        ValueError,
        mat.BundleError,
        OSError,
        subprocess.SubprocessError,
        tarfile.TarError,
        EOFError,
        configparser.Error,
    ) as exc:
        error = (
            str(exc)
            if isinstance(exc, (ValueError, mat.BundleError)) and re.fullmatch(r"[A-Z0-9_]+", str(exc))
            else "OBJECT_TRANSPORT_BLOCKED"
        )
        print(json.dumps({"state": "INCOMPLETE", "reason": error, "runtime_verified": False}))
        return 2
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
