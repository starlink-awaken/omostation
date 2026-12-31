"""Post-install proof checks; hermetic fixtures and synthetic audit events only."""

import asyncio
import hashlib
import importlib.util
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPT = (
    Path(__file__).resolve().parents[2] / "scripts/verify_cockpit_passive_install.py"
)
spec = importlib.util.spec_from_file_location("smoke", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def distribution(name, version):
    return SimpleNamespace(metadata={"Name": name}, version=version)


def test_exact_installed_distribution_names_versions_and_duplicates():
    manifest = {"records": [{"name": "fixture-name", "version": "1"}]}
    assert (
        module.check_distribution_set(manifest, [distribution("Fixture_Name", "1")])
        == 1
    )
    for bad in (
        [distribution("fixture_name", "2")],
        [],
        [distribution("fixture_name", "1"), distribution("other", "1")],
    ):
        with pytest.raises(ValueError, match="INSTALLED_DISTRIBUTION_SET_MISMATCH"):
            module.check_distribution_set(manifest, bad)
    with pytest.raises(ValueError, match="DUPLICATE_INSTALLED_DISTRIBUTION"):
        module.check_distribution_set(
            manifest,
            [distribution("fixture-name", "1"), distribution("fixture_name", "1")],
        )


def test_isolated_environment_has_no_inherited_secrets_and_no_clobber(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("AGORA_API_KEY", "synthetic-no-inherit")
    dest = tmp_path / "fresh"
    env = module.isolated_env(dest, tmp_path / "dist", tmp_path / "source")
    assert "AGORA_API_KEY" not in env
    assert env["COCKPIT_API_KEY"] == "synthetic-local-smoke-only"
    assert (
        Path(env["HOME"]).is_relative_to(dest)
        and Path(env["OMOSTATION_STATE_ROOT"]).is_dir()
    )
    with pytest.raises(ValueError, match="SMOKE_DESTINATION_NOT_FRESH_CANONICAL"):
        module.isolated_env(dest, tmp_path / "dist", tmp_path / "source")


class Response:
    def __init__(self, status, body=b"", value=None):
        self.status_code = status
        self.content = body
        self.value = value
        self.headers = {"content-type": "application/json"}

    def json(self):
        return self.value


@pytest.fixture
def passive_fixture(tmp_path, monkeypatch):
    index = b"<html>fixture</html>"
    (tmp_path / "index.html").write_bytes(index)
    files = {
        "index.html": {"size": len(index), "sha256": hashlib.sha256(index).hexdigest()}
    }
    responses = {
        "/api/health": Response(200, value={"ok": True}),
        "/api/cockpit/router-health": Response(
            200,
            value={
                "status": "ready",
                "summary": {
                    "total": 1,
                    "loaded": 1,
                    "critical_failed": 0,
                    "degraded": 0,
                    "unavailable": 0,
                },
            },
        ),
        "/": Response(200, index),
        "/api/passive-smoke-nonexistent": Response(404),
        "/assets/passive-smoke-nonexistent.js": Response(404),
        "/passive-smoke-spa-route": Response(200, index),
    }

    class Client:
        def __init__(self, **_):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def get(self, path):
            return responses[path]

    monkeypatch.setitem(
        sys.modules,
        "httpx",
        SimpleNamespace(AsyncClient=Client, ASGITransport=lambda **_: None),
    )
    return tmp_path, files, responses


def test_passive_probe_requires_actual_byte_match_and_reports_no_lifespan(
    passive_fixture,
):
    root, files, _ = passive_fixture
    r = asyncio.run(module.probe_app(None, root, files))
    assert r["routers_loaded"] == 1 and r["static_files_byte_matched"] == 1
    assert r["lifespan_started"] is False and r["runtime_verified"] is False


def test_static_source_changed_after_manifest_verification_blocks(passive_fixture):
    root, files, responses = passive_fixture
    (root / "index.html").write_bytes(b"different")
    responses["/"] = Response(200, b"different")
    with pytest.raises(ValueError, match="STATIC_UI_SOURCE_BYTES_CHANGED"):
        asyncio.run(module.probe_app(None, root, files))


def test_unknown_background_and_router_degradation_are_not_ready(passive_fixture):
    root, files, responses = passive_fixture
    report = responses["/api/cockpit/router-health"].value
    report["background_observations"] = {
        "knowledge_indexer": {
            "local_task_state": "RUNNING",
            "execution_authority": False,
            "business_health": "UNKNOWN",
        }
    }
    with pytest.raises(ValueError, match="UNEXPECTED_BACKGROUND_LIFECYCLE_EVIDENCE"):
        asyncio.run(module.probe_app(None, root, files))
    report["status"] = "degraded"
    with pytest.raises(ValueError, match="BFF_ROUTER_LOAD_INCOMPLETE"):
        asyncio.run(module.probe_app(None, root, files))


def test_missing_assets_cannot_be_200_spa(passive_fixture):
    root, files, responses = passive_fixture
    responses["/assets/passive-smoke-nonexistent.js"] = Response(
        200, b"<html>fixture</html>"
    )
    with pytest.raises(ValueError, match="STATIC_UI_FALLBACK_CONTRACT_MISMATCH"):
        asyncio.run(module.probe_app(None, root, files))


def test_audit_fence_blocks_synthetic_external_io_events():
    code = f"""import runpy,sys\nm=runpy.run_path({str(SCRIPT)!r});m['install_io_fence']()\nfor event in ('socket.connect','socket.getaddrinfo','socket.sendto','subprocess.Popen','os.posix_spawn'):\n try: sys.audit(event,None)\n except PermissionError: pass\n else: raise AssertionError(event)\n"""
    res = subprocess.run(
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=10, check=False
    )
    assert res.returncode == 0, res.stderr
