"""Real launcher lifecycle controls using an inherited-socket HTTP fixture.

No production services, inference, dependencies, or arbitrary PID signalling.
"""

from __future__ import annotations

import concurrent.futures
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "bin/runtime/start-cockpit-dashboard.sh"
FIXTURE = """
import http.server,json,os,signal,socket,sys,threading,time
from pathlib import Path
mode=os.environ.get("FAKE_HEALTH","ok")
if mode=="sleep":
    time.sleep(60)
    raise SystemExit(0)
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path=="/assets/app.js":
            self.send_response(200);self.send_header("Content-Type","application/javascript");self.end_headers();self.wfile.write(b"console.log(1)");return
        if self.path=="/delayed":
            Path(os.environ["REQUEST_MARKER"]).write_text("received")
            time.sleep(float(os.environ["REQUEST_DELAY"]))
        data={"ok":True,"service":"cockpit-dashboard"}
        mime="application/json"
        if mode=="wrong": data["service"]="other"
        if mode=="not-ok": data["ok"]=False
        if mode=="html": mime="text/html"
        payload=json.dumps(data).encode() if mime=="application/json" else b"<html>hello</html>"
        self.send_response(200);self.send_header("Content-Type",mime);self.send_header("Content-Length",str(len(payload)));self.end_headers();self.wfile.write(payload)
        if self.path=="/exit":
            threading.Thread(target=server.shutdown).start()
fd=int(sys.argv[-2]);sock=socket.socket(fileno=fd)
assert sock.getsockname()[1]==int(sys.argv[-1])==int(os.environ["COCKPIT_DASHBOARD_PORT"])
server=http.server.ThreadingHTTPServer(("127.0.0.1",0),Handler,bind_and_activate=False)
server.daemon_threads=False
server.socket.close();server.socket=sock
if mode=="drain":
    def on_term(signum, frame):
        threading.Thread(target=server.shutdown).start()
    signal.signal(signal.SIGTERM,on_term)
server.serve_forever()
server.server_close()
raise SystemExit(7 if mode=="exit-error" else 0)
"""


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def sandbox(tmp_path):
    workspace = tmp_path / "code"
    project = workspace / "projects/cockpit"
    interpreter = project / ".venv/bin/python"
    interpreter.parent.mkdir(parents=True)
    (project / "pyproject.toml").write_text("[project]\nname='mock-cockpit'\nversion='0.0.0'\n")
    fixture = tmp_path / "http_fixture.py"
    fixture.write_text(FIXTURE)
    interpreter.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{fixture}" "$@"\n')
    interpreter.chmod(0o755)
    state = tmp_path / "state"
    env = {
        **os.environ,
        "WORKSPACE": str(workspace),
        "OMOSTATION_STATE_ROOT": str(state),
        "PORT": str(free_port()),
        "COCKPIT_START_TIMEOUT": "2",
        "COCKPIT_BACKEND_ONLY": "1",
    }
    env.pop("UV_PROJECT_ENVIRONMENT", None)

    def run(cmd, **extra):
        process = subprocess.run(
            [str(SCRIPT), cmd, "--json"], cwd=tmp_path, env={**env, **extra}, capture_output=True, text=True, timeout=15
        )
        return process.returncode, json.loads(process.stdout)

    try:
        yield run, env, workspace, state, interpreter
    finally:
        run("stop")


def test_fresh_status_is_read_only(sandbox):
    run, _, workspace, state, _ = sandbox
    rc, value = run("status")
    assert rc == 0 and value["state"] == "STOPPED"
    assert value["termination_outcome"] == "not_started" and value["drain_verified"] is False
    assert run("stop")[0] == 0
    assert not state.exists() and not (workspace / "runtime").exists()


def test_lifecycle_custom_port_state_and_restart(sandbox):
    run, env, workspace, state, _ = sandbox
    rc, result = run("start")
    assert rc == 0 and result["running"] and result["state"] == "RUNNING"
    assert result["port"] == int(env["PORT"]) and result["runtime_verified"] is False
    assert not (workspace / "runtime").exists()
    receipt = state / "runtime/cockpit-dashboard.json"
    first = json.loads(receipt.read_text())["token"]
    assert run("status")[1]["running"]
    assert run("start")[1]["already_running"]
    assert json.loads(receipt.read_text())["token"] == first
    assert run("start", PORT=str(free_port()))[0] != 0
    rc, stopped = run("stop")
    assert rc == 0 and stopped["state"] == "STOPPED"
    assert stopped["termination_outcome"] == "term_requested_exit"
    assert stopped["drain_verified"] is False and stopped["kill_requested"] is False
    assert run("status")[1]["state"] == "STOPPED"
    assert run("start")[0] == 0
    assert json.loads(receipt.read_text())["token"] != first


def test_concurrent_start_reserves_single_instance(sandbox):
    run, *_ = sandbox
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        values = list(pool.map(lambda _: run("start"), range(2)))
    assert any(rc == 0 for rc, _ in values)
    assert run("status")[1]["state"] == "RUNNING"
    assert sum(p.get("already_running") is False for _, p in values) == 1


@pytest.mark.parametrize("mode", ["sleep", "wrong", "html", "not-ok"])
def test_no_false_ready_and_owned_cleanup(sandbox, mode):
    run, env, *_ = sandbox
    rc, value = run("start", FAKE_HEALTH=mode, COCKPIT_START_TIMEOUT="0.7")
    assert rc != 0 and not value["running"]
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", int(env["PORT"])))
    assert not run("status")[1]["running"]


def test_busy_port_refused_without_touching_owner(sandbox):
    run, env, *_ = sandbox
    with socket.socket() as other:
        other.bind(("127.0.0.1", int(env["PORT"])))
        other.listen()
        rc, result = run("start")
        assert rc != 0 and result["reason"].startswith("PORT_IN_USE")
        assert other.getsockname()[1] == int(env["PORT"])


def test_legacy_pid_never_signalled(sandbox):
    run, _, _, state, _ = sandbox
    runtime = state / "runtime"
    runtime.mkdir(parents=True)
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        (runtime / "cockpit-dashboard.pid").write_text(str(proc.pid))
        for command in ("start", "stop", "status"):
            rc, result = run(command)
            assert rc != 0 and "LEGACY_PID_UNVERIFIED" in result["reason"]
            assert proc.poll() is None
    finally:
        proc.terminate()
        proc.wait(timeout=3)
        (runtime / "cockpit-dashboard.pid").unlink()


def test_unowned_stale_receipt_fail_closed(sandbox):
    run, env, _, state, _ = sandbox
    runtime = state / "runtime"
    runtime.mkdir(parents=True)
    (runtime / "cockpit-dashboard.json").write_text(
        json.dumps(
            {
                "schema": "cockpit-dashboard-lifecycle/v1",
                "token": "a" * 32,
                "port": int(env["PORT"]),
                "state": "STARTING",
            }
        )
    )
    for command in ("start", "status", "stop"):
        rc, result = run(command)
        assert rc != 0 and "OWNERSHIP_LOST" in result["reason"]
    (runtime / "cockpit-dashboard.json").unlink()


def test_missing_install_and_invalid_port(sandbox):
    run, _, _, _, interpreter = sandbox
    assert run("start", PORT="0")[1]["reason"] == "INVALID_PORT_OR_TIMEOUT"
    interpreter.unlink()
    assert run("start")[1]["reason"].startswith("COCKPIT_NOT_INSTALLED")


def test_malformed_receipt_fail_closed(sandbox):
    run, _, _, state, _ = sandbox
    runtime = state / "runtime"
    runtime.mkdir(parents=True)
    path = runtime / "cockpit-dashboard.json"
    path.write_text("not json")
    for command in ("start", "status", "stop"):
        rc, result = run(command)
        assert rc != 0 and "RECORD_INVALID" in result["reason"]
        assert path.read_text() == "not json"
    path.unlink()


def test_product_requires_and_serves_built_module(sandbox):
    run, _, workspace, _, _ = sandbox
    assert run("start", COCKPIT_BACKEND_ONLY="0")[1]["reason"].startswith("UI_ASSETS_MISSING")
    dist = workspace / "projects/cockpit-ui/dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text('<script type="module" src="/assets/app.js"></script>')
    assert run("start", COCKPIT_BACKEND_ONLY="0")[1]["reason"].startswith("UI_ASSETS_MISSING")
    (dist / "assets/app.js").write_text("console.log(1)")
    rc, result = run("start", COCKPIT_BACKEND_ONLY="0")
    assert rc == 0 and result["ui_mode"] == "product" and result["ui_assets_verified"]
    assert result["browser_verified"] is False
    (dist / "assets/app.js").unlink()
    rc, result = run("status")
    assert rc != 0 and result["state"] == "DEGRADED_UI_ASSETS" and result["backend_alive"]


def read_http(port, path):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f"http://127.0.0.1:{port}{path}", timeout=12) as response:
        return response.status


@pytest.mark.parametrize("delay,expected_rc,outcome,exit_code", [
    (1, 0, "term_requested_exit", 0),
    (8, 2, "forced_kill", -9),
])
def test_stop_inflight_outcome_and_restart(sandbox, tmp_path, delay, expected_rc, outcome, exit_code):
    run, env, _, _, _ = sandbox
    marker = tmp_path / "request-received"
    assert run("start", FAKE_HEALTH="drain", REQUEST_MARKER=str(marker), REQUEST_DELAY=str(delay))[0] == 0
    port = int(env["PORT"])
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(read_http, port, "/delayed")
        deadline = time.monotonic() + 3
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert marker.exists() and not pending.done()
        rc, stopped = run("stop")
        assert rc == expected_rc and stopped["state"] == "STOPPED"
        assert stopped["termination_outcome"] == outcome and stopped["last_exit_code"] == exit_code
        assert stopped["stop_requested"] is True and stopped["term_requested"] is True
        assert stopped["drain_verified"] is False
        assert stopped["kill_requested"] is (expected_rc != 0)
        if expected_rc == 0:
            assert pending.result() == 200
        else:
            with pytest.raises(OSError):
                pending.result()
    assert run("status")[1]["termination_outcome"] == outcome
    assert run("stop")[0] == expected_rc
    assert run("start")[0] == 0


@pytest.mark.parametrize("mode,expected,code", [
    ("exit-clean", "natural_exit", 0),
    ("exit-error", "unexpected_exit", 7),
])
def test_unsolicited_exit_is_not_a_successful_stop(sandbox, mode, expected, code):
    run, env, _, _, _ = sandbox
    assert run("start", FAKE_HEALTH=mode)[0] == 0
    assert read_http(env["PORT"], "/exit") == 200
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        _, value = run("status")
        if value["state"] == "FAILED":
            break
        time.sleep(0.05)
    assert value["termination_outcome"] == expected and value["last_exit_code"] == code
    assert value["stop_requested"] is False
    rc, result = run("stop")
    assert rc == 2 and result["state"] == "FAILED"
    assert result["drain_verified"] is False


def test_legacy_terminal_outcome_not_invented(sandbox):
    run, env, _, state, _ = sandbox
    runtime = state / "runtime"
    runtime.mkdir(parents=True)
    (runtime / "cockpit-dashboard.json").write_text(json.dumps({
        "schema": "cockpit-dashboard-lifecycle/v1",
        "token": "a" * 32, "port": int(env["PORT"]),
        "state": "STOPPED", "exit_code": -15,
    }))
    assert run("status")[1]["termination_outcome"] == "not_measured"
    rc, stopped = run("stop")
    assert rc == 2 and stopped["state"] == "STOPPED"
    assert stopped["drain_verified"] is False
