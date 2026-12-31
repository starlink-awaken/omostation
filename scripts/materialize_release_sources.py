#!/usr/bin/env python3
"""Materialize an immutable, explicitly reviewed OMOStation source-only bundle.

No service install, launch, deployment or live state mutation. Only fresh,
exclusive destination containers. The root's existing verifier remains the
source-closure judge; READY is a source receipt, not operational acceptance.
"""

from __future__ import annotations

import argparse
import configparser
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

ROOT_URL = "https://github.com/starlink-awaken/omostation.git"
LOCK_PATH = "scripts/release-source-lock.json"
LOCK_SCHEMA = "omo-release-source-lock/v1"
SHA = re.compile(r"^[0-9a-f]{40}$")
AUTHORITY = re.compile(r"^https://github\.com/starlink-awaken/[A-Za-z0-9_.-]+\.git$")
PROJECT = re.compile(r"^projects/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*$")


class BundleError(RuntimeError):
    pass


def require_sha(value: object) -> str:
    if not isinstance(value, str) or not SHA.fullmatch(value):
        raise BundleError("PIN_INVALID")
    return value


def parse_unique_json(raw: bytes) -> object:
    try:

        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise BundleError("PIN_MANIFEST_DUPLICATE_KEY")
                result[key] = value
            return result

        data = json.loads(raw, object_pairs_hook=unique)
    except (UnicodeError, ValueError) as exc:
        raise BundleError("PIN_MANIFEST_INVALID") from exc
    return data


def validate_pins(raw: bytes) -> dict:
    data = parse_unique_json(raw)
    if not isinstance(data, dict) or set(data) != {"root", "projects"}:
        raise BundleError("PIN_MANIFEST_SHAPE")
    require_sha(data["root"])
    projects = data["projects"]
    if not isinstance(projects, dict) or not projects:
        raise BundleError("PIN_PROJECTS_EMPTY")
    for rel, pin in projects.items():
        if not isinstance(rel, str) or not PROJECT.fullmatch(rel) or any(s in {".", ".."} for s in rel.split("/")):
            raise BundleError("PIN_PATH_INVALID")
        require_sha(pin)
    if any(a != b and b.startswith(a + "/") for a in projects for b in projects):
        raise BundleError("PIN_PATH_OVERLAP")
    return data


def git_env() -> dict[str, str]:
    # Ignore ambient repository, config, template, extra-header and protocol
    # settings. Public HTTPS origins do not require inherited credentials.
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(
        GIT_TERMINAL_PROMPT="0",
        GIT_OPTIONAL_LOCKS="0",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
    )
    return env


def git(root: Path, *args: str, timeout: int = 120) -> str:
    try:
        result = subprocess.run(
            ["git", "-c", f"core.hooksPath={os.devnull}", "-c", "core.fsmonitor=false", *args],
            cwd=root,
            env=git_env(),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise BundleError("GIT_OPERATION_UNAVAILABLE") from exc
    if result.returncode:
        # Do not echo a remote URL or credentials from Git stderr.
        raise BundleError(f"GIT_{args[0].upper()}_FAILED")
    return result.stdout.strip()


def checkout_exact(path: Path, url: str, pin: str) -> None:
    require_sha(pin)
    if not AUTHORITY.fullmatch(url):
        raise BundleError("AUTHORITY_NOT_ALLOWED")
    path.mkdir(exist_ok=False)
    git(path, "init", "-q", "--template=")
    git(path, "remote", "add", "origin", url)
    git(path, "fetch", "--no-tags", "--depth=1", "origin", pin)
    git(path, "checkout", "--detach", pin)
    if git(path, "rev-parse", "HEAD") != pin:
        raise BundleError("PIN_MISMATCH")
    if git(path, "remote", "get-url", "origin") != url:
        raise BundleError("AUTHORITY_MISMATCH")
    if git(path, "status", "--porcelain"):
        raise BundleError("CHECKOUT_DIRTY")


def declarations(root: Path, pins: dict[str, str], *, require_all: bool = False) -> dict[str, str]:
    cfg = configparser.ConfigParser(strict=True, interpolation=None)
    # The authority is the committed root .gitmodules, not a mutable local
    # file or the caller's Git global configuration.
    authority_file = root / ".gitmodules"
    if not authority_file.is_file() or authority_file.is_symlink():
        raise BundleError("DECLARATIONS_UNAVAILABLE")
    tracked = git(root, "show", "HEAD:.gitmodules")
    if tracked != authority_file.read_text(encoding="utf-8").strip():
        raise BundleError("DECLARATIONS_NOT_COMMITTED")
    cfg.read_string(tracked)
    declared = {}
    seen = set()
    for section in cfg.sections():
        if not section.startswith('submodule "'):
            continue
        rel, url = cfg.get(section, "path"), cfg.get(section, "url")
        if rel in seen:
            raise BundleError("DUPLICATE_DECLARATION")
        seen.add(rel)
        if rel in pins:
            if not AUTHORITY.fullmatch(url):
                raise BundleError("AUTHORITY_NOT_ALLOWED")
            declared[rel] = url
    if require_all and seen != set(pins):
        raise BundleError("FULL_WORKTREE_PINS_REQUIRED")
    if set(declared) != set(pins):
        raise BundleError("PINS_NOT_DECLARED")
    return declared


def resolve_release_lock(root: Path) -> tuple[bytes, dict]:
    """Bind the committed release input lock to this exact clean root.

    This is a read-only input preflight, not a checkout/source inventory.
    The root object ID commits the child lock; it is never stored in that lock.
    """
    root = root.absolute()
    if not root.is_dir() or root.resolve() != root or git(root, "rev-parse", "--show-toplevel") != str(root):
        raise BundleError("LOCK_ROOT_MISMATCH")
    if git(root, "remote", "get-url", "origin") not in {ROOT_URL, ROOT_URL.removesuffix(".git")}:
        raise BundleError("LOCK_ROOT_AUTHORITY_MISMATCH")
    pin = require_sha(git(root, "rev-parse", "HEAD"))
    if git(root, "status", "--porcelain", "--untracked-files=normal"):
        raise BundleError("LOCK_ROOT_DIRTY")
    path = root / LOCK_PATH
    if not path.is_file() or path.is_symlink() or path.parent.is_symlink():
        raise BundleError("RELEASE_LOCK_UNAVAILABLE")
    raw = path.read_bytes()
    # Compare bytes actually parsed with the committed Git blob. This also
    # rejects local edits hidden by index flags such as assume-unchanged.
    blob = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
    if git(root, "rev-parse", f"{pin}:{LOCK_PATH}") != blob:
        raise BundleError("RELEASE_LOCK_NOT_COMMITTED")
    lock = parse_unique_json(raw)
    if not isinstance(lock, dict) or set(lock) != {"schema", "projects"} or lock["schema"] != LOCK_SCHEMA:
        raise BundleError("RELEASE_LOCK_SHAPE")
    # Reuse the existing pin schema and declaration/authority validator.
    manifest = (json.dumps({"root": pin, "projects": lock["projects"]}, sort_keys=True, indent=2) + "\n").encode()
    pins = validate_pins(manifest)
    urls = declarations(root, pins["projects"], require_all=True)
    index = git(root, "ls-tree", "-r", pin)
    if any(line.startswith("160000 ") for line in index.splitlines()):
        raise BundleError("LEGACY_GITLINK_PROFILE_REQUIRES_NATIVE_CONTRACT")
    if git(root, "rev-parse", "HEAD") != pin:
        raise BundleError("LOCK_ROOT_CHANGED")
    return manifest, {
        "schema": "omo-release-source-lock-preflight/v1",
        "state": "PIN_INPUTS_READY",
        "layout": "DETACHED_DECLARATIONS",
        "root_pin": pin,
        "lock_sha256": hashlib.sha256(raw).hexdigest(),
        "manifest_sha256": hashlib.sha256(manifest).hexdigest(),
        "declared_count": len(urls),
        "source_verification": "NOT_MEASURED",
        "runtime_verified": False,
        "worker_clone_ready": False,
        "production_release": False,
    }


def write_exclusive(path: Path, payload: dict) -> None:
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    tmp = Path(temporary)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, sort_keys=True, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.link(tmp, path)  # atomic no-overwrite publication
    finally:
        tmp.unlink(missing_ok=True)


def validate_proof(proof: object, pins: dict, required: list[str], urls: dict[str, str]) -> None:
    """Require a complete, exact receipt for all fetched repositories.

    No executable from the downloaded root is trusted to approve itself.
    """
    if not isinstance(proof, dict):
        raise BundleError("VERIFIER_INVALID_RECEIPT")
    if proof.get("source_pin_check") != "MATCH_SELECTED_SCOPE":
        raise BundleError("SOURCE_CLOSURE_INCOMPLETE")
    root = proof.get("root")
    closure = proof.get("declared_path_closure")
    checked_required = proof.get("required")
    projects = proof.get("projects")
    if (
        proof.get("schema") != "omostation-source-inventory/v1"
        or proof.get("authorization") != "READ_ONLY_NOT_DEPLOYMENT"
        or proof.get("runtime_verified") is not False
        or proof.get("required_source_path_gaps") != []
        or not isinstance(root, dict)
        or root.get("repository") != "starlink-awaken/omostation"
        or root.get("path") != "."
        or root.get("status") != "PIN_MATCH"
        or root.get("expected_sha") != pins["root"]
        or root.get("observed_sha") != pins["root"]
        or root.get("dirty") is not False
        or not isinstance(checked_required, list)
        or any(not isinstance(x, str) for x in checked_required)
        or sorted(checked_required) != sorted(set(required))
        or not isinstance(closure, list)
        or any(not isinstance(x, str) for x in closure)
        or len(closure) != len(set(closure))
        or not set(required).issubset(closure)
        or not set(closure).issubset(pins["projects"])
        or not isinstance(projects, list)
        or any(not isinstance(x, dict) or not isinstance(x.get("path"), str) for x in projects)
    ):
        raise BundleError("VERIFIER_INCOMPLETE_PROOF")
    rows = {row["path"]: row for row in projects}
    if len(rows) != len(projects):
        raise BundleError("VERIFIER_INCOMPLETE_PROOF")
    for path, pin in pins["projects"].items():
        row = rows.get(path)
        expected_repository = urls[path].removeprefix("https://github.com/").removesuffix(".git").lower()
        if (
            not row
            or row.get("expected_sha") != pin
            or row.get("observed_sha") != pin
            or row.get("repository") != expected_repository
            or row.get("status") != "PIN_MATCH"
            or row.get("layout") != "DETACHED_DECLARATION"
            or row.get("dirty") is not False
        ):
            raise BundleError("VERIFIER_INCOMPLETE_PROOF")


def validate_existing_worktree(root: Path, pin: str, destination: Path) -> Path:
    """Recognize a clean linked agent worktree; never alter its branch or root."""
    root = root.absolute()
    if not root.is_dir() or root.resolve() != root or not (root / ".git").is_file() or (root / ".git").is_symlink():
        raise BundleError("WORKTREE_NOT_CANONICAL_LINKED")
    if git(root, "rev-parse", "--show-toplevel") != str(root):
        raise BundleError("WORKTREE_ROOT_MISMATCH")
    gitdir = Path(git(root, "rev-parse", "--path-format=absolute", "--git-dir")).resolve()
    common = Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
    if gitdir == common or gitdir.parent != common / "worktrees":
        raise BundleError("WORKTREE_NOT_CANONICAL_LINKED")
    if destination.is_relative_to(root) or destination.is_relative_to(common):
        raise BundleError("RECEIPT_MUST_BE_OUTSIDE_WORKTREE_AND_GIT")
    branch = git(root, "symbolic-ref", "HEAD")
    if not branch.startswith("refs/heads/agent/"):
        raise BundleError("WORKTREE_AGENT_BRANCH_REQUIRED")
    records = git(root, "worktree", "list", "--porcelain", "-z").split("\0\0")
    expected = {f"worktree {root}", f"HEAD {pin}", f"branch {branch}"}
    if sum(expected.issubset(set(row.split("\0"))) for row in records) != 1:
        raise BundleError("WORKTREE_REGISTRATION_OR_PIN_MISMATCH")
    if git(root, "rev-parse", "HEAD") != pin:
        raise BundleError("WORKTREE_PIN_MISMATCH")
    if git(root, "remote", "get-url", "origin") != ROOT_URL:
        raise BundleError("WORKTREE_AUTHORITY_MISMATCH")
    if git(root, "status", "--porcelain", "--untracked-files=normal"):
        raise BundleError("WORKTREE_DIRTY")
    return gitdir


def preflight_projects(root: Path, projects: dict[str, str], *, existing: bool) -> None:
    """Check every destination before the first child is fetched."""
    index = git(root, "ls-files", "--stage", "-z")
    tracked = [
        (row.split("\t", 1)[0].split()[0], row.split("\t", 1)[1]) for row in index.split("\0") if row and "\t" in row
    ]
    links = {path for mode, path in tracked if mode == "160000"}
    if links.intersection(projects) or (existing and links):
        raise BundleError("LEGACY_GITLINK_PROFILE_REQUIRES_NATIVE_CONTRACT")
    for rel in sorted(projects):
        dest = root / rel
        cursor = root
        for part in Path(rel).parts[:-1]:
            cursor /= part
            if cursor.is_symlink() or (cursor.exists() and not cursor.is_dir()):
                raise BundleError("PROJECT_ANCESTOR_COLLISION")
        if (
            not dest.resolve().is_relative_to(root.resolve())
            or dest.exists()
            or dest.is_symlink()
            or any(path == rel or path.startswith(rel + "/") or rel.startswith(path + "/") for _, path in tracked)
        ):
            raise BundleError("PROJECT_DESTINATION_COLLISION")


@contextmanager
def composition_lock(gitdir: Path):
    """Serialize this source-only tool within the linked Git worktree metadata.

    This is not a native PASW/agent task lock. Keep the inode to avoid unlink
    races; flock releases on process exit, even after partial checkout.
    """
    try:
        import fcntl
    except ImportError as exc:
        raise BundleError("WORKTREE_COMPOSITION_LOCK_UNSUPPORTED") from exc
    if not hasattr(os, "O_NOFOLLOW"):
        raise BundleError("WORKTREE_COMPOSITION_LOCK_UNSUPPORTED")
    path = gitdir / "omo-source-composition.lock"
    try:
        fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    except OSError as exc:
        raise BundleError("WORKTREE_COMPOSITION_LOCK_UNAVAILABLE") from exc
    try:
        mode = os.fstat(fd)
        if not stat.S_ISREG(mode.st_mode) or mode.st_nlink != 1:
            raise BundleError("WORKTREE_COMPOSITION_LOCK_INVALID")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise BundleError("WORKTREE_COMPOSITION_BUSY") from exc
        yield
    finally:
        os.close(fd)


def materialize(destination: Path, raw_pins: bytes, required: list[str], *, worktree: Path | None = None) -> dict:
    if worktree is None:
        return _materialize(destination, raw_pins, required)
    pins = validate_pins(raw_pins)
    if not required or any(r not in pins["projects"] for r in required):
        raise BundleError("REQUIRED_PIN_MISSING")
    gitdir = validate_existing_worktree(worktree.absolute(), pins["root"], destination.absolute())
    with composition_lock(gitdir):
        return _materialize(destination, raw_pins, required, worktree=worktree)


def _materialize(destination: Path, raw_pins: bytes, required: list[str], *, worktree: Path | None = None,
                 checkout=None, transport_provenance: dict | None = None) -> dict:
    pins = validate_pins(raw_pins)
    if not required or any(r not in pins["projects"] for r in required):
        raise BundleError("REQUIRED_PIN_MISSING")
    if (checkout is None) != (transport_provenance is None):
        raise BundleError("OFFLINE_TRANSPORT_PROVENANCE_REQUIRED")
    if checkout is not None and (
        worktree is not None or not isinstance(transport_provenance, dict)
        or set(transport_provenance) != {"schema", "archive_sha256", "local_only"}
        or transport_provenance.get("schema") != "omo-source-objects-minimal/v1"
        or transport_provenance.get("local_only") is not True
        or not isinstance(transport_provenance.get("archive_sha256"), str)
        or not re.fullmatch(r"[0-9a-f]{64}", transport_provenance["archive_sha256"])
    ):
        raise BundleError("OFFLINE_TRANSPORT_REQUIRES_FRESH_RECEIPT")
    checkout = checkout or checkout_exact
    # mkdir is a no-clobber reservation; consumers must require the READY receipt.
    destination = destination.absolute()
    if destination.parent.resolve() != destination.parent or destination.is_symlink():
        raise BundleError("DESTINATION_NOT_CANONICAL")
    root = worktree.absolute() if worktree is not None else destination / "workspace"
    if worktree is not None:
        validate_existing_worktree(root, pins["root"], destination)
    destination.mkdir(exist_ok=False)
    digest = hashlib.sha256(raw_pins).hexdigest()
    report = {
        "schema": "omo-source-materialization/v1",
        "manifest_sha256": digest,
        "scope": sorted(set(required)),
        "root_pin": pins["root"],
        **(
            {"layout": "DETACHED_WORKTREE", "pasw_verified": False, "worktree_root": str(root)}
            if worktree is not None
            else {}
        ),
        "state": "INCOMPLETE",
        "runtime_verified": False,
        "production_release": False,
        "worker_clone_ready": False,
        "repos": [],
        **({"transport_provenance": transport_provenance} if transport_provenance is not None else {}),
    }
    pinfile = destination / "review-pins.json"
    try:
        with pinfile.open("xb") as f:
            f.write(raw_pins)
        if worktree is None:
            checkout(root, ROOT_URL, pins["root"])
        else:
            # Recheck after reservation, before any modifications.
            validate_existing_worktree(root, pins["root"], destination)
        urls = declarations(root, pins["projects"], require_all=worktree is not None)
        preflight_projects(root, pins["projects"], existing=worktree is not None)
        for rel, sha in sorted(pins["projects"].items()):
            dest = root / rel
            ancestor = root
            for part in Path(rel).parts[:-1]:
                ancestor /= part
                if ancestor.is_symlink() or (ancestor.exists() and not ancestor.is_dir()):
                    raise BundleError("PROJECT_ANCESTOR_COLLISION")
            if not dest.resolve().is_relative_to(root.resolve()) or dest.exists() or dest.is_symlink():
                raise BundleError("PROJECT_DESTINATION_COLLISION")
            dest.parent.mkdir(parents=True, exist_ok=True)
            checkout(dest, urls[rel], sha)
            report["repos"].append({"path": rel, "sha": sha, "state": "PIN_MATCH"})
        # Invoke only the verifier from the *invoking* trusted checkout.
        # The downloaded workspace is data, never an executable authority.
        verifier = Path(__file__).resolve().with_name("verify_release_sources.py")
        if not verifier.is_file() or verifier.is_symlink():
            raise BundleError("TRUSTED_VERIFIER_MISSING")
        cmd = [sys.executable, "-I", str(verifier), "--root", str(root), "--pins", str(pinfile)]
        for rel in sorted(set(required)):
            cmd += ["--require", rel]
        check = subprocess.run(cmd, cwd=root, env=git_env(), capture_output=True, text=True, timeout=180, check=False)
        try:
            verification = json.loads(check.stdout)
        except ValueError as exc:
            raise BundleError("VERIFIER_INVALID_RECEIPT") from exc
        report["verification"] = verification
        if check.returncode:
            raise BundleError("SOURCE_CLOSURE_INCOMPLETE")
        validate_proof(verification, pins, required, urls)
        if worktree is not None:
            validate_existing_worktree(root, pins["root"], destination)
        report["state"] = "SOURCE_READY"
        write_exclusive(destination / "receipt.json", report)
        # A ready marker never makes operational claims or overwrites an existing file.
        write_exclusive(
            destination / "READY.json",
            {
                "schema": report["schema"],
                "state": "SOURCE_READY",
                **(
                    {"layout": "DETACHED_WORKTREE", "pasw_verified": False, "worktree_root": str(root)}
                    if worktree is not None
                    else {}
                ),
                "manifest_sha256": digest,
                "root_pin": pins["root"],
                "runtime_verified": False,
                "worker_clone_ready": False,
                "production_release": False,
            },
        )
        return report
    except (BundleError, OSError, ValueError, configparser.Error, subprocess.SubprocessError) as exc:
        report["state"] = "INCOMPLETE"
        if isinstance(exc, BundleError):
            report["reason"] = str(exc)
        else:
            report["reason"] = type(exc).__name__
        # Retain partial, exclusively created review root for evidence; never erase.
        try:
            write_exclusive(destination / "failure.json", report)
        except OSError:
            pass
        raise BundleError(report["reason"]) from exc


def validate_ci_context(preflight: dict, required_root: str, run_id: str, run_attempt: str) -> None:
    if (not SHA.fullmatch(required_root) or preflight.get("root_pin") != required_root
            or not re.fullmatch(r"[1-9][0-9]*", run_id)
            or not re.fullmatch(r"[1-9][0-9]*", run_attempt)):
        raise BundleError("CI_SOURCE_CONTEXT_MISMATCH")


def bind_ci_source_proof(
    destination: Path, preflight: dict, required_root: str, run_id: str, run_attempt: str,
) -> dict:
    """Bind a full source-only receipt to an exact CI run; no live readiness claims.

    Read back separately using the trusted invoking checkout's verifier. Only the
    small evidence files (never the downloaded source) are meant for CI artifacts.
    """
    validate_ci_context(preflight, required_root, run_id, run_attempt)
    pinfile = destination / "review-pins.json"
    pins_raw = pinfile.read_bytes()
    pins = validate_pins(pins_raw)
    digest = hashlib.sha256(pins_raw).hexdigest()
    required = sorted(pins["projects"])
    receipt_raw = (destination / "receipt.json").read_bytes()
    receipt = parse_unique_json(receipt_raw)
    ready_raw = (destination / "READY.json").read_bytes()
    ready = parse_unique_json(ready_raw)
    if (pins["root"] != required_root or digest != preflight.get("manifest_sha256")
            or preflight.get("declared_count") != len(required)
            or preflight.get("schema") != "omo-release-source-lock-preflight/v1"
            or preflight.get("state") != "PIN_INPUTS_READY"
            or preflight.get("source_verification") != "NOT_MEASURED"
            or any(preflight.get(flag) is not False for flag in (
                "runtime_verified", "worker_clone_ready", "production_release"))
            or not re.fullmatch(r"[0-9a-f]{64}", str(preflight.get("lock_sha256", "")))
            or not isinstance(receipt, dict) or not isinstance(ready, dict)):
        raise BundleError("CI_SOURCE_RECEIPT_MISMATCH")
    for row in (receipt, ready):
        if (row.get("schema") != "omo-source-materialization/v1"
                or row.get("state") != "SOURCE_READY"
                or row.get("root_pin") != required_root
                or row.get("manifest_sha256") != digest
                or any(row.get(flag) is not False for flag in (
                    "runtime_verified", "worker_clone_ready", "production_release"))):
            raise BundleError("CI_SOURCE_RECEIPT_MISMATCH")
    if receipt.get("scope") != required:
        raise BundleError("CI_SOURCE_SCOPE_INCOMPLETE")
    rows = receipt.get("repos")
    if (not isinstance(rows, list) or len(rows) != len(required)
            or any(not isinstance(row, dict) for row in rows)
            or sorted(rows, key=lambda row: str(row.get("path"))) != [
                {"path": rel, "sha": pins["projects"][rel], "state": "PIN_MATCH"} for rel in required
            ]):
        raise BundleError("CI_SOURCE_SCOPE_INCOMPLETE")
    workspace = destination / "workspace"
    urls = declarations(workspace, pins["projects"], require_all=True)
    validate_proof(receipt.get("verification"), pins, required, urls)
    # Independent readback from the invoking checkout, never the fetched root.
    verifier = Path(__file__).resolve().with_name("verify_release_sources.py")
    if not verifier.is_file() or verifier.is_symlink():
        raise BundleError("TRUSTED_VERIFIER_MISSING")
    check = subprocess.run(
        [sys.executable, "-I", str(verifier), "--root", str(workspace), "--pins", str(pinfile)],
        cwd=workspace, env=git_env(), capture_output=True, text=True, timeout=180, check=False,
    )
    if check.returncode:
        raise BundleError("CI_SOURCE_READBACK_FAILED")
    inventory = parse_unique_json(check.stdout.encode("utf-8"))
    validate_proof(inventory, pins, required, urls)
    if inventory.get("tracked_gitlinks") != 0 or inventory.get("declared_projects") != len(required):
        raise BundleError("CI_SOURCE_SCOPE_INCOMPLETE")
    write_exclusive(destination / "ci-readback.json", inventory)
    write_exclusive(destination / "ci-preflight.json", preflight)
    proof = {
        "schema": "omo-ci-source-closure/v1",
        "state": "SOURCE_READY",
        "scope": "ALL_DECLARED_SOURCE_REPOS",
        "run_id": run_id,
        "run_attempt": run_attempt,
        "root_pin": required_root,
        "lock_sha256": preflight["lock_sha256"],
        "manifest_sha256": digest,
        "receipt_sha256": hashlib.sha256(receipt_raw).hexdigest(),
        "ready_sha256": hashlib.sha256(ready_raw).hexdigest(),
        "preflight_sha256": hashlib.sha256((destination / "ci-preflight.json").read_bytes()).hexdigest(),
        "readback_sha256": hashlib.sha256((destination / "ci-readback.json").read_bytes()).hexdigest(),
        "declared_count": len(required),
        "source_verification": "MATCH_SELECTED_SCOPE",
        "runtime_verified": False,
        "worker_clone_ready": False,
        "production_release": False,
    }
    write_exclusive(destination / "ci-proof.json", proof)
    return proof

def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--pins", type=Path)
    source.add_argument("--release-lock", action="store_true", help="bind the committed release lock to this exact invoking root")
    source.add_argument("--lock-preflight", action="store_true", help="read-only committed lock validation; no checkout")
    source.add_argument("--ci-closure", action="store_true", help="full locked source proof bound to the exact GitHub run and attempt")
    p.add_argument("--destination", type=Path)
    p.add_argument(
        "--worktree", type=Path, help="existing clean linked agent worktree; destination is a fresh receipt directory"
    )
    p.add_argument("--require", action="append")
    a = p.parse_args()
    if a.lock_preflight:
        if a.destination or a.require or a.worktree:
            p.error("--lock-preflight is read-only and takes no materialization arguments")
    elif not a.destination or (a.pins and not a.require):
        p.error("--destination is required; explicit --pins also requires --require")
    if a.ci_closure and (a.require or a.worktree):
        p.error("--ci-closure requires full locked scope in a fresh source bundle")
    source_attempted = False
    try:
        if a.lock_preflight or a.release_lock or a.ci_closure:
            raw_pins, preflight = resolve_release_lock(Path(__file__).resolve().parents[1])
            if a.lock_preflight:
                print(json.dumps(preflight))
                return 0
        else:
            raw_pins = a.pins.read_bytes()
        if a.ci_closure:
            context = (os.environ.get("EXPECTED_ROOT_SHA", ""), os.environ.get("GITHUB_RUN_ID", ""),
                       os.environ.get("GITHUB_RUN_ATTEMPT", ""))
            validate_ci_context(preflight, *context)
        required = a.require or sorted(validate_pins(raw_pins)["projects"])
        destination = a.destination.absolute()
        source_attempted = True
        receipt = materialize(destination, raw_pins, required, worktree=a.worktree)
        if a.ci_closure:
            print(json.dumps(bind_ci_source_proof(destination, preflight, *context)))
            return 0
    except (BundleError, OSError, ValueError, configparser.Error, subprocess.SubprocessError) as exc:
        print(
            json.dumps(
                {
                    "state": "INCOMPLETE",
                    **(
                        {"source_verification": "INCOMPLETE" if source_attempted else "NOT_MEASURED"}
                        if a.lock_preflight or a.ci_closure else {}
                    ),
                    "runtime_verified": False,
                    "worker_clone_ready": False,
                    "reason": str(exc) if isinstance(exc, BundleError) else type(exc).__name__,
                }
            )
        )
        return 2
    print(
        json.dumps(
            {
                "state": receipt["state"],
                **(
                    {"layout": "DETACHED_WORKTREE", "pasw_verified": False, "worktree_root": receipt["worktree_root"]}
                    if a.worktree is not None
                    else {}
                ),
                "repos": len(receipt["repos"]),
                "manifest_sha256": receipt["manifest_sha256"],
                "runtime_verified": False,
                "worker_clone_ready": False,
                "production_release": False,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
