#!/usr/bin/env python3
"""Install a reviewed Cockpit release in a new explicit offline virtualenv.

No service activation, provisioning, external probes or task dispatch.
"""

from __future__ import annotations

import argparse
import base64
import collections
import configparser
import csv
import email.parser
import hashlib
import io
import json
import os
import platform
import re
import signal
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath


class InstallError(ValueError):
    pass


IDENTITY = (
    'import json,platform,sys,sysconfig;print(json.dumps({"platform":sys.platform,'
    '"machine":platform.machine(),"implementation":platform.python_implementation(),'
    '"version":list(sys.version_info[:3]),"prefix":sys.prefix,"base_prefix":sys.base_prefix,'
    '"executable":sys.executable,"base_executable":sys._base_executable,'
    '"purelib":sysconfig.get_path("purelib"),"platlib":sysconfig.get_path("platlib"),"scripts":sysconfig.get_path("scripts")}))'
)
SHA = re.compile(r"[0-9a-f]{64}")
PIN = re.compile(r"[0-9a-f]{40}")
REQUIREMENT = re.compile(r"([a-zA-Z0-9_.-]+)==[a-zA-Z0-9.!+_-]+ --hash=sha256:[0-9a-f]{64}")
MAX_RESULT_BYTES = 1024 * 1024


def host_compatible():
    return sys.platform == "linux" and platform.machine().lower() in {"x86_64", "amd64"}


def canonical_dir(path):
    path = Path(path)
    if not path.is_absolute() or path.resolve() != path or not path.is_dir():
        raise InstallError("INPUT_NOT_CANONICAL_DIRECTORY")
    return path


def tool(path, expected):
    path = Path(path)
    if (
        not path.is_absolute()
        or path.resolve() != path
        or not path.is_file()
        or not os.access(path, os.X_OK)
        or not SHA.fullmatch(expected)
    ):
        raise InstallError("TOOL_NOT_EXPLICIT_REVIEWED_EXECUTABLE")
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != expected:
        raise InstallError("TOOL_DIGEST_MISMATCH")
    return path


def new_destination(path, inputs):
    path = Path(path)
    if (
        not path.is_absolute()
        or path.parent.resolve() != path.parent
        or not path.parent.is_dir()
        or path.exists()
        or path.is_symlink()
    ):
        raise InstallError("DESTINATION_NOT_NEW")
    if any(path.is_relative_to(p) or p.is_relative_to(path) for p in inputs):
        raise InstallError("DESTINATION_OVERLAPS_INPUT")
    return path


def clean_env(path):
    for name in ("home", "config", "cache", "tmp", "python-install"):
        (path / name).mkdir(mode=0o700)
    return {
        "PATH": "/usr/bin:/bin",
        "LC_ALL": "C.UTF-8",
        "HOME": str(path / "home"),
        "XDG_CONFIG_HOME": str(path / "config"),
        "XDG_CACHE_HOME": str(path / "cache"),
        "TMPDIR": str(path / "tmp"),
        "UV_CACHE_DIR": str(path / "cache"),
        "UV_PYTHON_INSTALL_DIR": str(path / "python-install"),
        "UV_OFFLINE": "1",
        "UV_NO_CONFIG": "1",
        "UV_PYTHON_DOWNLOADS": "never",
        "PIP_NO_INDEX": "1",
        "PIP_CONFIG_FILE": os.devnull,
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONNOUSERSITE": "1",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
    }


def run_child(command, *, env, cwd, label, timeout):
    out = cwd / (label + ".stdout.log")
    err = cwd / (label + ".stderr.log")
    with out.open("xb") as stdout, err.open("xb") as stderr:
        proc = subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
            start_new_session=True,
        )
        try:
            status = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
            raise InstallError("COMMAND_TIMEOUT:" + label) from exc
    if status != 0:
        raise InstallError("COMMAND_FAILED:" + label)
    if out.stat().st_size > MAX_RESULT_BYTES:
        raise InstallError("COMMAND_OUTPUT_TOO_LARGE:" + label)
    return out.read_text()


def parse_receipt(output, label):
    try:
        value = json.loads(output)
    except (ValueError, TypeError) as exc:
        raise InstallError("INVALID_RECEIPT:" + label) from exc
    if not isinstance(value, dict):
        raise InstallError("INVALID_RECEIPT:" + label)
    return value


def identity_ok(data):
    version = data.get("version")
    return (
        data.get("platform") == "linux"
        and isinstance(data.get("machine"), str)
        and data["machine"].lower() in {"x86_64", "amd64"}
        and data.get("implementation") == "CPython"
        and isinstance(version, list)
        and len(version) == 3
        and all(type(part) is int and part >= 0 for part in version)
        and version[:2] == [3, 13]
        and all(
            isinstance(data.get(key), str) and Path(data[key]).is_absolute()
            for key in ("prefix", "base_prefix", "executable", "base_executable", "purelib", "platlib", "scripts")
        )
    )


def requirements(path, expected_count):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_RESULT_BYTES:
        raise InstallError("REQUIREMENTS_NOT_HASH_PINNED")
    names = set()
    for line in path.read_text().splitlines():
        match = REQUIREMENT.fullmatch(line)
        name = re.sub(r"[-_.]+", "-", match.group(1).lower()) if match else None
        if not match or name in names:
            raise InstallError("REQUIREMENTS_NOT_HASH_PINNED")
        names.add(name)
    if type(expected_count) is not int or expected_count <= 0 or len(names) != expected_count:
        raise InstallError("REQUIREMENTS_NOT_HASH_PINNED")


def companion(name):
    path = Path(__file__).resolve().with_name(name)
    if not path.is_file() or path.is_symlink():
        raise InstallError("NATIVE_COMPANION_MISSING")
    return str(path)


def publish(path, value):
    with tempfile.NamedTemporaryFile(
        mode="w", prefix=".receipt-", dir=path.parent, delete=False, encoding="utf-8"
    ) as stream:
        temp = Path(stream.name)
        try:
            json.dump(value, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
            os.link(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def sha_file(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def hashed(data):
    return hashlib.sha256(data).hexdigest(), len(data)


def record_digest(value):
    if not isinstance(value, str) or not re.fullmatch(r"sha256=[A-Za-z0-9_-]{43}", value):
        raise InstallError("RECORD_HASH_REQUIRED")
    return base64.urlsafe_b64decode(value[7:] + "=").hex()


def safe_member(name):
    p = PurePosixPath(name)
    if (
        not name
        or "\\" in name
        or p.is_absolute()
        or any(x in {".", ".."} for x in name.split("/"))
        or p.as_posix() != name
        or "\x00" in name
    ):
        raise InstallError("UNSAFE_WHEEL_MEMBER")
    return p


def normalized_name(name):
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
        raise InstallError("INVALID_DISTRIBUTION_NAME")
    return re.sub(r"[-_.]+", "-", name.lower())


def claim_file(claims, path, owner, value, reserved):
    if path in reserved:
        raise InstallError(f"INSTALLED_FILE_CONFLICT:{path}:{owner}:venv")
    if path in claims:
        raise InstallError(f"INSTALLED_FILE_CONFLICT:{path}:{claims[path][0]}:{owner}")
    claims[path] = (owner, value)


def canonical_file(path, root):
    original = Path(path)
    path = Path(os.path.normpath(original))
    if not path.is_relative_to(root) or original.resolve() != path or path.resolve() != path or not path.is_file():
        raise InstallError(f"INSTALLED_FILE_UNSAFE_OR_MISSING:{path}")
    return path


def snapshot_venv(root):
    result = {}
    for folder, dirs, files in os.walk(root, followlinks=False):
        base = Path(folder)
        for name in [*dirs, *files]:
            p = base / name
            if p.is_symlink():
                result[p] = ("link", os.readlink(p))
            elif p.is_file():
                result[p] = ("file", sha_file(p), p.stat().st_size)
            elif not p.is_dir():
                raise InstallError(f"UNSAFE_VENV_ENTRY:{p}")
    return result


def console_script(name, value, interpreter):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", name) or name in {".", ".."}:
        raise InstallError("UNSAFE_CONSOLE_ENTRY")
    m = re.fullmatch(
        r"([A-Za-z_][A-Za-z0-9_.]*):([A-Za-z_][A-Za-z0-9_]*)(?:\s*\[[A-Za-z0-9_, .-]+\])?",
        value.strip(),
    )
    if not m:
        raise InstallError("UNSUPPORTED_CONSOLE_ENTRY")
    module, func = m.groups()
    # Bind the reviewed uv script format, including the canonical shebang and target.
    return (
        f"#!{interpreter}\n# -*- coding: utf-8 -*-\n"
        f"import sys\nfrom {module} import {func}\n"
        'if __name__ == "__main__":\n'
        '    if sys.argv[0].endswith("-script.pyw"):\n'
        "        sys.argv[0] = sys.argv[0][:-11]\n"
        '    elif sys.argv[0].endswith(".exe"):\n'
        "        sys.argv[0] = sys.argv[0][:-4]\n"
        f"    sys.exit({func}())\n"
    ).encode()


def wheel_plan(bundle, wheelhouse, count, requirement_path, identity, venv, reserved):
    """Build a global, per-file expected ownership map from the verified authority."""
    manifest_path = canonical_file(wheelhouse / "wheelhouse-manifest.json", wheelhouse)
    source_manifest = canonical_file(bundle / "workspace/scripts/release-dependencies/cockpit-manifest.json", bundle)
    data = json.loads(manifest_path.read_bytes())
    source = json.loads(source_manifest.read_bytes())
    if sha_file(manifest_path) != source.get("cold_wheelhouse_manifest_sha256"):
        raise InstallError("WHEELHOUSE_MANIFEST_DIGEST_MISMATCH")
    if (
        data.get("wheel_count") != count
        or sha_file(requirement_path) != data.get("requirements_sha256")
        or not isinstance(data.get("records"), list)
        or len(data["records"]) != count
    ):
        raise InstallError("WHEELHOUSE_MANIFEST_IDENTITY_MISMATCH")
    locked = {}
    for line in requirement_path.read_text().splitlines():
        name, rest = line.split("==", 1)
        version, digest = rest.split(" --hash=sha256:", 1)
        locked[normalized_name(name)] = (version, digest)
    site = Path(identity["purelib"])
    platlib = Path(identity["platlib"])
    scripts = Path(identity["scripts"])
    if site != platlib or scripts != venv / "bin" or not site.is_relative_to(venv):
        raise InstallError("UNSUPPORTED_INSTALL_SCHEME")
    if any(p.resolve() != p or not p.is_dir() for p in (site, scripts)):
        raise InstallError("UNSAFE_INSTALL_SCHEME")
    claims, infos, names = {}, {}, set()
    interpreter = scripts / "python"
    for row in data["records"]:
        owner = normalized_name(row["name"])
        if owner in names or locked.get(owner) != (row["version"], row["sha256"]):
            raise InstallError("WHEEL_REQUIREMENT_IDENTITY_MISMATCH")
        names.add(owner)
        n = row["wheel"]
        if Path(n).name != n or not n.endswith(".whl"):
            raise InstallError("INVALID_WHEEL_FILENAME")
        wheel = canonical_file(wheelhouse / n, wheelhouse)
        if wheel.stat().st_size != row["size"] or sha_file(wheel) != row["sha256"]:
            raise InstallError("WHEEL_DIGEST_MISMATCH")
        with zipfile.ZipFile(wheel) as archive:
            members = {}
            for info in archive.infolist():
                if info.is_dir():
                    continue
                path = safe_member(info.filename)
                if info.filename in members or stat.S_ISLNK(info.external_attr >> 16):
                    raise InstallError("UNSAFE_OR_DUPLICATE_WHEEL_MEMBER")
                members[info.filename] = path
            records = [n for n in members if n.endswith(".dist-info/RECORD")]
            if len(records) != 1:
                raise InstallError("WHEEL_RECORD_MISSING_OR_AMBIGUOUS")
            record = records[0]
            info_dir = record.rsplit("/", 1)[0]
            if "/" in info_dir:
                raise InstallError("UNSAFE_DIST_INFO")
            metadata = email.parser.BytesParser().parsebytes(archive.read(info_dir + "/METADATA"))
            if normalized_name(metadata["Name"]) != owner or metadata["Version"] != row["version"]:
                raise InstallError("WHEEL_METADATA_IDENTITY_MISMATCH")
            info_path = site / info_dir
            if info_path in infos:
                raise InstallError("DIST_INFO_OWNERSHIP_CONFLICT")
            infos[info_path] = owner
            seen = set()
            for member, digest, size in csv.reader(io.StringIO(archive.read(record).decode("utf-8"))):
                if member in seen or member not in members:
                    raise InstallError("WHEEL_RECORD_MEMBER_MISMATCH")
                seen.add(member)
                if member == record:
                    if digest or size:
                        raise InstallError("WHEEL_RECORD_SELF_HASH_UNEXPECTED")
                    continue
                original = archive.read(member)
                if hashed(original) != (record_digest(digest), int(size)):
                    raise InstallError("WHEEL_RECORD_BYTES_MISMATCH")
                kind = "payload"
                parts = members[member].parts
                if parts[0].endswith(".data"):
                    if len(parts) < 3 or parts[0][:-5] != info_dir[:-10]:
                        raise InstallError("UNSUPPORTED_WHEEL_DATA")
                    category, tail = parts[1], parts[2:]
                    if category in {"purelib", "platlib"}:
                        target = site.joinpath(*tail)
                    elif category == "scripts":
                        target = scripts.joinpath(*tail)
                        if original.startswith(b"#!python\n"):
                            original = b"#!" + str(interpreter).encode() + b"\n" + original[len(b"#!python\n") :]
                            kind = "script_rewrite"
                        elif original.startswith(b"#!pythonw\n"):
                            original = b"#!" + str(interpreter).encode() + b"\n" + original[len(b"#!pythonw\n") :]
                            kind = "script_rewrite"
                    else:
                        raise InstallError("UNSUPPORTED_WHEEL_DATA_SCHEME")
                else:
                    target = site.joinpath(*parts)
                claim_file(claims, target, owner, (kind, *hashed(original)), reserved)
            if seen != set(members):
                raise InstallError("WHEEL_RECORD_INCOMPLETE")
            ep = info_dir + "/entry_points.txt"
            if ep in members:
                parser = configparser.ConfigParser(interpolation=None)
                parser.optionxform = str
                parser.read_string(archive.read(ep).decode("utf-8"))
                if parser.defaults():
                    raise InstallError("UNSUPPORTED_ENTRY_POINT_DEFAULTS")
                for group in ("console_scripts", "gui_scripts"):
                    if parser.has_section(group):
                        for key, value in parser.items(group):
                            script = console_script(key, value, interpreter)
                            claim_file(claims, scripts / key, owner, ("console", *hashed(script)), reserved)
            # Generated metadata is distinct from original wheel payload.
            for meta in ("RECORD", "INSTALLER", "REQUESTED", "uv_cache.json"):
                expected = {
                    "INSTALLER": ("generated", *hashed(b"uv")),
                    "REQUESTED": ("generated", *hashed(b"")),
                    "RECORD": ("record", None, None),
                    "uv_cache.json": ("uv_metadata", None, None),
                }[meta]
                claim_file(claims, info_path / meta, owner, expected, reserved)
    if names != set(locked):
        raise InstallError("WHEEL_REQUIREMENT_COVERAGE_MISMATCH")
    return claims, infos, sha_file(manifest_path)


def installed_identity(venv, plan, reserved):
    claims, infos, manifest_hash = plan
    observed = {}
    counts = collections.Counter()
    site = next(iter(infos)).parent
    for info, owner in sorted(infos.items()):
        record = canonical_file(info / "RECORD", venv)
        with record.open(encoding="utf-8", newline="") as stream:
            for name, digest, size in csv.reader(stream):
                if not name or "\\" in name or "\x00" in name:
                    raise InstallError("INSTALLED_RECORD_UNSAFE")
                path = canonical_file(site / name, venv)
                claim_file(observed, path, owner, None, reserved)
                expected = claims.get(path)
                if expected is None or expected[0] != owner:
                    raise InstallError(f"INSTALLED_RECORD_UNBOUND:{path}:{owner}")
                kind, expected_hash, expected_size = expected[1]
                if kind == "record":
                    if path != record or digest or size:
                        raise InstallError("INSTALLED_RECORD_SELF_INVALID")
                    counts["record_files"] += 1
                    continue
                actual = (sha_file(path), path.stat().st_size)
                if actual != (record_digest(digest), int(size)):
                    raise InstallError(f"INSTALLED_RECORD_BYTES_MISMATCH:{path}")
                if expected_hash is not None and actual != (expected_hash, expected_size):
                    raise InstallError(f"INSTALLED_WHEEL_BYTES_MISMATCH:{path}")
                if kind == "uv_metadata" and not isinstance(json.loads(path.read_bytes()), dict):
                    raise InstallError("INVALID_UV_GENERATED_METADATA")
                counts[kind] += 1
                counts["installed_record_hashes"] += 1
    if set(observed) != set(claims):
        raise InstallError("INSTALLED_RECORD_COVERAGE_MISMATCH")
    current = snapshot_venv(venv)
    if set(current) != set(reserved) | set(claims):
        raise InstallError(
            "INSTALLED_UNBOUND_FILES:"
            + ",".join(str(p.relative_to(venv)) for p in sorted(set(current) ^ (set(reserved) | set(claims)))[:8])
        )
    if any(current.get(p) != value for p, value in reserved.items()):
        raise InstallError("VENV_BASE_FILES_CHANGED")
    return {
        "state": "INSTALLED_FILE_IDENTITY_VERIFIED",
        "wheelhouse_manifest_sha256": manifest_hash,
        "distributions": len(infos),
        "installed_files": len(observed),
        "payload_files": counts["payload"] + counts["script_rewrite"],
        "payload_byte_identical": counts["payload"],
        "script_shebang_transforms": counts["script_rewrite"],
        "console_files": counts["console"],
        "installed_record_hashes": counts["installed_record_hashes"],
        "record_files": counts["record_files"],
    }


def install(
    *,
    bundle,
    wheelhouse,
    ui_artifact,
    ui_manifest_sha256,
    root_pin,
    python,
    python_sha256,
    uv,
    uv_sha256,
    destination,
):
    if not host_compatible():
        raise InstallError("TARGET_PLATFORM_UNSUPPORTED")
    if os.geteuid() == 0:
        raise InstallError("UNPRIVILEGED_INSTALL_REQUIRED")
    if not PIN.fullmatch(root_pin) or not SHA.fullmatch(ui_manifest_sha256):
        raise InstallError("EXPECTED_RELEASE_IDENTITY_REQUIRED")
    bundle, wheelhouse, ui_artifact = map(canonical_dir, (bundle, wheelhouse, ui_artifact))
    python = tool(python, python_sha256)
    uv = tool(uv, uv_sha256)
    if any(p.is_relative_to(directory) for p in (python, uv) for directory in (bundle, wheelhouse, ui_artifact)):
        raise InstallError("TOOL_IN_TEMPORARY_INPUT")
    dest = new_destination(destination, (bundle, wheelhouse, ui_artifact, python, uv))
    dest.mkdir(mode=0o700, exist_ok=False)
    stage = "prepare"
    install_started = False
    try:
        env = clean_env(dest)

        def child(label, command, timeout):
            nonlocal stage
            stage = label
            return run_child(
                [str(x) for x in command],
                env=env,
                cwd=dest,
                label=label,
                timeout=timeout,
            )

        baseline = parse_receipt(child("platform", [python, "-B", "-I", "-c", IDENTITY], 30), "platform")
        if (
            not identity_ok(baseline)
            or baseline.get("prefix") != baseline.get("base_prefix")
            or Path(baseline["executable"]).resolve() != python
            or Path(baseline["base_executable"]).resolve() != python
        ):
            raise InstallError("EXPLICIT_BASE_PYTHON_REQUIRED")
        common = [
            "--bundle",
            bundle,
            "--wheelhouse",
            wheelhouse,
            "--ui-artifact",
            ui_artifact,
            "--ui-manifest-sha256",
            ui_manifest_sha256,
        ]
        proof = parse_receipt(
            child(
                "artifact_verification",
                [
                    python,
                    "-B",
                    "-I",
                    companion("prepare_cockpit_release_dependencies.py"),
                    *common,
                ],
                300,
            ),
            "artifact_verification",
        )
        if (
            proof.get("root_pin") != root_pin
            or proof.get("state") not in {"LOCK_VALIDATED", "LOCK_STAGED"}
            or proof.get("source_pin_check") != "MATCH_SELECTED_SCOPE"
            or not SHA.fullmatch(proof.get("source_lock_sha256", ""))
            or proof.get("runtime_verified") is not False
            or proof.get("installation_performed") is not False
            or proof.get("install_performed") is not False
            or proof.get("wheelhouse_verified") is not True
            or proof.get("ui_artifact_verified") is not True
            or proof.get("target_platform_compatible") is not True
            or proof.get("ui_manifest_sha256") != ui_manifest_sha256
        ):
            raise InstallError("ARTIFACT_COMPATIBILITY_UNVERIFIED")
        requirement_path = wheelhouse / "requirements-wheelhouse.txt"
        requirements(requirement_path, proof.get("wheel_count"))
        venv = dest / "venv"
        if venv.exists() or venv.is_symlink():
            raise InstallError("VENV_DESTINATION_NOT_NEW")
        tool(python, python_sha256)
        tool(uv, uv_sha256)
        child("create_venv", [uv, "venv", "--python", python, venv], 120)
        venv_python = venv / "bin/python"
        if (
            not venv.is_dir()
            or venv.resolve() != venv
            or not venv_python.is_file()
            or not os.access(venv_python, os.X_OK)
        ):
            raise InstallError("VENV_IDENTITY_MISMATCH")
        identity = parse_receipt(
            child("venv_identity", [venv_python, "-B", "-I", "-c", IDENTITY], 30),
            "venv_identity",
        )
        if (
            not identity_ok(identity)
            or identity.get("prefix") != str(venv)
            or identity.get("base_prefix") != baseline.get("base_prefix")
            or identity.get("version") != baseline.get("version")
            or identity.get("executable") != str(venv_python)
            or Path(identity["base_executable"]).resolve() != python
            or venv_python.resolve() != python
        ):
            raise InstallError("VENV_IDENTITY_MISMATCH")
        stage = "wheel_file_plan"
        reserved = snapshot_venv(venv)
        plan = wheel_plan(bundle, wheelhouse, proof["wheel_count"], requirement_path, identity, venv, reserved)
        tool(uv, uv_sha256)
        install_started = True
        child(
            "sync",
            [
                uv,
                "pip",
                "sync",
                "--python",
                venv_python,
                "--offline",
                "--no-index",
                "--require-hashes",
                "--link-mode",
                "copy",
                "--find-links",
                wheelhouse,
                requirement_path,
            ],
            900,
        )
        child("dependency_check", [uv, "pip", "check", "--python", venv_python], 120)
        stage = "installed_file_identity"
        # uv creates an empty environment lock independently of wheel RECORDs.
        # Reserve only this exact, verified tool-owned file (never generic extras).
        lockfile = venv / ".lock"
        if lockfile.exists() and lockfile not in reserved:
            if lockfile.is_symlink() or not lockfile.is_file() or lockfile.stat().st_size != 0 or lockfile in plan[0]:
                raise InstallError("VENV_LOCK_IDENTITY_INVALID")
            reserved[lockfile] = ("file", hashlib.sha256(b"").hexdigest(), 0)
        file_identity = installed_identity(venv, plan, reserved)
        smoke = parse_receipt(
            child(
                "passive_smoke",
                [
                    venv_python,
                    "-B",
                    "-I",
                    companion("verify_cockpit_passive_install.py"),
                    *common,
                    "--destination",
                    dest / "passive-smoke",
                ],
                300,
            ),
            "passive_smoke",
        )
        if (
            smoke.get("state") != "PASSIVE_INSTALL_VERIFIED"
            or smoke.get("root_pin") != root_pin
            or smoke.get("source_lock_sha256") != proof.get("source_lock_sha256")
            or smoke.get("health_http") != 200
            or smoke.get("router_health_http") != 200
            or smoke.get("missing_api_http") != 404
            or smoke.get("missing_asset_http") != 404
            or smoke.get("spa_deep_link_http") != 200
            or smoke.get("external_io_fenced") is not True
            or smoke.get("io_fence_scope") != "PYTHON_AUDIT_EVENTS_ONLY"
            or type(smoke.get("installed_distribution_count")) is not int
            or smoke.get("installed_distribution_count") != proof.get("wheel_count")
            or type(smoke.get("static_files_byte_matched")) is not int
            or type(proof.get("ui_file_count")) is not int
            or proof["ui_file_count"] <= 0
            or smoke.get("static_files_byte_matched") != proof.get("ui_file_count")
            or smoke.get("lifespan_started") is not False
            or smoke.get("runtime_verified") is not False
            or smoke.get("production_release") is not False
        ):
            raise InstallError("PASSIVE_INSTALL_EVIDENCE_UNVERIFIED")
        stage = "cache_detach"
        # Preserve the private cache for diagnostics while proving the venv no longer needs it.
        (dest / "cache").rename(dest / "cache-retained")
        (dest / "cache").mkdir(mode=0o700)
        tool(python, python_sha256)
        final_identity = parse_receipt(
            child("persistent_identity", [venv_python, "-B", "-I", "-c", IDENTITY], 30), "persistent_identity"
        )
        if final_identity != identity or venv_python.resolve() != python:
            raise InstallError("PERSISTENT_INTERPRETER_IDENTITY_MISMATCH")
        stage = "installed_file_readback"
        if installed_identity(venv, plan, reserved) != file_identity:
            raise InstallError("INSTALLED_FILE_READBACK_MISMATCH")
        result = {
            "schema": "omo-cockpit-offline-install/v1",
            "state": "OFFLINE_INSTALL_VERIFIED",
            "root_pin": root_pin,
            "python_sha256": python_sha256,
            "uv_sha256": uv_sha256,
            "venv": str(venv),
            "dependency_and_ui_proof": proof,
            "passive_smoke": smoke,
            "installed_file_identity": file_identity,
            "persistent_interpreter_identity": final_identity,
            "private_cache_detached": True,
            "install_performed": True,
            "runtime_verified": False,
            "production_release": False,
        }
        publish(dest / "receipt.json", result)
        return result
    except (OSError, ValueError, TypeError, KeyError, csv.Error, configparser.Error, zipfile.BadZipFile) as exc:
        reason = str(exc) if isinstance(exc, InstallError) else type(exc).__name__
        publish(
            dest / "failure.json",
            {
                "state": "BLOCKED",
                "stage": stage,
                "reason": reason,
                "install_may_be_partial": install_started,
                "runtime_verified": False,
                "production_release": False,
            },
        )
        raise InstallError(reason) from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("bundle", "wheelhouse", "ui-artifact", "python", "uv", "destination"):
        parser.add_argument("--" + name, required=True, type=Path)
    for name in ("ui-manifest-sha256", "root-pin", "python-sha256", "uv-sha256"):
        parser.add_argument("--" + name, required=True)
    try:
        print(json.dumps(install(**vars(parser.parse_args())), indent=2))
        return 0
    except (OSError, ValueError, TypeError, KeyError, csv.Error, configparser.Error, zipfile.BadZipFile) as exc:
        print(
            json.dumps(
                {
                    "state": "BLOCKED",
                    "reason": str(exc) if isinstance(exc, InstallError) else type(exc).__name__,
                    "runtime_verified": False,
                    "production_release": False,
                }
            )
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
