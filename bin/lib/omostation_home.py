"""User-home path contract for omostation 0.x decoupling.

Repository = code + static config/templates + authored docs.
Runtime/user data = $OMOSTATION_HOME (default ~/.omostation):
  .omo/        tasks, workers, registry, state, goals, delivery
  runtime/omo/ event ledger, logs, locks, caches
  config/      per-machine configuration
  backups/     migration/upgrade backups

Documents default to $L4_DOCUMENTS_ROOT or ~/Documents (existing contract).
External project roots are registered in .omo/_truth/registry/external-write-roots.yaml.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HOME_ENV = "OMOSTATION_HOME"
WORKSPACE_ENV = "OMOSTATION_WORKSPACE_ROOT"
STATE_ENV = "OMOSTATION_STATE_ROOT"
RUNTIME_ENV = "OMOSTATION_RUNTIME_ROOT"
DOCS_ENV = "L4_DOCUMENTS_ROOT"
CONFIG_ENV = "OMOSTATION_CONFIG_ROOT"
LEGACY_WORKSPACE_ENV = "OMOSTATION_LEGACY_WORKSPACE_ROOT"
PROJECTS_REGISTRY_ENV = "OMOSTATION_PROJECTS_REGISTRY"
DEFAULT_HOME_NAME = ".omostation"

INIT_DIRS = (
    ".omo/tasks/planned",
    ".omo/tasks/active",
    ".omo/tasks/done",
    ".omo/workers/runs",
    ".omo/state",
    ".omo/goals",
    ".omo/_delivery/ingress/tasks",
    ".omo/_truth/registry",
    "runtime/omo",
    "config",
    "backups",
)


def _env(env: dict[str, str] | None = None) -> dict[str, str]:
    return os.environ if env is None else env


def _abs(raw: str) -> Path:
    return Path(raw).expanduser().absolute()


def home_root(env: dict[str, str] | None = None) -> Path:
    e = _env(env)
    raw = e.get(HOME_ENV)
    if raw:
        return _abs(raw)
    return Path.home() / DEFAULT_HOME_NAME


def workspace_root(env: dict[str, str] | None = None) -> Path:
    e = _env(env)
    for key in (WORKSPACE_ENV, STATE_ENV, HOME_ENV):
        raw = e.get(key)
        if raw:
            return _abs(raw)
    return home_root(e)


def state_root(env: dict[str, str] | None = None) -> Path:
    return workspace_root(env)


def runtime_root(env: dict[str, str] | None = None) -> Path:
    e = _env(env)
    raw = e.get(RUNTIME_ENV)
    return _abs(raw) if raw else workspace_root(e) / "runtime"


def docs_root(env: dict[str, str] | None = None) -> Path:
    e = _env(env)
    raw = e.get(DOCS_ENV)
    return _abs(raw) if raw else Path.home() / "Documents"


def config_root(env: dict[str, str] | None = None) -> Path:
    e = _env(env)
    raw = e.get(CONFIG_ENV)
    return _abs(raw) if raw else home_root(e) / "config"


def legacy_workspace_root(env: dict[str, str] | None = None) -> Path | None:
    """Optional legacy workspace (~/Workspace or explicit env) for compatibility."""
    e = _env(env)
    raw = e.get(LEGACY_WORKSPACE_ENV)
    candidate = _abs(raw) if raw else Path.home() / "Workspace"
    return candidate if (candidate / ".omo").is_dir() else None


def projects_registry_path(env: dict[str, str] | None = None) -> Path:
    e = _env(env)
    raw = e.get(PROJECTS_REGISTRY_ENV)
    return _abs(raw) if raw else workspace_root(e) / ".omo/_truth/registry/external-write-roots.yaml"


def paths(env: dict[str, str] | None = None, *, home: str | None = None) -> dict[str, str]:
    e = dict(_env(env))
    if home:
        e[HOME_ENV] = str(Path(home).expanduser().absolute())
    return {
        "home_root": str(home_root(e)),
        "workspace_root": str(workspace_root(e)),
        "state_root": str(state_root(e)),
        "runtime_root": str(runtime_root(e)),
        "docs_root": str(docs_root(e)),
        "config_root": str(config_root(e)),
        "projects_registry": str(projects_registry_path(e)),
    }


def env_exports(env: dict[str, str] | None = None, *, home: str | None = None) -> dict[str, str]:
    """Environment variables that point legacy tools at the user home."""
    p = paths(env, home=home)
    return {
        "OMOSTATION_HOME": p["home_root"],
        "OMOSTATION_WORKSPACE_ROOT": p["workspace_root"],
        "OMOSTATION_STATE_ROOT": p["state_root"],
        "OMOSTATION_RUNTIME_ROOT": p["runtime_root"],
        "L4_DOCUMENTS_ROOT": p["docs_root"],
        "OMOSTATION_PROJECTS_REGISTRY": p["projects_registry"],
    }


def init_home(env: dict[str, str] | None = None, *, home: str | None = None) -> dict[str, Any]:
    """Create user-home directories idempotently; never touches the code repo."""
    e = dict(_env(env))
    if home:
        e[HOME_ENV] = str(Path(home).expanduser().absolute())
    root = home_root(e)
    if root.exists() and not root.is_dir():
        raise RuntimeError(f"OMOSTATION_HOME is not a directory: {root}")
    created: list[str] = []
    existing: list[str] = []
    root.mkdir(parents=True, exist_ok=True)
    try:
        root.chmod(0o700)
    except OSError:
        pass
    for rel in INIT_DIRS:
        target = root / rel
        if target.exists():
            if not target.is_dir():
                raise RuntimeError(f"expected directory, found file: {target}")
            existing.append(str(target))
            continue
        target.mkdir(parents=True, exist_ok=True)
        created.append(str(target))
        try:
            target.chmod(0o700)
        except OSError:
            pass
    reg = root / ".omo/_truth/registry/external-write-roots.yaml"
    if not reg.exists():
        reg.write_text("schema: external-write-root-registry/v1\nroots: []\n", encoding="utf-8")
        created.append(str(reg))
    else:
        existing.append(str(reg))
    cfg = root / "config" / "omostation.yaml"
    if not cfg.exists():
        cfg.write_text(
            "schema: omostation-home/v1\n"
            f"home: {root}\n"
            "workspace_relative: .\n"
            "runtime_relative: runtime/omo\n"
            "docs_policy: external_or_L4_DOCUMENTS_ROOT\n",
            encoding="utf-8",
        )
        created.append(str(cfg))
    else:
        existing.append(str(cfg))
    return {"ok": True, "home_root": str(root), "created": created, "existing": existing,
            "paths": paths(e)}


def doctor(env: dict[str, str] | None = None, *, home: str | None = None,
           code_root: str | Path | None = None) -> dict[str, Any]:
    """Read-only check of user-home layout and legacy-state warnings."""
    p = paths(env, home=home)
    checks: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    required = [p["home_root"], p["workspace_root"], f"{p['workspace_root']}/.omo",
                p["runtime_root"], f"{p['runtime_root']}/omo", p["config_root"],
                f"{p['workspace_root']}/backups"]
    for item in required:
        path = Path(item)
        checks.append({"name": "exists:" + item, "path": item,
                       "ok": path.is_dir(), "kind": "dir"})
    home_path = Path(p["home_root"])
    writable = home_path.exists() and os.access(home_path, os.W_OK)
    checks.append({"name": "writable_home", "path": str(home_path), "ok": bool(writable), "kind": "perm"})
    docs = Path(p["docs_root"])
    if not docs.is_dir():
        warnings.append({"code": "DOCS_ROOT_MISSING", "path": str(docs),
                         "detail": "external docs root does not exist yet"})
    reg = Path(p["projects_registry"])
    if not reg.exists():
        warnings.append({"code": "PROJECTS_REGISTRY_MISSING", "path": str(reg),
                         "detail": "registry template missing; run omostation init"})
    elif not reg.is_file():
        warnings.append({"code": "PROJECTS_REGISTRY_NOT_FILE", "path": str(reg)})
    legacy = legacy_workspace_root(env)
    if legacy is not None and legacy != Path(p["workspace_root"]):
        warnings.append({"code": "LEGACY_WORKSPACE_PRESENT", "path": str(legacy),
                         "detail": "legacy workspace found; use --workspace or OMOSTATION_WORKSPACE_ROOT explicitly"})
    if code_root is not None:
        cr = Path(code_root).expanduser().absolute()
        for rel in (".omo", "runtime"):
            legacy = cr / rel
            if not legacy.exists() and not legacy.is_symlink():
                continue
            if legacy.is_symlink():
                target = Path(os.path.realpath(legacy))
                expected = (Path(p["workspace_root"]) / rel).resolve()
                if target == expected:
                    continue  # acceptable transitional legacy symlink
                warnings.append({"code": "CODE_ROOT_SYMLINK_MISMATCH_" + rel.replace(".", "").upper(),
                                 "path": str(legacy), "target": str(target),
                                 "detail": f"symlink does not point to {expected}"})
                continue
            warnings.append({"code": "CODE_ROOT_HAS_" + rel.replace(".", "").upper(),
                             "path": str(legacy),
                             "detail": "runtime state still under code root"})
    return {"ok": all(c["ok"] for c in checks), "paths": p, "checks": checks,
            "warnings": warnings, "code_root": str(Path(code_root).expanduser().absolute()) if code_root else None}
