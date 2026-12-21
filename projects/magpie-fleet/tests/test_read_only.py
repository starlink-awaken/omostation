import json

from magpie_fleet.doctor import doctor, plan


def test_doctor_never_infers_remote_authorization_from_host_manifest(fleet_fixture):
    report = doctor(fleet_fixture)
    host_checks = [item for item in report["checks"] if item["check_id"].endswith(":authorization")]

    assert host_checks
    assert all(item["status"] == "unknown" for item in host_checks)
    assert report["status"] == "degraded"


def test_plan_is_read_only_and_contains_no_host_secret_values(fleet_fixture):
    before = fleet_fixture.read_bytes()
    result = plan(fleet_fixture)

    assert result["apply_supported"] is False
    assert result["write_set"] == []
    assert fleet_fixture.read_bytes() == before
    assert "keychain://" not in json.dumps(result)


def test_mismatched_host_overlay_never_becomes_schedulable(fleet_fixture):
    result = doctor(fleet_fixture)
    local_checks = [item for item in result["checks"] if item["check_id"].endswith(":schedulable")]

    assert local_checks
    assert all(item["status"] == "unknown" for item in local_checks)


def test_provider_endpoint_inventory_reports_only_host_class(tmp_path, fleet_fixture):
    providers = tmp_path / "providers.json"
    providers.write_text(
        json.dumps({"providers": [{"id": "local-model", "chat": "http://127.0.0.1:4000/v1/chat/completions"}]}),
        encoding="utf-8",
    )

    result = doctor(fleet_fixture, providers)
    endpoint = next(item for item in result["checks"] if item["check_id"] == "provider:local-model:endpoint")

    assert endpoint["status"] == "unknown"
    assert endpoint["detail"] == "host-class=loopback"
    assert "127.0.0.1" not in json.dumps(result)
