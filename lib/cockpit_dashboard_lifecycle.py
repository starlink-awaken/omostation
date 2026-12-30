"""Owned, loopback-only lifecycle for the existing Cockpit Dashboard launcher.

The supervisor inherits a lock and a pre-bound socket; it alone can stop its
own child. Status is a bounded, typed HTTP probe, never a PID-file assertion.
No dependency resolution, model launch or machine-level service installation.
"""

from __future__ import annotations

import argparse
import fcntl
import http.client
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin" / "lib"))
from repo_root import code_root, state_root

SCHEMA = "cockpit-dashboard-lifecycle/v1"
TOKEN = re.compile(r"[0-9a-f]{32}\Z")
SERVER = (
    "import socket,sys,uvicorn; "
    "s=socket.socket(fileno=int(sys.argv[1])); "
    "uvicorn.Server(uvicorn.Config('cockpit.dashboard_server:app',host='127.0.0.1',"
    "port=int(sys.argv[2]),log_level='info')).run(sockets=[s])"
)


def publish(path: Path, value: dict) -> None:
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(value, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def read(path: Path) -> dict:
    try:
        if path.is_symlink():
            return {}
        with path.open() as stream:
            value = json.load(stream)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def owned_record(path: Path) -> dict:
    value = read(path)
    port = value.get("port")
    token = value.get("token")
    return (
        value
        if (
            value.get("schema") == SCHEMA
            and type(port) is int
            and 1 <= port <= 65535
            and isinstance(token, str)
            and TOKEN.fullmatch(token)
        )
        else {}
    )


def health(port: int) -> tuple[bool, float]:
    started = time.monotonic()
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=0.6)
    try:
        connection.request("GET", "/api/health")
        response = connection.getresponse()
        mime = response.getheader("Content-Type", "").partition(";")[0].strip().lower()
        if response.status != 200 or mime != "application/json":
            return False, (time.monotonic() - started) * 1000
        body = json.loads(response.read(8193))
        return (
            isinstance(body, dict) and body.get("ok") is True and body.get("service") == "cockpit-dashboard",
            (time.monotonic() - started) * 1000,
        )
    except (OSError, ValueError, http.client.HTTPException):
        return False, (time.monotonic() - started) * 1000
    finally:
        connection.close()


class BuildReferences(HTMLParser):
    def __init__(self):
        super().__init__()
        self.entries: list[tuple[str, str]] = []

    def handle_starttag(self, tag, attrs):
        row = dict(attrs)
        if tag == "script" and row.get("type") == "module" and row.get("src"):
            self.entries.append((row["src"], "module"))
        elif tag == "link" and row.get("href") and row.get("rel") in {"modulepreload", "stylesheet"}:
            kind = "style" if row["rel"] == "stylesheet" else "preload"
            self.entries.append((row["href"], kind))


def ui_build(dist: Path) -> tuple[bool, str | None]:
    """Check the generated HTML's local asset references, not browser usability."""
    try:
        index = dist / "index.html"
        if index.stat().st_size > 256 * 1024:
            return False, None
        reader = BuildReferences()
        reader.feed(index.read_text(encoding="utf-8"))
        primary = None
        if len(reader.entries) > 64:
            return False, None
        for ref, kind in reader.entries:
            parsed = urlsplit(ref)
            if parsed.scheme or parsed.netloc:
                # External stylesheet is optional; never fetch it from the launcher.
                if kind == "style":
                    continue
                return False, None
            if not parsed.path.startswith("/assets/") or parsed.query or parsed.fragment:
                return False, None
            candidate = (dist / parsed.path.lstrip("/")).resolve()
            if not candidate.is_relative_to(dist.resolve()) or not candidate.is_file() or candidate.stat().st_size == 0:
                return False, None
            if kind == "module" and primary is None:
                primary = parsed.path
        return primary is not None, primary
    except (OSError, UnicodeError, ValueError):
        return False, None


def ui_module_served(port: int, path: str) -> bool:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=0.6)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        mime = response.getheader("Content-Type", "").partition(";")[0].strip().lower()
        return (
            response.status == 200 and mime in {"application/javascript", "text/javascript"} and bool(response.read(1))
        )
    except (OSError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def lock_open(path: Path, *, create: bool) -> int | None:
    flags = os.O_RDWR | os.O_NOFOLLOW | (os.O_CREAT if create else 0)
    try:
        fd = os.open(path, flags, 0o600)
    except FileNotFoundError:
        return None
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return -1
    except OSError:
        os.close(fd)
        raise
    return fd


def active(directory: Path) -> bool:
    fd = lock_open(directory / "cockpit-dashboard.lock", create=False)
    if fd == -1:
        return True
    if fd is not None:
        os.close(fd)
    return False


def report(directory: Path) -> dict:
    receipt = directory / "cockpit-dashboard.json"
    record = owned_record(receipt)
    value = {
        "schema": SCHEMA,
        "state": "STOPPED",
        "running": False,
        "runtime_verified": False,
        "log": str(directory / "cockpit-dashboard.log"),
    }
    if (directory / "cockpit-dashboard.pid").exists() or (directory / "cockpit-dashboard.pid").is_symlink():
        return {**value, "state": "LEGACY_UNVERIFIED"}
    if (receipt.exists() or receipt.is_symlink()) and not record:
        return {**value, "state": "RECORD_INVALID"}
    if not active(directory):
        if record.get("state") == "STARTING":
            return {**value, "state": "OWNERSHIP_LOST", "port": record["port"]}
        return {
            **value,
            "state": record.get("state") if record.get("state") in {"FAILED", "STOPPED"} else "STOPPED",
            "last_exit_code": record.get("exit_code"),
        }
    if not record or record.get("state") != "STARTING":
        return {**value, "state": "STARTING_OR_UNVERIFIED"}
    ok, elapsed = health(record["port"])
    ok = ok and active(directory) and owned_record(receipt).get("token") == record["token"]
    mode = record.get("ui_mode", "backend-only")
    present, primary = (
        ui_build(Path(record["ui_dist"]))
        if mode == "product" and isinstance(record.get("ui_dist"), str)
        else (False, None)
    )
    ui_ok = bool(ok and present and primary and ui_module_served(record["port"], primary))
    ready = ok and (mode == "backend-only" or ui_ok)
    # HTTP + static principal module do not prove browser interaction or backends.
    return {
        **value,
        "state": "RUNNING" if ready else ("DEGRADED_UI_ASSETS" if ok else "STARTING_OR_UNHEALTHY"),
        "running": ready,
        "backend_alive": ok,
        "ui_mode": mode,
        "ui_assets_verified": ui_ok,
        "browser_verified": False,
        "port": record["port"],
        "health_ms": round(elapsed, 2),
        "url": f"http://127.0.0.1:{record['port']}",
    }


def serve(directory: Path, workspace: Path, interpreter: str, token: str, port: int, fd: int, lock_fd: int) -> int:
    receipt = directory / "cockpit-dashboard.json"
    request = directory / "cockpit-dashboard.stop.json"
    record = {
        "schema": SCHEMA,
        "token": token,
        "port": port,
        "state": "STARTING",
        "workspace": str(workspace),
        "interpreter": str(interpreter),
        "ui_mode": "backend-only" if os.environ.get("COCKPIT_BACKEND_ONLY") == "1" else "product",
        "ui_dist": os.environ["COCKPIT_UI_DIST"],
    }
    child = None
    stopping = False
    exit_code = 1
    try:
        env = {
            **os.environ,
            "COCKPIT_DASHBOARD_PORT": str(port),
            "COCKPIT_DASHBOARD_HOST": "127.0.0.1",
            "OMOSTATION_ROOT": str(workspace),
            "WORKSPACE": str(workspace),
            "OMOSTATION_STATE_ROOT": str(directory.parent),
        }
        child = subprocess.Popen(
            [interpreter, "-I", "-c", SERVER, str(fd), str(port)],
            cwd=workspace,
            env=env,
            pass_fds=(fd,),
            stdin=subprocess.DEVNULL,
        )
        os.close(fd)
        fd = -1
        while child.poll() is None:
            if read(request).get("token") == token:
                stopping = True
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=2)
                break
            time.sleep(0.15)
        exit_code = child.wait()
        return 0 if stopping else exit_code
    except (OSError, subprocess.SubprocessError):
        return 1
    finally:
        if child is not None and child.poll() is None:
            child.kill()
            child.wait()
        if fd >= 0:
            os.close(fd)
        publish(receipt, {**record, "state": "STOPPED" if stopping else "FAILED", "exit_code": exit_code})
        os.close(lock_fd)  # releasing the inode, never unlinking it


def emit(value: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(value))
    else:
        print(f"Cockpit Dashboard: {value['state']}" + (f" ({value['url']})" if value.get("url") else ""))
        if value.get("reason"):
            print(value["reason"], file=sys.stderr)
        if value.get("log"):
            print(f"log: {value['log']}")


def main(argv: list[str] | None = None) -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "_serve":
        _, _, runtime, workspace, interpreter, token, port, fd, lock = sys.argv
        return serve(Path(runtime), Path(workspace), interpreter, token, int(port), int(fd), int(lock))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", default="start", choices=["start", "status", "stop"])
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    workspace = Path(os.environ.get("WORKSPACE", str(code_root()))).resolve()
    directory = (
        Path(os.environ["OMOSTATION_STATE_ROOT"]).expanduser().resolve()
        if os.environ.get("OMOSTATION_STATE_ROOT")
        else (workspace if "WORKSPACE" in os.environ else state_root())
    ) / "runtime"
    receipt = directory / "cockpit-dashboard.json"
    stopfile = directory / "cockpit-dashboard.stop.json"

    def fail(reason: str) -> int:
        emit(
            {"schema": SCHEMA, "state": "FAILED", "running": False, "runtime_verified": False, "reason": reason},
            args.json,
        )
        return 1

    try:
        current = report(directory)
        if current["state"] == "RECORD_INVALID":
            return fail("RECORD_INVALID: review corrupt lifecycle receipt; no signal sent")
        if current["state"] == "OWNERSHIP_LOST":
            return fail("OWNERSHIP_LOST: review stale supervisor record; no signal sent")
        if current["state"] == "LEGACY_UNVERIFIED":
            return fail("LEGACY_PID_UNVERIFIED: review old instance manually; no signal sent")
        if args.command == "status":
            emit(current, args.json)
            return 0 if current["state"] in {"RUNNING", "STOPPED"} else 1
        if args.command == "stop":
            if not active(directory):
                emit({**current, "state": "STOPPED", "running": False}, args.json)
                return 0
            record = owned_record(receipt)
            if not record or record.get("state") != "STARTING":
                return fail("OWNERSHIP_UNVERIFIED: no signal sent")
            publish(stopfile, {"token": record["token"]})
            deadline = time.monotonic() + 9
            while active(directory) and time.monotonic() < deadline:
                time.sleep(0.1)
            if active(directory):
                return fail("STOP_TIMEOUT: no external process signalled")
            emit(report(directory), args.json)
            return 0

        try:
            port = int(os.environ.get("PORT", os.environ.get("COCKPIT_DASHBOARD_PORT", "8090")))
            timeout = float(os.environ.get("COCKPIT_START_TIMEOUT", "45"))
            if not (1 <= port <= 65535 and 0.2 <= timeout <= 180):
                raise ValueError
        except ValueError:
            return fail("INVALID_PORT_OR_TIMEOUT")
        ui_mode = "backend-only" if os.environ.get("COCKPIT_BACKEND_ONLY") == "1" else "product"
        ui_root = Path(os.environ.get("COCKPIT_UI_ROOT", str(workspace / "projects/cockpit-ui")))
        ui_dist = Path(os.environ.get("COCKPIT_UI_DIST", str(ui_root / "dist"))).expanduser()
        if not ui_dist.is_absolute():
            ui_dist = workspace / ui_dist
        ui_dist = ui_dist.resolve()
        if active(directory):
            if (
                current["running"]
                and current.get("ui_mode") == ui_mode
                and current.get("port") == port
                and owned_record(receipt).get("workspace") == str(workspace)
            ):
                emit({**current, "already_running": True}, args.json)
                return 0
            return fail("INSTANCE_ACTIVE_OR_UNHEALTHY: use status/stop; no replacement")
        project = workspace / "projects/cockpit"
        if not (project / "pyproject.toml").is_file():
            return fail("COCKPIT_SOURCE_MISSING: materialize reviewed sources first")
        venv = Path(os.environ.get("UV_PROJECT_ENVIRONMENT", str(project / ".venv"))).expanduser()
        if not venv.is_absolute():
            venv = project / venv
        interpreter = venv / "bin/python"
        if not interpreter.is_file() or not os.access(interpreter, os.X_OK):
            return fail("COCKPIT_NOT_INSTALLED: run uv sync --project projects/cockpit --no-dev before starting")
        if ui_mode == "product" and not ui_build(ui_dist)[0]:
            return fail(
                "UI_ASSETS_MISSING: run frozen Bun install and build in projects/cockpit-ui; or explicitly choose COCKPIT_BACKEND_ONLY=1"
            )
        directory.mkdir(parents=True, exist_ok=True)
        lock = lock_open(directory / "cockpit-dashboard.lock", create=True)
        if lock is None or lock == -1:
            return fail("INSTANCE_ACTIVE_OR_UNHEALTHY: no replacement")
        token = uuid.uuid4().hex
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as bound:
                bound.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    bound.bind(("127.0.0.1", port))
                except OSError:
                    return fail("PORT_IN_USE: no process altered")
                # Reserve the port until the child inherits this very socket.
                bound.listen(128)
                publish(
                    receipt,
                    {
                        "schema": SCHEMA,
                        "token": token,
                        "port": port,
                        "state": "STARTING",
                        "workspace": str(workspace),
                        "interpreter": str(interpreter),
                        "ui_mode": ui_mode,
                        "ui_dist": str(ui_dist),
                    },
                )
                log_fd = os.open(
                    directory / "cockpit-dashboard.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600
                )
                try:
                    supervisor = subprocess.Popen(
                        [
                            sys.executable,
                            str(Path(__file__).resolve()),
                            "_serve",
                            str(directory),
                            str(workspace),
                            str(interpreter),
                            token,
                            str(port),
                            str(bound.fileno()),
                            str(lock),
                        ],
                        pass_fds=(bound.fileno(), lock),
                        stdin=subprocess.DEVNULL,
                        stdout=log_fd,
                        stderr=log_fd,
                        start_new_session=True,
                        env={**os.environ, "COCKPIT_UI_DIST": str(ui_dist)},
                    )
                finally:
                    os.close(log_fd)
        finally:
            os.close(lock)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and supervisor.poll() is None:
            value = report(directory)
            if value["running"] and owned_record(receipt).get("token") == token:
                emit({**value, "already_running": False}, args.json)
                return 0
            time.sleep(0.15)
        if supervisor.poll() is None:
            publish(stopfile, {"token": token})
            try:
                supervisor.wait(timeout=9)
            except subprocess.TimeoutExpired:
                return fail("START_TIMEOUT_STOP_UNCONFIRMED: inspect status/log")
        return fail("START_FAILED_OR_TIMEOUT: inspect dashboard log")
    except (OSError, subprocess.SubprocessError):
        return fail("LIFECYCLE_IO_ERROR: inspect state directory permissions")


if __name__ == "__main__":
    raise SystemExit(main())
