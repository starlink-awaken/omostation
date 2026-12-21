from pathlib import Path

import pytest


@pytest.fixture

def fleet_fixture(tmp_path: Path) -> Path:
    path = tmp_path / "fleet.yaml"
    path.write_text(
        "schema_version: 1\nfleet_id: example-fleet\nvendor: magpie\nminimum_version: '0.1.6643'\n"
        "hosts:\n  - host_id: mbp-control-example\n    role: control\n    os: macos\n"
        "    arch: arm64\n    gateway_role: serve\n    tailscale_name: mbp-control.example.ts.net\n"
        "    credential_refs:\n      - keychain://magpie/gateway/mbp-control-example\n",
        encoding="utf-8",
    )
    return path
