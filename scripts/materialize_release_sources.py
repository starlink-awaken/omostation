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
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT_URL = "https://github.com/starlink-awaken/omostation.git"
SHA = re.compile(r"^[0-9a-f]{40}$")
AUTHORITY = re.compile(r"^https://github\.com/starlink-awaken/[A-Za-z0-9_.-]+\.git$")
PROJECT = re.compile(r"^projects/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*$")


class BundleError(RuntimeError):
    pass


def require_sha(value: object) -> str:
    if not isinstance(value, str) or not SHA.fullmatch(value):
        raise BundleError("PIN_INVALID")
    return value


def validate_pins(raw: bytes) -> dict:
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
            ["git", "-c", f"core.hooksPath={os.devnull}", *args],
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


def declarations(root: Path, pins: dict[str, str]) -> dict[str, str]:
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
    if set(declared) != set(pins):
        raise BundleError("PINS_NOT_DECLARED")
    return declared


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


def materialize(destination: Path, raw_pins: bytes, required: list[str]) -> dict:
    pins = validate_pins(raw_pins)
    if not required or any(r not in pins["projects"] for r in required):
        raise BundleError("REQUIRED_PIN_MISSING")
    # mkdir is a no-clobber reservation; consumers must require the READY receipt.
    destination = destination.absolute()
    if destination.parent.resolve() != destination.parent or destination.is_symlink():
        raise BundleError("DESTINATION_NOT_CANONICAL")
    destination.mkdir(exist_ok=False)
    root = destination / "workspace"
    digest = hashlib.sha256(raw_pins).hexdigest()
    report = {
        "schema": "omo-source-materialization/v1",
        "manifest_sha256": digest,
        "scope": sorted(set(required)),
        "root_pin": pins["root"],
        "state": "INCOMPLETE",
        "runtime_verified": False,
        "production_release": False,
        "worker_clone_ready": False,
        "repos": [],
    }
    pinfile = destination / "review-pins.json"
    try:
        with pinfile.open("xb") as f:
            f.write(raw_pins)
        checkout_exact(root, ROOT_URL, pins["root"])
        urls = declarations(root, pins["projects"])
        # Existing gitlinks need legacy handling, not accidental shadowing.
        index = git(root, "ls-files", "--stage")
        links = {line.split("\t", 1)[1] for line in index.splitlines() if line.startswith("160000 ") and "\t" in line}
        if links.intersection(pins["projects"]):
            raise BundleError("LEGACY_GITLINK_PROFILE_REQUIRES_NATIVE_CONTRACT")
        for rel, sha in sorted(pins["projects"].items()):
            dest = root / rel
            if not dest.resolve().is_relative_to(root.resolve()) or dest.exists() or dest.is_symlink():
                raise BundleError("PROJECT_DESTINATION_COLLISION")
            dest.parent.mkdir(parents=True, exist_ok=True)
            checkout_exact(dest, urls[rel], sha)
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
        report["state"] = "SOURCE_READY"
        write_exclusive(destination / "receipt.json", report)
        # A ready marker never makes operational claims or overwrites an existing file.
        write_exclusive(
            destination / "READY.json",
            {
                "schema": report["schema"],
                "state": "SOURCE_READY",
                "manifest_sha256": digest,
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


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pins", type=Path, required=True)
    p.add_argument("--destination", type=Path, required=True)
    p.add_argument("--require", action="append", required=True)
    a = p.parse_args()
    try:
        receipt = materialize(a.destination.absolute(), a.pins.read_bytes(), a.require)
    except (BundleError, OSError) as exc:
        print(
            json.dumps(
                {
                    "state": "INCOMPLETE",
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
