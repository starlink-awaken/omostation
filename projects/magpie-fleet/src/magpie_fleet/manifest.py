from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

SECRET_KEY = re.compile(r"(?i)(api[_-]?key|access[_-]?token|refresh[_-]?token|password|secret|authorization|cookie|private[_-]?key)")
SECRET_VALUE = re.compile(r"(?i)(?:sk-[A-Za-z0-9_-]{16,}|Bearer\s+[A-Za-z0-9._~+/-]{16,}|gh[pousr]_[A-Za-z0-9]{20,})")
PRIVATE_PATH = re.compile(r"/(?:Users|home)/[^/\s]+")
HOST_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,47}$")
HOST_FIELDS = {"schema_version", "host_id", "role", "os", "arch", "gateway_role", "tailscale_name", "local_services", "mcp_servers", "credential_refs"}
FLEET_FIELDS = {"schema_version", "fleet_id", "vendor", "minimum_version", "hosts", "mcp_policy"}


class ManifestError(ValueError):
    pass


@dataclass(frozen=True)
class HostOverlay:
    host_id: str
    role: str
    os: str
    arch: str
    gateway_role: str
    authorization: str
    schedulable: bool
    credential_refs: tuple[str, ...]
    mcp_servers: tuple[str, ...]

    @property
    def redacted_summary(self) -> str:
        return json.dumps(
            {
                "host_id": self.host_id,
                "role": self.role,
                "os": self.os,
                "arch": self.arch,
                "gateway_role": self.gateway_role,
                "authorization": self.authorization,
                "schedulable": self.schedulable,
                "credential_refs": ["<redacted>" for _ in self.credential_refs],
                "mcp_servers": list(self.mcp_servers),
            },
            ensure_ascii=False,
            sort_keys=True,
        )


@dataclass(frozen=True)
class FleetManifest:
    fleet_id: str
    minimum_version: str
    hosts: tuple[HostOverlay, ...]

    @property
    def redacted_summary(self) -> str:
        data = {
            "fleet_id": self.fleet_id,
            "minimum_version": self.minimum_version,
            "hosts": [
                {
                    "host_id": host.host_id,
                    "role": host.role,
                    "os": host.os,
                    "arch": host.arch,
                    "gateway_role": host.gateway_role,
                    "authorization": host.authorization,
                    "schedulable": host.schedulable,
                    "credential_refs": ["<redacted>" for _ in host.credential_refs],
                }
                for host in self.hosts
            ],
        }
        return json.dumps(data, ensure_ascii=False, sort_keys=True)


def _walk(value: Any, path: str = "$", violations: list[str] | None = None) -> list[str]:
    found = [] if violations is None else violations
    if isinstance(value, dict):
        for key, item in value.items():
            key_path = f"{path}.{key}"
            if SECRET_KEY.search(str(key)) and not str(key).endswith("_ref") and str(key) != "credential_refs":
                found.append(f"{key_path}: secret-like field name")
            if str(key) == "credential_refs":
                refs = item if isinstance(item, list) else [item]
                if not all(
                    isinstance(ref, str)
                    and re.fullmatch(r"(?:keychain|env|secret-service)://[A-Za-z0-9._/-]+", ref)
                    for ref in refs
                ):
                    found.append(f"{key_path}: invalid credential reference")
                continue
            _walk(item, key_path, found)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _walk(item, f"{path}[{index}]", found)
    elif isinstance(value, str):
        if SECRET_VALUE.search(value):
            found.append(f"{path}: secret-like value")
        if PRIVATE_PATH.search(value):
            found.append(f"{path}: private absolute path")
    return found


def load_yaml(path: Path) -> dict[str, Any]:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ManifestError(f"manifest does not exist: {path}") from exc
    except OSError as exc:
        raise ManifestError(f"manifest cannot be read: {type(exc).__name__}") from exc
    try:
        payload = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise ManifestError("manifest YAML is invalid") from exc
    if not isinstance(payload, dict):
        raise ManifestError("manifest root must be a mapping")
    violations = _walk(payload)
    if violations:
        raise ManifestError("secret-like content rejected: " + "; ".join(violations))
    return payload


def _unknown_fields(payload: dict[str, Any], allowed: set[str], location: str) -> None:
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ManifestError(f"{location}: unknown field(s): " + ", ".join(unknown))


def _host_from_mapping(payload: dict[str, Any], index: int) -> HostOverlay:
    location = f"hosts[{index}]"
    _unknown_fields(payload, HOST_FIELDS, location)
    required = ("host_id", "role", "os", "arch", "gateway_role")
    missing = [key for key in required if key not in payload]
    if missing:
        raise ManifestError(f"{location}: missing required fields: " + ", ".join(missing))
    if not isinstance(payload["host_id"], str) or not HOST_ID.fullmatch(payload["host_id"]):
        raise ManifestError(f"{location}: invalid host_id")
    if payload["role"] not in {"control", "client", "compute"}:
        raise ManifestError(f"{location}: invalid role")
    if payload["os"] not in {"macos", "linux", "windows"}:
        raise ManifestError(f"{location}: invalid os")
    if payload["arch"] not in {"arm64", "x86_64"}:
        raise ManifestError(f"{location}: invalid arch")
    if payload["gateway_role"] not in {"serve", "client", "none"}:
        raise ManifestError(f"{location}: invalid gateway_role")
    refs = payload.get("credential_refs", [])
    if not isinstance(refs, list):
        raise ManifestError(f"{location}: credential_refs must be a list")
    return HostOverlay(
        host_id=payload["host_id"],
        role=payload["role"],
        os=payload["os"],
        arch=payload["arch"],
        gateway_role=payload["gateway_role"],
        authorization="unknown",
        schedulable=False,
        credential_refs=tuple(refs),
        mcp_servers=tuple(payload.get("mcp_servers", [])),
    )


def inspect_host_overlay(path: Path) -> HostOverlay:
    payload = load_yaml(path)
    return _host_from_mapping(payload, 0)


def load_fleet_manifest(path: Path) -> FleetManifest:
    payload = load_yaml(path)
    _unknown_fields(payload, FLEET_FIELDS, "$root")
    required = ("schema_version", "fleet_id", "vendor", "minimum_version", "hosts")
    missing = [key for key in required if key not in payload]
    if missing:
        raise ManifestError("missing required fields: " + ", ".join(missing))
    if payload["schema_version"] != 1 or payload["vendor"] != "magpie":
        raise ManifestError("unsupported manifest schema or vendor")
    if not isinstance(payload["fleet_id"], str) or not HOST_ID.fullmatch(payload["fleet_id"]):
        raise ManifestError("invalid fleet_id")
    if not isinstance(payload["hosts"], list) or not payload["hosts"]:
        raise ManifestError("hosts must be a non-empty list")
    host_rows = payload["hosts"]
    hosts = tuple(_host_from_mapping(row, i) for i, row in enumerate(host_rows) if isinstance(row, dict))
    if len(hosts) != len(host_rows):
        raise ManifestError("each hosts entry must be a mapping")
    identifiers = [host.host_id for host in hosts]
    if len(set(identifiers)) != len(identifiers):
        raise ManifestError("duplicate host_id")
    policy = payload.get("mcp_policy", {})
    if not isinstance(policy, dict) or set(policy) - {"default", "allowed_servers"}:
        raise ManifestError("mcp_policy contains unknown fields")
    if policy and policy.get("default") not in {"deny", "allow"}:
        raise ManifestError("mcp_policy.default must be deny or allow")
    return FleetManifest(payload["fleet_id"], payload["minimum_version"], hosts)
