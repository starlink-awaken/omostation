import pytest
from magpie_fleet.manifest import ManifestError, load_fleet_manifest


def test_valid_public_fleet_manifest_loads(fleet_fixture):
    manifest = load_fleet_manifest(fleet_fixture)

    assert manifest.fleet_id == "example-fleet"
    assert manifest.minimum_version == "0.1.6643"
    assert manifest.hosts[0].host_id == "mbp-control-example"


def test_unknown_top_level_field_is_rejected(fleet_fixture):
    text = fleet_fixture.read_text(encoding="utf-8")
    fleet_fixture.write_text(text + "default_gateway_key: do-not-copy\n", encoding="utf-8")

    with pytest.raises(ManifestError, match="unknown field"):
        load_fleet_manifest(fleet_fixture)


def test_duplicate_host_id_is_rejected(fleet_fixture):
    text = fleet_fixture.read_text(encoding="utf-8")
    host = text.split("  - host_id: ", 1)[1]
    fleet_fixture.write_text(text + "  - host_id: " + host, encoding="utf-8")

    with pytest.raises(ManifestError, match="duplicate host_id"):
        load_fleet_manifest(fleet_fixture)


def test_remote_host_without_authorization_stays_unavailable(fleet_fixture):
    manifest = load_fleet_manifest(fleet_fixture)
    node = manifest.hosts[0]

    assert node.authorization == "unknown"
    assert node.schedulable is False


def test_plan_does_not_mutate_fixture(fleet_fixture):
    before = fleet_fixture.read_bytes()
    manifest = load_fleet_manifest(fleet_fixture)
    summary = manifest.redacted_summary

    assert fleet_fixture.read_bytes() == before
    assert "keychain://" not in summary
