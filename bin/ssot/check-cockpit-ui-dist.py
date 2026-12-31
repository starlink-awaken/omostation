#!/usr/bin/env python3
"""Read-only governance checker for a materialized Cockpit UI distribution."""

import argparse
import json
import os
import sys
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(WORKSPACE))
from lib.cockpit_dashboard_lifecycle import ui_build


def check(workspace: Path, env: dict[str, str]) -> dict:
    configured = env.get("COCKPIT_UI_DIST", "").strip()
    configured_root = env.get("COCKPIT_UI_ROOT", "").strip()
    root = Path(configured_root).expanduser() if configured_root else workspace / "projects/cockpit-ui"
    if not root.is_absolute():
        root = workspace / root
    dist = Path(configured).expanduser() if configured else root / "dist"
    if not dist.is_absolute():
        dist = workspace / dist
    base = {
        "schema": "cockpit-ui-dist-check/v1",
        "ok": False,
        "build_performed": False,
        "browser_verified": False,
        "runtime_verified": False,
    }
    if not (configured or configured_root) and not (root / "package.json").is_file():
        return {**base, "status": "NOT_MEASURED", "measured": False, "reason": "dependencies_unchecked"}
    valid, _ = ui_build(dist)
    return {
        **base,
        "status": "PASS" if valid else "FAIL",
        "ok": valid,
        "measured": True,
        "reason": None if valid else "UI_ASSETS_MISSING_OR_INVALID",
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    result = check(WORKSPACE, os.environ)
    if args.json:
        print(json.dumps(result))
    elif result["status"] == "PASS":
        print("Cockpit UI build references are present; browser and runtime are not measured.")
    elif result["status"] == "NOT_MEASURED":
        print("NOT_MEASURED: Cockpit UI source not materialized.")
    else:
        print("FAIL: missing or invalid UI build assets; use an explicitly reviewed build or prebuilt artifact.")
    return 1 if result["status"] == "FAIL" else 0


if __name__ == "__main__":
    sys.exit(main())
