#!/usr/bin/env python3
"""Post-install smoke check for an explicit isolated Cockpit environment.

Run with the installed virtualenv's Python. No installs, actual background
lifespan, external probes, remote commands or task dispatch are performed.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote


def dependency_authority():
    path = Path(__file__).resolve().with_name("prepare_cockpit_release_dependencies.py")
    if path.is_symlink() or not path.is_file():
        raise ValueError("NATIVE_DEPENDENCY_VERIFIER_MISSING")
    spec = importlib.util.spec_from_file_location("passive_install_dependencies", path)
    if spec is None or spec.loader is None:
        raise ValueError("NATIVE_DEPENDENCY_VERIFIER_UNAVAILABLE")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def normalize_distribution(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def check_distribution_set(manifest, installed):
    expected = {}
    for row in manifest["records"]:
        name = normalize_distribution(row["name"])
        if name in expected:
            raise ValueError("DUPLICATE_EXPECTED_DISTRIBUTION")
        expected[name] = row["version"]
    actual = {}
    for row in installed:
        name = normalize_distribution(row.metadata["Name"])
        if name in actual:
            raise ValueError("DUPLICATE_INSTALLED_DISTRIBUTION")
        actual[name] = row.version
    if expected != actual:
        raise ValueError("INSTALLED_DISTRIBUTION_SET_MISMATCH")
    return len(actual)


def isolated_env(destination, ui_dist, workspace):
    destination = destination.absolute()
    if (
        destination.exists()
        or destination.is_symlink()
        or destination.parent.resolve() != destination.parent
        or not destination.parent.is_dir()
    ):
        raise ValueError("SMOKE_DESTINATION_NOT_FRESH_CANONICAL")
    destination.mkdir(exist_ok=False)
    for name in ("home", "state", "config", "cache"):
        (destination / name).mkdir()
    env = {
        key: value
        for key, value in os.environ.items()
        if key in {"PATH", "LANG", "LC_ALL", "TZ"}
    }
    env.update(
        {
            "HOME": str(destination / "home"),
            "XDG_CONFIG_HOME": str(destination / "config"),
            "XDG_CACHE_HOME": str(destination / "cache"),
            "XDG_STATE_HOME": str(destination / "state"),
            "OMOSTATION_STATE_ROOT": str(destination / "state"),
            "WORKSPACE": str(workspace),
            "WORKSPACE_ROOT": str(workspace),
            "COCKPIT_UI_DIST": str(ui_dist),
            "COCKPIT_API_KEY": "synthetic-local-smoke-only",
            "COCKPIT_KEYS_FILE": str(destination / "config/absent-keys.json"),
        }
    )
    return env


def install_io_fence():
    """Fail closed on network and process creation in the smoke-test process."""

    def fence(event, _args):
        if event in {
            "socket.connect",
            "socket.getaddrinfo",
            "socket.gethostbyname",
            "socket.gethostbyaddr",
            "socket.getnameinfo",
            "socket.sendto",
            "socket.sendmsg",
            "socket.bind",
            "subprocess.Popen",
            "os.system",
            "os.exec",
            "os.posix_spawn",
            "os.fork",
            "os.forkpty",
        }:
            raise PermissionError("PASSIVE_SMOKE_EXTERNAL_IO_BLOCKED")

    sys.addaudithook(fence)


async def probe_app(app, ui_dist, files):
    import httpx

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://isolated.invalid",
        headers={"X-Api-Key": "synthetic-local-smoke-only"},
    ) as client:
        health = await client.get("/api/health")
        health_data = health.json() if health.status_code == 200 else None
        if (
            not isinstance(health_data, dict)
            or not health.headers.get("content-type", "").startswith("application/json")
            or health_data.get("ok") is not True
        ):
            raise ValueError("BFF_HEALTH_PROBE_FAILED")
        router = await client.get("/api/cockpit/router-health")
        if router.status_code != 200:
            raise ValueError("BFF_ROUTER_PROBE_FAILED")
        report = router.json()
        s = report.get("summary") if isinstance(report, dict) else None
        if (
            not isinstance(s, dict)
            or report.get("status") != "ready"
            or type(s.get("total")) is not int
            or s["total"] <= 0
            or s.get("loaded") != s["total"]
            or any(
                s.get(k) != 0 for k in ("critical_failed", "degraded", "unavailable")
            )
        ):
            raise ValueError("BFF_ROUTER_LOAD_INCOMPLETE")
        observations = report.get("background_observations", {})
        if not isinstance(observations, dict):
            raise TypeError("UNEXPECTED_BACKGROUND_LIFECYCLE_EVIDENCE")
        background = observations.get("knowledge_indexer")
        if background is not None and (
            not isinstance(background, dict)
            or background.get("local_task_state") != "NOT_STARTED"
            or background.get("execution_authority") is not False
            or background.get("business_health") != "UNKNOWN"
        ):
            raise ValueError("UNEXPECTED_BACKGROUND_LIFECYCLE_EVIDENCE")
        matched = 0
        for name in sorted(files):
            expected = (ui_dist / name).read_bytes()
            record = files[name]
            if (
                len(expected) != record["size"]
                or hashlib.sha256(expected).hexdigest() != record["sha256"]
            ):
                raise ValueError("STATIC_UI_SOURCE_BYTES_CHANGED")
            response = await client.get(
                "/" if name == "index.html" else "/" + quote(name, safe="/")
            )
            if response.status_code != 200 or response.content != expected:
                raise ValueError("STATIC_UI_BYTE_MISMATCH")
            matched += 1
        missing_api = await client.get("/api/passive-smoke-nonexistent")
        missing_asset = await client.get("/assets/passive-smoke-nonexistent.js")
        deep = await client.get("/passive-smoke-spa-route")
        if (
            missing_api.status_code != 404
            or missing_asset.status_code != 404
            or deep.status_code != 200
            or deep.content != (ui_dist / "index.html").read_bytes()
        ):
            raise ValueError("STATIC_UI_FALLBACK_CONTRACT_MISMATCH")
    return {
        "health_http": 200,
        "router_health_http": 200,
        "routers_loaded": s["loaded"],
        "static_files_byte_matched": matched,
        "missing_api_http": missing_api.status_code,
        "missing_asset_http": missing_asset.status_code,
        "spa_deep_link_http": deep.status_code,
        "background_observation_present": background is not None,
        "lifespan_started": False,
        "runtime_verified": False,
    }


def smoke(bundle, wheelhouse, ui_artifact, ui_manifest_sha256, destination):
    if sys.prefix == sys.base_prefix:
        raise ValueError("EXPLICIT_INSTALLED_VIRTUALENV_REQUIRED")
    if any(
        destination.absolute().is_relative_to(path.absolute())
        for path in (bundle, wheelhouse, ui_artifact, Path(sys.prefix))
    ):
        raise ValueError("SMOKE_DESTINATION_INSIDE_INPUT")
    authority = dependency_authority()
    proof = authority.prepare(
        bundle,
        wheelhouse=wheelhouse,
        ui_artifact=ui_artifact,
        ui_manifest_sha256=ui_manifest_sha256,
    )
    if (
        proof.get("target_platform_compatible") is not True
        or proof.get("ui_artifact_verified") is not True
    ):
        raise ValueError("TARGET_ARTIFACT_COMPATIBILITY_UNVERIFIED")
    committed = authority.load_json(
        bundle / "workspace/scripts/release-dependencies/cockpit-manifest.json"
    )
    wheel_raw = authority.read_bytes(wheelhouse / "wheelhouse-manifest.json")
    ui_raw = authority.read_bytes(ui_artifact / "ui-static-manifest.json")
    if (
        authority.digest(wheel_raw) != committed.get("cold_wheelhouse_manifest_sha256")
        or authority.digest(ui_raw) != ui_manifest_sha256
    ):
        raise ValueError("ARTIFACT_MANIFEST_CHANGED")
    installed_count = check_distribution_set(
        json.loads(wheel_raw), importlib.metadata.distributions()
    )
    files = json.loads(ui_raw)["files"]
    env = isolated_env(
        destination, ui_artifact.absolute() / "dist", (bundle / "workspace").absolute()
    )
    os.environ.clear()
    os.environ.update(env)
    os.chdir(destination.absolute())
    install_io_fence()
    # Third-party module diagnostics belong on stderr; stdout remains a single JSON receipt.
    with contextlib.redirect_stdout(sys.stderr):
        import cockpit
        from cockpit.dashboard_server import app

        if (
            not Path(cockpit.__file__)
            .resolve()
            .is_relative_to(Path(sys.prefix).resolve())
        ):
            raise ValueError("COCKPIT_IMPORT_NOT_FROM_INSTALLED_ENV")
        result = asyncio.run(probe_app(app, ui_artifact.absolute() / "dist", files))
    return {
        "schema": "omo-cockpit-passive-install-smoke/v1",
        "state": "PASSIVE_INSTALL_VERIFIED",
        "root_pin": proof["root_pin"],
        "source_lock_sha256": proof["source_lock_sha256"],
        "installed_distribution_count": installed_count,
        **result,
        "external_io_fenced": True,
        "io_fence_scope": "PYTHON_AUDIT_EVENTS_ONLY",
        "install_performed": False,
        "production_release": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("bundle", "wheelhouse", "ui-artifact", "destination"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--ui-manifest-sha256", required=True)
    args = parser.parse_args()
    # Resolve user paths before entering the fresh working directory.
    for name in ("bundle", "wheelhouse", "ui_artifact", "destination"):
        setattr(args, name, getattr(args, name).absolute())
    try:
        print(json.dumps(smoke(**vars(args)), indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(
            json.dumps(
                {
                    "state": "BLOCKED",
                    "reason": str(exc)
                    if isinstance(exc, ValueError)
                    else type(exc).__name__,
                    "runtime_verified": False,
                    "production_release": False,
                }
            )
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
