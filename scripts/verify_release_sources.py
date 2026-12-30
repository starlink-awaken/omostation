#!/usr/bin/env python3
"""Read-only OMOStation source checkout/provenance diagnostic (no deploy actions).

Uses the checkout's own .gitmodules declarations; never clones/fetches, writes Git,
prints raw remote URLs, loads runtime models, or changes any service. A source-pin
match is not a runtime or deployment pass.
"""

from __future__ import annotations

import argparse
import configparser
import json
import os
import re
import subprocess
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

SHA = re.compile(r"^[0-9a-f]{40}$")
HUB_ID = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
ROOT_ID = "starlink-awaken/omostation"


def git(path: Path, *args: str) -> tuple[int, str]:
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"}
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        env.pop(key, None)
    try:
        p = subprocess.run(
            ["git", "--no-optional-locks", "-C", str(path), *args], capture_output=True, text=True, timeout=15, env=env
        )
    except (OSError, subprocess.SubprocessError):
        return -1, ""
    return p.returncode, p.stdout.strip()


def hub_id(url: str) -> str | None:
    if url.startswith("git@github.com:"):
        name = url.split(":", 1)[1]
    else:
        try:
            parsed = urlsplit(url)
            if parsed.scheme not in {"https", "http", "ssh"} or parsed.hostname != "github.com":
                return None
            name = parsed.path.strip("/")
        except ValueError:
            return None
    name = name.removesuffix(".git").strip("/")
    return name.lower() if HUB_ID.fullmatch(name) else None


def declarations(root: Path) -> dict[str, str]:
    cfg = configparser.ConfigParser(interpolation=None, strict=True)
    with (root / ".gitmodules").open(encoding="utf-8") as f:
        cfg.read_file(f)
    rows = {}
    for section in cfg.sections():
        if not section.startswith('submodule "'):
            continue
        rel = cfg.get(section, "path")
        path = Path(rel)
        repo = hub_id(cfg.get(section, "url"))
        if path.is_absolute() or ".." in path.parts or not rel.startswith("projects/") or not repo or rel in rows:
            raise ValueError("invalid or duplicate project declaration")
        rows[rel] = repo
    return rows


def gitlinks(root: Path) -> dict[str, str]:
    rc, out = git(root, "ls-tree", "-r", "-z", "HEAD")
    if rc != 0:
        raise ValueError("root git tree unavailable")
    result = {}
    for row in out.split("\0"):
        if not row:
            continue
        meta, rel = row.split("\t", 1)
        mode, _, sha = meta.split()
        if mode == "160000":
            result[rel] = sha
    return result


def observe(root: Path, rel: str, repo: str, pin: str | None) -> dict:
    path = root if rel == "." else root / rel
    result = {"path": rel, "repository": repo, "expected_sha": pin, "observed_sha": None}
    if not path.resolve().is_relative_to(root.resolve()):
        return {**result, "status": "OUTSIDE_ROOT"}
    if not path.exists():
        return {**result, "status": "ABSENT"}
    rc, top = git(path, "rev-parse", "--show-toplevel")
    if rc != 0 or Path(top).resolve() != path.resolve():
        return {**result, "status": "NOT_OWN_GIT_ROOT"}
    rc, origin = git(path, "remote", "get-url", "origin")
    if rc != 0 or hub_id(origin) != repo:
        return {**result, "status": "WRONG_OR_UNKNOWN_REPOSITORY"}
    rc, head = git(path, "rev-parse", "HEAD")
    if rc != 0 or not SHA.fullmatch(head):
        return {**result, "status": "HEAD_UNAVAILABLE"}
    result["observed_sha"] = head
    rc, dirty = git(path, "status", "--porcelain", "--untracked-files=normal")
    if rc != 0:
        return {**result, "status": "DIRTY_STATE_UNVERIFIED"}
    result["dirty"] = bool(dirty)
    if dirty:
        return {**result, "status": "DIRTY"}
    if not pin:
        return {**result, "status": "OBSERVED_UNPINNED"}
    if head != pin:
        return {**result, "status": "PIN_MISMATCH"}
    return {**result, "status": "PIN_MATCH"}


def path_sources(root: Path, rows: dict) -> list[dict]:
    """Observe declared uv path dependencies without installing or resolving extras."""
    result = []
    for rel, row in rows.items():
        if row.get("status") not in {"PIN_MATCH", "OBSERVED_UNPINNED", "PIN_MISMATCH", "DIRTY"}:
            continue
        project = root / rel
        config = project / "pyproject.toml"
        if not config.is_file():
            continue
        try:
            data = tomllib.loads(config.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            result.append({"project": rel, "status": "PYPROJECT_UNREADABLE"})
            continue
        sources = data.get("tool", {}).get("uv", {}).get("sources", {})
        for package, entries in sources.items():
            for source in entries if isinstance(entries, list) else [entries]:
                if not isinstance(source, dict) or not isinstance(source.get("path"), str):
                    continue
                path = (project / source["path"]).resolve()
                entry = {"project": rel, "package": package}
                if not path.is_relative_to(root):
                    result.append({**entry, "status": "OUTSIDE_ROOT"})
                    continue
                target = str(path.relative_to(root))
                owner = max(
                    (p for p in rows if p != "." and (target == p or target.startswith(p + "/"))), key=len, default=None
                )
                result.append(
                    {
                        **entry,
                        "target": target,
                        "owner": owner,
                        "status": ("SOURCE_PATH_PRESENT" if path.exists() else "SOURCE_PATH_ABSENT"),
                        "owner_status": rows[owner]["status"] if owner else None,
                    }
                )
    return result


def inventory(root: Path, pinned: dict | None = None, required: list[str] | None = None) -> dict:
    root = root.resolve()
    declared = declarations(root)
    links = gitlinks(root)
    pinmap = pinned or {}
    if any(key not in declared for key in pinmap.get("projects", {})):
        raise ValueError("unknown project in supplied pin map")
    for pin in [pinmap.get("root"), *pinmap.get("projects", {}).values()]:
        if pin is not None and (not isinstance(pin, str) or not SHA.fullmatch(pin)):
            raise ValueError("pin must be a full SHA-1")
    required = required or list(declared)
    if any(path not in declared for path in required):
        raise ValueError("unknown required project")
    root_row = observe(root, ".", ROOT_ID, pinmap.get("root"))
    rows = {}
    for rel, repo in declared.items():
        supplied = pinmap.get("projects", {}).get(rel)
        link = links.get(rel)
        if link and supplied and supplied != link:
            raise ValueError("supplied pin conflicts with root gitlink")
        rows[rel] = {
            **observe(root, rel, repo, supplied or link),
            "layout": "GITLINK" if link else "DETACHED_DECLARATION",
        }
    deps = path_sources(root, rows)
    # Full deploy readiness requires the declared dependency closure, not just a list of
    # repositories. Mark explicit required-source path gaps; optional/extras still need review.
    closure = set(required)
    while True:
        added = {x["owner"] for x in deps if x["project"] in closure and x.get("owner")} - closure
        if not added:
            break
        closure.update(added)
    relevant = [x for x in deps if x["project"] in closure]
    unresolved = [
        x
        for x in relevant
        if x["status"] != "SOURCE_PATH_PRESENT" or (x.get("owner") and x["owner_status"] != "PIN_MATCH")
    ]
    ready = (
        root_row["status"] == "PIN_MATCH"
        and all(rows[rel]["status"] == "PIN_MATCH" for rel in closure)
        and not unresolved
    )
    return {
        "schema": "omostation-source-inventory/v1",
        "generated_at": datetime.now(UTC).isoformat(),
        "authorization": "READ_ONLY_NOT_DEPLOYMENT",
        "root": root_row,
        "declared_projects": len(declared),
        "tracked_gitlinks": len(links),
        "required": required,
        "declared_path_closure": sorted(closure),
        "projects": list(rows.values()),
        "declared_uv_path_sources": deps,
        "required_source_path_gaps": unresolved,
        "source_pin_check": "MATCH_SELECTED_SCOPE" if ready else "INCOMPLETE",
        "runtime_verified": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="Existing root checkout")
    parser.add_argument("--pins", type=Path, help="Explicit reviewed JSON {root: SHA, projects: {path: SHA}}")
    parser.add_argument("--require", action="append", help="Required repository path; repeat (default all)")
    args = parser.parse_args()
    try:
        pins = json.loads(args.pins.read_text(encoding="utf-8")) if args.pins else None
        if pins is not None and (not isinstance(pins, dict) or not isinstance(pins.get("projects", {}), dict)):
            raise ValueError("invalid pin map shape")
        report = inventory(args.root, pins, args.require)
    except (OSError, ValueError, TypeError, configparser.Error) as exc:
        # Do not echo potentially credential-containing config or exception text.
        print(
            json.dumps(
                {
                    "schema": "omostation-source-inventory/v1",
                    "source_pin_check": "ERROR",
                    "runtime_verified": False,
                    "error_type": type(exc).__name__,
                }
            )
        )
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["source_pin_check"] == "MATCH_SELECTED_SCOPE" else 2


if __name__ == "__main__":
    raise SystemExit(main())
