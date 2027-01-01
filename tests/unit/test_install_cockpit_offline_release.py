import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/install_cockpit_offline_release.py"
ROOT = "a" * 40
UI = "b" * 64


def load():
    spec = importlib.util.spec_from_file_location("offline_install", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def setup(tmp_path):
    module = load()
    for name in ("bundle", "wheelhouse", "ui"):
        (tmp_path / name).mkdir()
    python, uv = tmp_path / "python", tmp_path / "uv"
    for path in (python, uv):
        path.write_bytes(b"reviewed-stub")
        path.chmod(0o700)
    (tmp_path / "wheelhouse/requirements-wheelhouse.txt").write_text("sample==1.0 --hash=sha256:" + "f" * 64 + "\n")
    args = {
        "bundle": tmp_path / "bundle",
        "wheelhouse": tmp_path / "wheelhouse",
        "ui_artifact": tmp_path / "ui",
        "ui_manifest_sha256": UI,
        "root_pin": ROOT,
        "python": python,
        "python_sha256": digest(python),
        "uv": uv,
        "uv_sha256": digest(uv),
        "destination": tmp_path / "new-install",
    }
    return module, args


def simulate(monkeypatch, module, args, *, compatible=True, fail_sync=False, bad_prefix=False):
    calls = []
    venv = args["destination"] / "venv"
    monkeypatch.setattr(module, "host_compatible", lambda: True)
    monkeypatch.setattr(module, "wheel_plan", lambda *a: ({}, {}, "a" * 64))
    monkeypatch.setattr(module, "installed_identity", lambda *a: {"state": "INSTALLED_FILE_IDENTITY_VERIFIED"})

    def child(command, *, env, cwd, label, timeout):
        calls.append((command, env.copy(), cwd, label, timeout))
        if label == "platform":
            return json.dumps(
                {
                    "platform": "linux",
                    "machine": "x86_64",
                    "implementation": "CPython",
                    "version": [3, 13, 5],
                    "prefix": "/reviewed/python",
                    "base_prefix": "/reviewed/python",
                    "executable": str(args["python"]),
                    "base_executable": str(args["python"]),
                    "purelib": "/reviewed/python/lib",
                    "platlib": "/reviewed/python/lib",
                    "scripts": "/reviewed/python/bin",
                }
            )
        if label == "artifact_verification":
            return json.dumps(
                {
                    "root_pin": ROOT,
                    "state": "LOCK_VALIDATED",
                    "source_pin_check": "MATCH_SELECTED_SCOPE",
                    "source_lock_sha256": "c" * 64,
                    "runtime_verified": False,
                    "installation_performed": False,
                    "install_performed": False,
                    "wheelhouse_verified": True,
                    "target_platform_compatible": compatible,
                    "wheel_count": 1,
                    "ui_artifact_verified": True,
                    "ui_file_count": 3,
                    "ui_manifest_sha256": UI,
                }
            )
        if label == "create_venv":
            (venv / "bin").mkdir(parents=True)
            (venv / "bin/python").symlink_to(args["python"])
            return ""
        if label in {"venv_identity", "persistent_identity"}:
            return json.dumps(
                {
                    "platform": "linux",
                    "machine": "x86_64",
                    "implementation": "CPython",
                    "version": [3, 13, 5],
                    "prefix": str(venv if not bad_prefix else args["bundle"]),
                    "base_prefix": "/reviewed/python",
                    "executable": str(venv / "bin/python"),
                    "base_executable": str(args["python"]),
                    "purelib": str(venv / "lib"),
                    "platlib": str(venv / "lib"),
                    "scripts": str(venv / "bin"),
                }
            )
        if label == "sync" and fail_sync:
            raise module.InstallError("COMMAND_FAILED:sync")
        if label == "passive_smoke":
            return json.dumps(
                {
                    "state": "PASSIVE_INSTALL_VERIFIED",
                    "source_lock_sha256": "c" * 64,
                    "health_http": 200,
                    "router_health_http": 200,
                    "missing_api_http": 404,
                    "missing_asset_http": 404,
                    "spa_deep_link_http": 200,
                    "external_io_fenced": True,
                    "io_fence_scope": "PYTHON_AUDIT_EVENTS_ONLY",
                    "root_pin": ROOT,
                    "installed_distribution_count": 1,
                    "routers_loaded": 2,
                    "static_files_byte_matched": 3,
                    "lifespan_started": False,
                    "runtime_verified": False,
                    "production_release": False,
                }
            )
        return ""

    monkeypatch.setattr(module, "run_child", child)
    return calls


def test_success_explicit_target_offline_no_ambient_config(monkeypatch, setup):
    module, args = setup
    monkeypatch.setenv("UV_INDEX_URL", "https://untrusted.invalid")
    monkeypatch.setenv("VIRTUAL_ENV", "/old/venv")
    monkeypatch.setenv("PIP_CONFIG_FILE", "/old/pip.conf")
    calls = simulate(monkeypatch, module, args)
    result = module.install(**args)
    assert result["state"] == "OFFLINE_INSTALL_VERIFIED" and result["runtime_verified"] is False
    assert result["install_performed"] is True and result["production_release"] is False
    assert [c[3] for c in calls] == [
        "platform",
        "artifact_verification",
        "create_venv",
        "venv_identity",
        "sync",
        "dependency_check",
        "passive_smoke",
        "persistent_identity",
    ]
    sync = next(c for c in calls if c[3] == "sync")
    assert sync[0][0] == str(args["uv"])
    assert sync[0][1:3] == ["pip", "sync"]
    assert "--offline" in sync[0] and "--no-index" in sync[0] and "--require-hashes" in sync[0]
    assert sync[0][sync[0].index("--python") + 1] == str(args["destination"] / "venv/bin/python")
    assert all(
        "UV_INDEX_URL" not in c[1] and "VIRTUAL_ENV" not in c[1] and c[1]["PIP_CONFIG_FILE"] == os.devnull
        for c in calls
    )
    assert json.loads((args["destination"] / "receipt.json").read_text()) == result


def test_existing_destination_never_touched(monkeypatch, setup):
    module, args = setup
    calls = simulate(monkeypatch, module, args)
    args["destination"].mkdir()
    marker = args["destination"] / "marker"
    marker.write_text("old")
    with pytest.raises(module.InstallError, match="DESTINATION_NOT_NEW"):
        module.install(**args)
    assert not calls and marker.read_text() == "old"


def test_not_measured_rejects_before_install(monkeypatch, setup):
    module, args = setup
    calls = simulate(monkeypatch, module, args, compatible=None)
    with pytest.raises(module.InstallError, match="ARTIFACT_COMPATIBILITY_UNVERIFIED"):
        module.install(**args)
    assert [c[3] for c in calls] == ["platform", "artifact_verification"]
    assert not (args["destination"] / "venv").exists()


def test_wrong_uv_digest_no_commands(monkeypatch, setup):
    module, args = setup
    calls = simulate(monkeypatch, module, args)
    args["uv_sha256"] = "0" * 64
    with pytest.raises(module.InstallError, match="TOOL_DIGEST_MISMATCH"):
        module.install(**args)
    assert not calls and not args["destination"].exists()


def test_bad_venv_identity_refuses_sync(monkeypatch, setup):
    module, args = setup
    calls = simulate(monkeypatch, module, args, bad_prefix=True)
    with pytest.raises(module.InstallError, match="VENV_IDENTITY_MISMATCH"):
        module.install(**args)
    assert not any(c[3] == "sync" for c in calls)


def test_sync_failure_leaves_no_success_receipt(monkeypatch, setup):
    module, args = setup
    calls = simulate(monkeypatch, module, args, fail_sync=True)
    with pytest.raises(module.InstallError, match="COMMAND_FAILED:sync"):
        module.install(**args)
    assert not (args["destination"] / "receipt.json").exists()
    assert json.loads((args["destination"] / "failure.json").read_text())["state"] == "BLOCKED"
    assert not any(c[3] == "passive_smoke" for c in calls)


def test_requirement_include_refused(monkeypatch, setup):
    module, args = setup
    calls = simulate(monkeypatch, module, args)
    (args["wheelhouse"] / "requirements-wheelhouse.txt").write_text("-r /foreign.txt\n")
    with pytest.raises(module.InstallError, match="REQUIREMENTS_NOT_HASH_PINNED"):
        module.install(**args)
    assert not any(c[3] == "create_venv" for c in calls)


def test_wrong_platform_blocks_before_touching_destination(monkeypatch, setup):
    module, args = setup
    calls = simulate(monkeypatch, module, args)
    monkeypatch.setattr(module, "host_compatible", lambda: False)
    with pytest.raises(module.InstallError, match="TARGET_PLATFORM_UNSUPPORTED"):
        module.install(**args)
    assert not args["destination"].exists() and not calls


def test_root_execution_refused_before_touching_destination(monkeypatch, setup):
    module, args = setup
    calls = simulate(monkeypatch, module, args)
    monkeypatch.setattr(module.os, "geteuid", lambda: 0)
    with pytest.raises(module.InstallError, match="UNPRIVILEGED_INSTALL_REQUIRED"):
        module.install(**args)
    assert not args["destination"].exists() and not calls


def test_missing_base_prefix_evidence_is_refused(monkeypatch, setup):
    module, args = setup
    calls = simulate(monkeypatch, module, args)
    underlying = module.run_child

    def child(command, **kw):
        output = underlying(command, **kw)
        if kw["label"] == "platform":
            data = json.loads(output)
            data.pop("prefix")
            data.pop("base_prefix")
            return json.dumps(data)
        return output

    monkeypatch.setattr(module, "run_child", child)
    with pytest.raises(module.InstallError, match="EXPLICIT_BASE_PYTHON_REQUIRED"):
        module.install(**args)
    assert [c[3] for c in calls] == ["platform"]


def test_false_installed_count_cannot_pass(monkeypatch, setup):
    module, args = setup
    calls = simulate(monkeypatch, module, args)
    underlying = module.run_child

    def child(command, **kw):
        output = underlying(command, **kw)
        if kw["label"] == "passive_smoke":
            data = json.loads(output)
            data["installed_distribution_count"] = True
            return json.dumps(data)
        return output

    monkeypatch.setattr(module, "run_child", child)
    with pytest.raises(module.InstallError, match="PASSIVE_INSTALL_EVIDENCE_UNVERIFIED"):
        module.install(**args)
    assert calls[-1][3] == "passive_smoke" and not (args["destination"] / "receipt.json").exists()


def test_destination_inside_source_refused(monkeypatch, setup):
    module, args = setup
    calls = simulate(monkeypatch, module, args)
    args["destination"] = args["bundle"] / "bad-install"
    with pytest.raises(module.InstallError, match="DESTINATION_OVERLAPS_INPUT"):
        module.install(**args)
    assert not args["destination"].exists() and not calls


def test_destination_symlink_refused(monkeypatch, setup):
    module, args = setup
    calls = simulate(monkeypatch, module, args)
    args["destination"].symlink_to(args["bundle"], target_is_directory=True)
    with pytest.raises(module.InstallError, match="DESTINATION_NOT_NEW"):
        module.install(**args)
    assert not calls and args["destination"].is_symlink()


def test_real_child_preserves_exit_error_and_logs(tmp_path):
    module = load()
    cwd = tmp_path.resolve()
    with pytest.raises(module.InstallError, match="COMMAND_FAILED:failed"):
        module.run_child(
            [
                sys.executable,
                "-c",
                "import sys; print('err', file=sys.stderr); sys.exit(4)",
            ],
            env={"PATH": "/usr/bin:/bin"},
            cwd=cwd,
            label="failed",
            timeout=5,
        )
    assert (cwd / "failed.stderr.log").read_text().strip() == "err"


def test_real_child_captures_json_and_clears_ambient_environment(monkeypatch, tmp_path):
    module = load()
    cwd = tmp_path.resolve()
    monkeypatch.setenv("UV_INDEX_URL", "https://untrusted.invalid")
    output = module.run_child(
        [
            sys.executable,
            "-c",
            "import os,json; print(json.dumps({'ambient':os.getenv('UV_INDEX_URL')}))",
        ],
        env={"PATH": "/usr/bin:/bin"},
        cwd=cwd,
        label="clean",
        timeout=5,
    )
    assert json.loads(output) == {"ambient": None}


def test_real_child_timeout_is_never_success(tmp_path):
    module = load()
    cwd = tmp_path.resolve()
    with pytest.raises(module.InstallError, match="COMMAND_TIMEOUT:timeout"):
        module.run_child(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            env={"PATH": "/usr/bin:/bin"},
            cwd=cwd,
            label="timeout",
            timeout=0.05,
        )


def test_receipt_partial_write_does_not_publish_success(monkeypatch, tmp_path):
    module = load()
    final = tmp_path / "receipt.json"

    def fail_after_bytes(value, stream, **kwargs):
        stream.write('{"state":')
        raise OSError("injected partial write")

    monkeypatch.setattr(module.json, "dump", fail_after_bytes)
    with pytest.raises(OSError, match="injected partial write"):
        module.publish(final, {"state": "OFFLINE_INSTALL_VERIFIED"})
    assert not final.exists()


def test_disposable_linux_real_uv_sync(monkeypatch, tmp_path):
    """Exercise real uv, wheel hash and explicit virtualenv; synthetic companions only."""
    import base64
    import csv
    import io
    import platform
    import shutil
    import zipfile

    strict = os.environ.get("OMO_T480_LINUX_UV_REQUIRED") == "1"
    uv_path = shutil.which("uv")
    python = Path(sys._base_executable).resolve()
    supported = (
        sys.platform == "linux"
        and platform.machine().lower() in {"x86_64", "amd64"}
        and sys.version_info[:2] == (3, 13)
        and uv_path is not None
        and os.geteuid() != 0
    )
    if not supported:
        if strict:
            pytest.fail("required Linux x86_64 CPython3.13 and uv unavailable")
        pytest.skip("actual uv integration requires unprivileged Linux x86_64 CPython3.13")
    uv = Path(uv_path).resolve()
    base = tmp_path.resolve()
    for name in ("bundle", "wheelhouse", "ui", "companions"):
        (base / name).mkdir()
    wheel = base / "wheelhouse/omot480_probe-1.0-py3-none-any.whl"
    files = {
        "omot480_probe.py": b"VALUE = 17\ndef main(): return 0\n",
        "omot480_probe-1.0.dist-info/entry_points.txt": b"[console_scripts]\nomot480-probe = omot480_probe:main\n",
        "omot480_probe-1.0.dist-info/METADATA": b"Metadata-Version: 2.1\nName: omot480-probe\nVersion: 1.0\n",
        "omot480_probe-1.0.dist-info/WHEEL": b"Wheel-Version: 1.0\nGenerator: isolated-test\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    record = io.StringIO()
    row = csv.writer(record, lineterminator="\n")
    for name, content in files.items():
        encoded = base64.urlsafe_b64encode(hashlib.sha256(content).digest()).rstrip(b"=").decode()
        row.writerow([name, "sha256=" + encoded, len(content)])
    row.writerow(["omot480_probe-1.0.dist-info/RECORD", "", ""])
    files["omot480_probe-1.0.dist-info/RECORD"] = record.getvalue().encode()
    with zipfile.ZipFile(wheel, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    (base / "wheelhouse/requirements-wheelhouse.txt").write_text(f"omot480-probe==1.0 --hash=sha256:{digest(wheel)}\n")
    manifest = {
        "wheel_count": 1,
        "requirements_sha256": digest(base / "wheelhouse/requirements-wheelhouse.txt"),
        "records": [
            {
                "name": "omot480-probe",
                "version": "1.0",
                "wheel": wheel.name,
                "sha256": digest(wheel),
                "size": wheel.stat().st_size,
            }
        ],
    }
    manifest_file = base / "wheelhouse/wheelhouse-manifest.json"
    manifest_file.write_text(json.dumps(manifest))
    source_manifest = base / "bundle/workspace/scripts/release-dependencies/cockpit-manifest.json"
    source_manifest.parent.mkdir(parents=True)
    source_manifest.write_text(json.dumps({"cold_wheelhouse_manifest_sha256": digest(manifest_file)}))
    # Explicitly synthetic upstream / downstream check implementations. The
    # installer itself invokes the genuine uv binary and genuine CPython.
    artifacts = {
        "root_pin": ROOT,
        "state": "LOCK_VALIDATED",
        "source_pin_check": "MATCH_SELECTED_SCOPE",
        "source_lock_sha256": "c" * 64,
        "runtime_verified": False,
        "installation_performed": False,
        "install_performed": False,
        "wheelhouse_verified": True,
        "target_platform_compatible": True,
        "wheel_count": 1,
        "ui_artifact_verified": True,
        "ui_file_count": 1,
        "ui_manifest_sha256": UI,
    }
    (base / "companions/prepare_cockpit_release_dependencies.py").write_text(
        "import json\nprint(json.dumps(" + repr(artifacts) + "))\n"
    )
    smoke = {
        "state": "PASSIVE_INSTALL_VERIFIED",
        "source_lock_sha256": "c" * 64,
        "health_http": 200,
        "router_health_http": 200,
        "missing_api_http": 404,
        "missing_asset_http": 404,
        "spa_deep_link_http": 200,
        "external_io_fenced": True,
        "io_fence_scope": "PYTHON_AUDIT_EVENTS_ONLY",
        "root_pin": ROOT,
        "installed_distribution_count": 1,
        "routers_loaded": 1,
        "static_files_byte_matched": 1,
        "lifespan_started": False,
        "runtime_verified": False,
        "production_release": False,
    }
    (base / "companions/verify_cockpit_passive_install.py").write_text(
        "import json,sys,importlib.metadata as m\n"
        "from pathlib import Path\n"
        "import omot480_probe\n"
        "assert omot480_probe.VALUE == 17 and m.version('omot480-probe') == '1.0'\n"
        "assert Path(omot480_probe.__file__).resolve().is_relative_to(Path(sys.prefix).resolve())\n"
        "assert sys.prefix != sys.base_prefix\n"
        "print(json.dumps(" + repr(smoke) + "))\n"
    )
    module = load()
    monkeypatch.setattr(module, "companion", lambda n: str(base / "companions" / n))
    result = module.install(
        bundle=base / "bundle",
        wheelhouse=base / "wheelhouse",
        ui_artifact=base / "ui",
        ui_manifest_sha256=UI,
        root_pin=ROOT,
        python=python,
        python_sha256=digest(python),
        uv=uv,
        uv_sha256=digest(uv),
        destination=base / "candidate-install",
    )
    assert result["state"] == "OFFLINE_INSTALL_VERIFIED"
    assert result["passive_smoke"]["installed_distribution_count"] == 1
    assert (base / "candidate-install/receipt.json").is_file()
    assert result["installed_file_identity"]["distributions"] == 1
    assert result["installed_file_identity"]["console_files"] == 1
    assert result["private_cache_detached"] is True
    assert result["persistent_interpreter_identity"]["base_executable"] == str(python)
    # The fixture owns these input paths; never alter a caller's artifacts.
    (base / "wheelhouse").rename(base / "wheelhouse-detached")
    (base / "bundle").rename(base / "bundle-detached")
    import subprocess

    command = base / "candidate-install/venv/bin/omot480-probe"
    assert (
        subprocess.run([str(command)], check=False, capture_output=True, env={"PATH": "/usr/bin:/bin"}).returncode == 0
    )


def test_cross_distribution_identical_file_conflict_and_shared_directory(tmp_path):
    module = load()
    claims = {}
    a = tmp_path / "namespace/a.py"
    b = tmp_path / "namespace/b.py"
    member = ("payload", "a" * 64, 1)
    module.claim_file(claims, a, "one", member, {})
    module.claim_file(claims, b, "two", member, {})
    assert len(claims) == 2
    with pytest.raises(module.InstallError, match="INSTALLED_FILE_CONFLICT"):
        module.claim_file(claims, a, "two", member, {})


def test_generated_console_conflicts_with_wheel_script(tmp_path):
    module = load()
    path = tmp_path / "bin" / "tool"
    claims = {}
    module.claim_file(claims, path, "one", ("payload", "a" * 64, 3), {})
    with pytest.raises(module.InstallError, match="INSTALLED_FILE_CONFLICT"):
        module.claim_file(claims, path, "two", ("console", "a" * 64, 3), {})


def test_installed_record_cannot_authorize_substituted_payload(tmp_path):
    import base64
    import csv

    module = load()
    root = tmp_path / "venv"
    site = root / "site"
    info = site / "probe-1.0.dist-info"
    info.mkdir(parents=True)
    payload = site / "probe.py"
    payload.write_bytes(b"new")
    record = info / "RECORD"
    digest = base64.urlsafe_b64encode(hashlib.sha256(b"new").digest()).decode().rstrip("=")
    with record.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["probe.py", "sha256=" + digest, 3])
        writer.writerow(["probe-1.0.dist-info/RECORD", "", ""])
    claims = {
        payload: ("probe", ("payload", hashlib.sha256(b"old").hexdigest(), 3)),
        record: ("probe", ("record", None, None)),
    }
    with pytest.raises(module.InstallError, match="INSTALLED_WHEEL_BYTES_MISMATCH"):
        module.installed_identity(root, (claims, {info: "probe"}, "a" * 64), {})


def test_installed_record_absolute_and_relative_alias_rejected(tmp_path):
    import base64
    import csv

    module = load()
    root = tmp_path / "venv"
    site = root / "site"
    info = site / "probe-1.0.dist-info"
    info.mkdir(parents=True)
    payload = site / "probe.py"
    payload.write_bytes(b"ok")
    record = info / "RECORD"
    digest = base64.urlsafe_b64encode(hashlib.sha256(b"ok").digest()).decode().rstrip("=")
    with record.open("w", newline="") as stream:
        writer = csv.writer(stream)
        for name in ("probe.py", str(payload)):
            writer.writerow([name, "sha256=" + digest, 2])
        writer.writerow(["probe-1.0.dist-info/RECORD", "", ""])
    claims = {
        payload: ("probe", ("payload", hashlib.sha256(b"ok").hexdigest(), 2)),
        record: ("probe", ("record", None, None)),
    }
    with pytest.raises(module.InstallError, match="INSTALLED_FILE_CONFLICT"):
        module.installed_identity(root, (claims, {info: "probe"}, "a" * 64), {})
