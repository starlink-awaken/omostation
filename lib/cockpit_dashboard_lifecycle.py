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
import signal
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
TERMINAL_OUTCOMES = frozenset({
    "term_requested_exit", "term_requested_exit_error", "forced_kill",
    "kill_attempted_exit", "natural_exit", "unexpected_exit", "supervisor_error",
})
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
        elif tag == "link" and row.get("href") and row.get("rel") in {"modulepreload", "stylesheet", "icon"}:
            kind = {"stylesheet": "style", "modulepreload": "preload", "icon": "icon"}[row["rel"]]
            self.entries.append((row["href"], kind))


def ui_build(dist: Path) -> tuple[bool, str | None]:
    """Check the generated HTML's local asset references, not browser usability."""
    try:
        index = dist / "index.html"
        if index.is_symlink() or not index.is_file() or index.stat().st_size > 256 * 1024:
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
            root_icon = kind == "icon" and parsed.path in {"/favicon.ico", "/favicon.svg", "/icons.svg"}
            if (not parsed.path.startswith("/assets/") and not root_icon) or parsed.query or parsed.fragment:
                return False, None
            if parsed.path.startswith("/assets/") and (dist / "assets").is_symlink():
                return False, None
            if kind == "module" and not parsed.path.endswith((".js", ".mjs")):
                return False, None
            raw_candidate = dist / parsed.path.lstrip("/")
            candidate = raw_candidate.resolve()
            if raw_candidate.is_symlink() or not candidate.is_relative_to(dist.resolve()) or not candidate.is_file() or candidate.stat().st_size == 0:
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
        # Termination of a process cannot attest to completion of its requests.
        "drain_verified": False,
        "termination_outcome": "not_measured",
        "log": str(directory / "cockpit-dashboard.log"),
    }
    if (directory / "cockpit-dashboard.pid").exists() or (directory / "cockpit-dashboard.pid").is_symlink():
        return {**value, "state": "LEGACY_UNVERIFIED"}
    if (receipt.exists() or receipt.is_symlink()) and not record:
        return {**value, "state": "RECORD_INVALID"}
    if not active(directory):
        if record.get("state") == "STARTING":
            return {**value, "state": "OWNERSHIP_LOST", "port": record["port"]}
        outcome = record.get("termination_outcome")
        if not isinstance(outcome, str) or outcome not in TERMINAL_OUTCOMES:
            outcome = "not_measured" if record else "not_started"
        if outcome == "term_requested_exit" and not (
            record.get("stop_requested") is True and record.get("term_requested") is True
            and record.get("kill_requested") is False and type(record.get("exit_code")) is int
            and record["exit_code"] in (0, -signal.SIGTERM)
        ):
            outcome = "not_measured"
        if outcome == "forced_kill" and not (
            record.get("kill_requested") is True and record.get("exit_code") == -signal.SIGKILL
        ):
            outcome = "not_measured"
        return {
            **value,
            "state": record.get("state") if record.get("state") in {"FAILED", "STOPPED"} else "STOPPED",
            "last_exit_code": record.get("exit_code"),
            "termination_outcome": outcome,
            "stop_requested": record.get("stop_requested") if type(record.get("stop_requested")) is bool else None,
            "term_requested": record.get("term_requested") if type(record.get("term_requested")) is bool else None,
            "kill_requested": record.get("kill_requested") if type(record.get("kill_requested")) is bool else None,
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
    term_requested = False
    kill_requested = False
    exit_code = None
    outcome = "supervisor_error"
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
                term_requested = True
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    kill_requested = True
                    child.kill()
                    child.wait(timeout=2)
                break
            time.sleep(0.15)
        exit_code = child.wait()
        if kill_requested:
            outcome = "forced_kill" if exit_code == -signal.SIGKILL else "kill_attempted_exit"
        elif stopping:
            # Uvicorn may re-raise SIGTERM after application shutdown.
            # This only establishes exit within the TERM window, not drain.
            outcome = "term_requested_exit" if exit_code in (0, -signal.SIGTERM) else "term_requested_exit_error"
        else:
            outcome = "natural_exit" if exit_code == 0 else "unexpected_exit"
        return 0 if outcome == "term_requested_exit" else (2 if stopping else exit_code)
    except (OSError, subprocess.SubprocessError):
        return 1
    finally:
        try:
            if child is not None and child.poll() is None:
                # Still only the child this supervisor owns. Cleanup can fail;
                # never replace unknown evidence with a successful exit code.
                kill_requested = True
                try:
                    child.kill()
                    child.wait(timeout=2)
                except (OSError, subprocess.SubprocessError):
                    pass
            if child is not None:
                exit_code = child.poll()
            if fd >= 0:
                os.close(fd)
            publish(
                receipt,
                {**record,
                 "state": "STOPPED" if stopping and exit_code is not None else "FAILED",
                 "exit_code": exit_code,
                 "termination_outcome": outcome,
                 "stop_requested": stopping,
                 "term_requested": term_requested,
                 "kill_requested": kill_requested,
                 "drain_verified": False},
            )
        finally:
            os.close(lock_fd)  # releasing the inode, never unlinking it


def stop_result(value: dict) -> int:
    """Zero means no instance existed or the owned TERM request reaped its child."""
    if value["state"] == "STOPPED" and value.get("termination_outcome") in {
        "not_started", "term_requested_exit",
    }:
        return 0
    return 2


def emit(value: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(value))
    else:
        print(f"Cockpit Dashboard: {value['state']}" + (f" ({value['url']})" if value.get("url") else ""))
        if value.get("termination_outcome") not in (None, "not_started") and value.get("state") in {"STOPPED", "FAILED"}:
            print(f"termination: {value['termination_outcome']}; drain not verified")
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
                # Retain the prior outcome instead of making repeated stops
                # erase a forced, unexpected, or unmeasured termination.
                current = report(directory)
                emit(current, args.json)
                return stop_result(current)
            record = owned_record(receipt)
            if not record or record.get("state") != "STARTING":
                return fail("OWNERSHIP_UNVERIFIED: no signal sent")
            publish(stopfile, {"token": record["token"]})
            deadline = time.monotonic() + 9
            while active(directory) and time.monotonic() < deadline:
                time.sleep(0.1)
            if active(directory):
                return fail("STOP_TIMEOUT: no external process signalled")
            completed = owned_record(receipt)
            result = report(directory)
            if completed.get("token") != record["token"] or owned_record(receipt).get("token") != record["token"]:
                return fail("STOP_OWNERSHIP_CHANGED: requested instance outcome unverified")
            emit(result, args.json)
            return stop_result(result)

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
