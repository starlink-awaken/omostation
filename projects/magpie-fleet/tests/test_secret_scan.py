import pytest
from magpie_fleet.manifest import ManifestError, inspect_host_overlay


def test_missing_host_overlay_fails_closed(tmp_path):
    with pytest.raises(ManifestError, match="does not exist"):
        inspect_host_overlay(tmp_path / "host.yaml")


def test_secret_value_is_rejected(tmp_path):
    path = tmp_path / "host.yaml"
    path.write_text(
        "schema_version: 1\nhost_id: local-test\napi_key: safe-placeholder\n",
        encoding="utf-8",
    )

    with pytest.raises(ManifestError, match="secret-like"):
        inspect_host_overlay(path)


def test_secret_placeholder_is_accepted_and_scrubbed(tmp_path):
    path = tmp_path / "host.yaml"
    path.write_text(
        "schema_version: 1\nhost_id: local-test\nrole: control\nos: macos\narch: arm64\ngateway_role: serve\ncredential_refs:\n  - keychain://magpie/provider/test\n",
        encoding="utf-8",
    )

    result = inspect_host_overlay(path)

    assert result.host_id == "local-test"
    assert "keychain://magpie/provider/test" not in result.redacted_summary
    assert "credential_refs" in result.redacted_summary
