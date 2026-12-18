"""Read-only decoupling audit: measure runtime/docs/projects still inside a code root."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def _stats(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"exists": False, "files": 0, "dirs": 0, "bytes": 0}
    if path.is_file():
        return {"exists": True, "files": 1, "dirs": 0, "bytes": path.stat().st_size}
    files = dirs = total = 0
    for root, dirnames, filenames in os.walk(path, followlinks=False):
        dirs += len(dirnames)
        for name in filenames:
            fp = Path(root) / name
            try:
                if not fp.is_symlink():
                    total += fp.stat().st_size
                files += 1
            except OSError:
                continue
    return {"exists": True, "files": files, "dirs": dirs, "bytes": total}


def audit_code_root(code_root: str | Path) -> dict[str, Any]:
    root = Path(code_root).expanduser().absolute()
    if not root.is_dir():
        raise RuntimeError(f"code root is not a directory: {root}")
    targets = [".omo", "runtime", "docs", "projects"]
    items = []
    for rel in targets:
        st = _stats(root / rel)
        items.append({"name": rel, "path": str(root / rel), **st,
                      "in_repo": st["exists"]})
    gitmodules = root / ".gitmodules"
    submodule_count = 0
    if gitmodules.is_file():
        for line in gitmodules.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.strip().startswith("path ="):
                submodule_count += 1
    return {
        "schema": "omostation-decoupling-audit/v1",
        "ok": all(not i["exists"] for i in items if i["name"] in {".omo", "runtime"}),
        "code_root": str(root),
        "gitmodules_entries": submodule_count,
        "items": items,
        "recommendations": [
            item["name"] + " should be moved/registered outside code root"
            for item in items if item["exists"]
        ],
    }
