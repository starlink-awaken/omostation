from __future__ import annotations

import json
import os
import platform
import re
import shutil
import socket
import subprocess
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from magpie_fleet.manifest import FleetManifest, ManifestError, load_fleet_manifest

HOSTNAME = re.compile(r"(?i)([a-z0-9-]+\.)+(ts\.net|local|internal)$")


@dataclass(frozen=True)
class Check:
    check_id: str
    status: str
    detail: str


def _host_matches(host: dict[str, Any]) -> bool:
    os_name = platform.system().lower()
    expected_os = {"darwin": "macos", "windows": "windows"}.get(os_name, "linux")
    arch = platform.machine().lower()
    expected_arch = "arm64" if arch in {"arm64", "aarch64"} else "x86_64" if arch in {"x86_64", "amd64"} else arch
    return host["os"] == expected_os and host["arch"] == expected_arch


def _safe_url(url: str) -> tuple[str, str]:
    try:
        from urllib.parse import urlsplit
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return "unknown", "invalid URL"
        host = parsed.hostname
        category = "loopback" if host in {"localhost", "127.0.0.1", "::1"} else "private-network" if host.startswith(("10.", "192.168.", "172.")) or host.startswith("100.") or HOSTNAME.match(host) else "public-host"
        return category, "host-class=" + category
    except (ValueError, TypeError):
        return "unknown", "invalid URL"


def doctor(manifest_path: Path, providers_path: Path | None = None) -> dict[str, Any]:
    manifest = load_fleet_manifest(manifest_path)
    checks: list[Check] = []
    magpie = shutil.which("magpie")
    checks.append(Check("magpie_cli", "pass" if magpie else "unknown", "found" if magpie else "not on PATH"))
    for host in manifest.hosts:
        matches = _host_matches(asdict(host))
        checks.append(Check(f"host:{host.host_id}:identity", "pass" if matches else "unknown", "local host matches overlay" if matches else "host overlay targets a different machine"))
        checks.append(Check(f"host:{host.host_id}:authorization", "unknown", "authorization is not inferred from model-list reachability"))
        checks.append(Check(f"host:{host.host_id}:schedulable", "unknown", "requires fresh authorized backend inventory"))
        for server in host.mcp_servers:
            checks.append(Check(f"host:{host.host_id}:mcp:{server}", "unknown", "MCP runtime list must be queried from the agent process"))
    if providers_path is not None and providers_path.exists():
        try:
            providers = json.loads(providers_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            checks.append(Check("providers:parse", "fail", "provider config is unreadable or invalid JSON"))
        else:
            for provider in providers.get("providers", []):
                endpoint = provider.get("chat") or provider.get("baseURL") or provider.get("baseUrl") or provider.get("url") or provider.get("endpoint")
                if endpoint:
                    category, detail = _safe_url(endpoint)
                    checks.append(Check(f"provider:{provider.get('id', 'unknown')}:endpoint", "unknown", detail))
    failed = any(item.status == "fail" for item in checks)
    unknown = any(item.status == "unknown" for item in checks)
    return {
        "schema": "magpie-fleet-doctor/v1",
        "fleet_id": manifest.fleet_id,
        "status": "fail" if failed else "degraded" if unknown else "ready",
        "checks": [asdict(item) for item in checks],
        "summary": manifest.redacted_summary,
    }


def plan(manifest_path: Path, providers_path: Path | None = None) -> dict[str, Any]:
    manifest = load_fleet_manifest(manifest_path)
    expected = {host.host_id for host in manifest.hosts}
    existing: set[str] = set()
    if providers_path and providers_path.exists():
        try:
            providers = json.loads(providers_path.read_text(encoding="utf-8"))
            existing = {str(item.get("id")) for item in providers.get("providers", [])}
        except (OSError, json.JSONDecodeError):
            existing = set()
    return {
        "schema": "magpie-fleet-plan/v1",
        "fleet_id": manifest.fleet_id,
        "hosts": [
            {"host_id": host.host_id, "action": "inspect-only", "authorization": "unknown", "schedulable": False}
            for host in manifest.hosts
        ],
        "provider_ids_seen": len(existing),
        "changes": [],
        "write_set": [],
        "apply_supported": False,
        "summary": manifest.redacted_summary,
    }


def verify(manifest_path: Path) -> dict[str, Any]:
    manifest = load_fleet_manifest(manifest_path)
    return {
        "schema": "magpie-fleet-verify/v1",
        "fleet_id": manifest.fleet_id,
        "status": "degraded",
        "reason": "vendor-applied client state and fresh authorized compute inventory are not confirmed by a static manifest",
        "hosts": [
            {"host_id": host.host_id, "authorization": "unknown", "schedulable": False}
            for host in manifest.hosts
        ],
        "summary": manifest.redacted_summary,
    }
