"""External project registry helpers for omostation decoupling.

Projects are NOT copied into omostation; they remain independent git repos.
The user-home registry at <workspace>/.omo/_truth/registry/external-write-roots.yaml
stores their roots (id, path, optional root_env, kind, status).
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from omostation_home import projects_registry_path


def _yaml():
    try:
        import yaml
    except Exception as exc:  # pragma: no cover
        raise RuntimeError("PyYAML is required for projects commands") from exc
    return yaml

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
SCHEMA = "external-write-root-registry/v1"


def _registry_path(env: dict[str, str] | None = None, home: str | None = None) -> Path:
    e = dict(os.environ if env is None else env)
    if home:
        e["OMOSTATION_HOME"] = str(Path(home).expanduser().absolute())
    return projects_registry_path(e)


def load_registry(env: dict[str, str] | None = None, home: str | None = None) -> dict[str, Any]:
    path = _registry_path(env, home)
    if not path.exists():
        return {"schema": SCHEMA, "roots": [], "_path": str(path)}
    data = _yaml().safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise RuntimeError(f"invalid registry file: {path}")
    roots = data.get("roots")
    if roots is None:
        data["roots"] = []
    elif not isinstance(roots, list):
        raise RuntimeError(f"invalid roots list: {path}")
    data["_path"] = str(path)
    return data


def list_projects(env: dict[str, str] | None = None, home: str | None = None) -> dict[str, Any]:
    data = load_registry(env, home)
    out = []
    for root in data.get("roots", []):
        if not isinstance(root, dict):
            continue
        raw = root.get("path")
        path = Path(str(raw)).expanduser() if raw else None
        item = dict(root)
        item["resolved_path"] = str(path.absolute()) if path else None
        item["exists"] = bool(path and path.is_dir())
        out.append(item)
    return {"schema": SCHEMA, "path": data.get("_path"), "roots": out}


def register_project(
    project_id: str,
    path: str,
    *,
    root_env: str | None = None,
    kind: str = "project",
    status: str = "admitted",
    apply: bool = False,
    env: dict[str, str] | None = None,
    home: str | None = None,
) -> dict[str, Any]:
    e = dict(os.environ if env is None else env)
    if home:
        e["OMOSTATION_HOME"] = str(Path(home).expanduser().absolute())
    if not ID_RE.fullmatch(project_id):
        raise ValueError("project id must match [A-Za-z0-9][A-Za-z0-9_.-]*")
    target = Path(path).expanduser().absolute()
    if not target.is_dir():
        raise ValueError(f"project path does not exist or is not a directory: {target}")
    reg = load_registry(e, home)
    roots = reg.get("roots", [])
    for item in roots:
        if isinstance(item, dict) and item.get("id") == project_id:
            raise ValueError(f"project id already registered: {project_id}")
    entry: dict[str, Any] = {"id": project_id, "path": str(target), "kind": kind, "status": status}
    if root_env:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", root_env):
            raise ValueError("root_env must be an environment variable name")
        entry["root_env"] = root_env
    if not apply:
        return {"ok": True, "dry_run": True, "registry": reg["_path"], "entry": entry}
    pathobj = Path(reg["_path"])
    pathobj.parent.mkdir(parents=True, exist_ok=True)
    roots.append(entry)
    payload = {"schema": reg.get("schema", SCHEMA), "roots": roots}
    tmp = pathobj.with_suffix(pathobj.suffix + ".tmp")
    tmp.write_text(_yaml().safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8")
    os.replace(tmp, pathobj)
    return {"ok": True, "dry_run": False, "registry": str(pathobj), "entry": entry}


def resolve_project(project_id: str, env: dict[str, str] | None = None,
                    home: str | None = None) -> dict[str, Any]:
    data = list_projects(env, home)
    for item in data["roots"]:
        if item.get("id") == project_id:
            return item
    raise KeyError(f"project not registered: {project_id}")


def check_projects(env: dict[str, str] | None = None, home: str | None = None) -> dict[str, Any]:
    issues: list[dict[str, str]] = []
    try:
        data = list_projects(env, home)
    except Exception as exc:
        return {"ok": False, "registry": None, "count": 0, "issues": [
            {"code": "REGISTRY_INVALID", "detail": str(exc)}], "roots": []}
    seen_ids: set[str] = set()
    seen_paths: set[str] = set()
    for item in data.get("roots", []):
        rid = str(item.get("id") or "")
        if not ID_RE.fullmatch(rid):
            issues.append({"code": "INVALID_ID", "detail": rid})
        if rid in seen_ids:
            issues.append({"code": "DUPLICATE_ID", "detail": rid})
        seen_ids.add(rid)
        resolved = item.get("resolved_path") or ""
        if resolved in seen_paths:
            issues.append({"code": "DUPLICATE_PATH", "detail": resolved})
        seen_paths.add(resolved)
        if not item.get("exists"):
            issues.append({"code": "PATH_MISSING", "detail": f"{rid}:{resolved}"})
        if "root_env" in item and item.get("root_env"):
            import re as _re
            if not _re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", str(item["root_env"])):
                issues.append({"code": "INVALID_ROOT_ENV", "detail": f"{rid}:{item['root_env']}"})
    return {"ok": not issues, "registry": data.get("path"), "count": len(data.get("roots", [])),
            "issues": issues, "roots": data.get("roots", [])}


def scan_legacy_projects(code_root: str | Path, env: dict[str, str] | None = None,
                         home: str | None = None) -> dict[str, Any]:
    root = Path(code_root).expanduser().absolute()
    projects_dir = root / "projects"
    found: list[dict[str, Any]] = []
    if projects_dir.is_dir():
        for child in sorted(projects_dir.iterdir()):
            if not child.is_dir() or child.name.startswith("."):
                continue
            is_git = (child / ".git").exists()
            found.append({"id": child.name, "path": str(child), "is_git": is_git,
                          "kind": "project", "status": "legacy_pending_move"})
    existing = {r.get("id") for r in list_projects(env, home).get("roots", [])}
    for item in found:
        item["registered"] = item["id"] in existing
    return {"ok": True, "code_root": str(root), "projects_dir": str(projects_dir),
            "count": len(found), "projects": found,
            "registered_count": sum(1 for x in found if x["registered"])}
