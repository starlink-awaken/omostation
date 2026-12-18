"""Safe migration inventory/copy for decoupling runtime state from omostation repo.

Source repo/workspace -> user home:
  .omo       -> <home>/.omo
  runtime    -> <home>/runtime
  docs       -> optional --include-docs -> <home>/docs
  projects   -> never copied; reported for external-write-roots registry

Dry-run is default. Apply is copy-only, never deletes source, never overwrites
existing target files, and writes a manifest with counts and hashes.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from omostation_home import docs_root as default_docs_root, init_home

MIGRATION_SOURCES = {
    ".omo": ".omo",
    "runtime": "runtime",
}
OPTIONAL_SOURCES = {
    "docs": "docs",
}


def _dir_stats(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"exists": False, "files": 0, "dirs": 0, "bytes": 0}
    files = 0
    dirs = 0
    total = 0
    for root, dirnames, filenames in os.walk(path, followlinks=False):
        dirs += len(dirnames)
        for name in filenames:
            fp = Path(root) / name
            try:
                if fp.is_symlink():
                    continue
                total += fp.stat().st_size
                files += 1
            except OSError:
                continue
    return {"exists": True, "files": files, "dirs": dirs, "bytes": total}


def _hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _file_entries(src: Path) -> list[tuple[str, Path]]:
    out: list[tuple[str, Path]] = []
    if not src.exists():
        return out
    for root, dirnames, filenames in os.walk(src, followlinks=False):
        dirnames.sort()
        for name in sorted(filenames):
            fp = Path(root) / name
            rel = str(fp.relative_to(src))
            out.append((rel, fp))
    return out


def build_plan(source: str | Path, target_home: str | Path, *, include_docs: bool = False,
               docs_target: str | Path | None = None,
               hash_files: bool = False) -> dict[str, Any]:
    src = Path(source).expanduser().absolute()
    home = Path(target_home).expanduser().absolute()
    if not src.is_dir():
        raise RuntimeError(f"migration source is not a directory: {src}")
    sources: dict[str, str] = dict(MIGRATION_SOURCES)
    docs_dst_abs: Path | None = None
    if include_docs:
        sources.update(OPTIONAL_SOURCES)
        base_docs = Path(docs_target).expanduser().absolute() if docs_target else default_docs_root() / "omostation"
        docs_dst_abs = base_docs
    items: list[dict[str, Any]] = []
    conflicts: list[str] = []
    files_manifest: list[dict[str, Any]] = []
    for src_rel, dst_rel in sources.items():
        src_path = src / src_rel
        dst_path = docs_dst_abs if (src_rel == "docs" and docs_dst_abs is not None) else home / dst_rel
        stats = _dir_stats(src_path)
        entries = _file_entries(src_path)
        for rel, fp in entries:
            target_file = dst_path / rel
            exists = target_file.exists()
            if exists:
                conflicts.append(str(target_file))
            entry: dict[str, Any] = {
                "source": str(fp), "target": str(target_file),
                "relative": f"{dst_rel}/{rel}", "size": fp.stat().st_size if fp.exists() and not fp.is_symlink() else 0,
                "is_symlink": fp.is_symlink(),
                "exists": exists,
            }
            if hash_files and fp.is_file() and not fp.is_symlink():
                entry["sha256"] = _hash_file(fp)
            files_manifest.append(entry)
        items.append({
            "name": src_rel, "source": str(src_path), "target": str(dst_path),
            "stats": stats, "file_count": len(entries),
        })
    projects_path = src / "projects"
    projects = []
    if projects_path.is_dir():
        for child in sorted(projects_path.iterdir())[:200]:
            if child.is_dir() and not child.name.startswith("."):
                projects.append(child.name)
    return {
        "schema": "omostation-migration-plan/v1",
        "source": str(src),
        "target_home": str(home),
        "include_docs": include_docs,
        "docs_target": str(docs_dst_abs) if docs_dst_abs else None,
        "items": items,
        "conflicts_count": len(conflicts),
        "conflicts_sample": conflicts[:100],
        "files": files_manifest,
        "projects_detected": projects,
        "projects_policy": "not copied; register external project roots in external-write-roots.yaml",
        "dry_run": True,
    }


def apply_plan(plan: dict[str, Any], *, backup: bool = True) -> dict[str, Any]:
    home = Path(plan["target_home"])
    copied = 0
    skipped = 0
    errors: list[str] = []
    manifest_entries: list[dict[str, Any]] = []
    for entry in plan.get("files", []):
        src = Path(entry["source"])
        dst = Path(entry["target"])
        if dst.exists():
            skipped += 1
            manifest_entries.append({**entry, "result": "skipped_exists"})
            continue
        try:
            if src.is_symlink():
                dst.parent.mkdir(parents=True, exist_ok=True)
                if not dst.exists():
                    os.symlink(os.readlink(src), dst)
            else:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
            src_sha = _hash_file(src) if src.is_file() and not src.is_symlink() else None
            dst_sha = _hash_file(dst) if dst.is_file() and not dst.is_symlink() else None
            if src_sha and dst_sha and src_sha != dst_sha:
                errors.append(f"hash mismatch after copy: {src} -> {dst}")
                manifest_entries.append({**entry, "result": "hash_mismatch",
                                         "source_sha256": src_sha, "sha256": dst_sha})
                continue
            copied += 1
            manifest_entries.append({**entry, "result": "copied",
                                     "source_sha256": src_sha, "sha256": dst_sha})
        except Exception as exc:
            errors.append(f"{src} -> {dst}: {exc}")
            manifest_entries.append({**entry, "result": "error", "error": str(exc)})
    # Seed missing home dirs/templates after copying so a source registry file
    # is not blocked by the empty init template.
    init_home(home=str(home))
    manifest_path = None
    if backup:
        bdir = home / "backups"
        bdir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        manifest_path = bdir / f"migration-{ts}.json"
        manifest_path.write_text(json.dumps({
            "schema": "omostation-migration-manifest/v1",
            "source": plan.get("source"),
            "target_home": str(home),
            "copied": copied, "skipped": skipped, "errors": errors,
            "entries": manifest_entries,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": not errors, "copied": copied, "skipped": skipped, "errors": errors,
            "manifest": str(manifest_path) if manifest_path else None,
            "source_untouched": True}


def verify_plan(plan: dict[str, Any]) -> dict[str, Any]:
    """Read-only source/target consistency check for a migration plan."""
    checked = 0
    missing: list[str] = []
    mismatched: list[dict[str, str]] = []
    for entry in plan.get("files", []):
        src = Path(entry["source"])
        dst = Path(entry["target"])
        checked += 1
        if not dst.exists():
            missing.append(str(dst))
            continue
        if not src.exists():
            continue
        if src.is_symlink() or dst.is_symlink():
            if os.readlink(src) != os.readlink(dst) if src.is_symlink() and dst.is_symlink() else True:
                mismatched.append({"source": str(src), "target": str(dst), "reason": "symlink"})
            continue
        if src.is_file() and dst.is_file():
            s_sha = _hash_file(src)
            d_sha = _hash_file(dst)
            if s_sha != d_sha:
                mismatched.append({"source": str(src), "target": str(dst),
                                   "source_sha256": s_sha, "target_sha256": d_sha})
    return {"ok": not missing and not mismatched, "checked": checked,
            "missing_count": len(missing), "mismatched_count": len(mismatched),
            "missing_sample": missing[:20], "mismatched": mismatched[:20]}


def cutover(plan: dict[str, Any], *, legacy_symlink: bool = False) -> dict[str, Any]:
    """Copy + verify, then move legacy source dirs into user-home backup.

    Destructive source removal happens only after apply and verify succeed.
    Projects are never copied or moved; docs only when include_docs was set.
    """
    applied = apply_plan(plan, backup=True)
    if not applied.get("ok"):
        return {"ok": False, "stage": "apply", "applied": applied}
    verified = verify_plan(plan)
    if not verified.get("ok"):
        return {"ok": False, "stage": "verify", "verified": verified, "applied": applied}
    src = Path(plan["source"]).expanduser().absolute()
    home = Path(plan["target_home"]).expanduser().absolute()
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_dir = home / "backups" / f"legacy-source-{ts}"
    backup_dir.mkdir(parents=True, exist_ok=True)
    names = [".omo", "runtime"] + (["docs"] if plan.get("include_docs") else [])
    moved: list[dict[str, str]] = []
    for name in names:
        src_path = src / name
        if not src_path.exists():
            continue
        dst_path = backup_dir / name
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src_path), str(dst_path))
        entry = {"name": name, "from": str(src_path), "backup": str(dst_path)}
        if legacy_symlink:
            target = home / name
            if target.exists():
                os.symlink(str(target), str(src_path))
                entry["symlink"] = str(target)
        moved.append(entry)
    manifest = home / "backups" / f"cutover-{ts}.json"
    manifest.write_text(json.dumps({
        "schema": "omostation-cutover-manifest/v1",
        "source": str(src), "target_home": str(home),
        "verified": verified, "applied": applied, "moved": moved,
        "backup_dir": str(backup_dir), "legacy_symlink": legacy_symlink,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "stage": "cutover", "moved": moved,
            "backup_dir": str(backup_dir), "manifest": str(manifest),
            "applied": applied, "verified": verified}
