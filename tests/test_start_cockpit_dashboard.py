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
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "bin/runtime/start-cockpit-dashboard.sh"
FIXTURE = """\nimport http.server,json,os,socket,sys,time\nmode=os.environ.get("FAKE_HEALTH","ok")\nif mode=="sleep":\n    time.sleep(60)\n    raise SystemExit(0)\nclass Handler(http.server.BaseHTTPRequestHandler):\n    def do_GET(self):\n        if self.path=="/assets/app.js":\n            self.send_response(200);self.send_header("Content-Type","application/javascript");self.end_headers();self.wfile.write(b"console.log(1)");return\n        data={"ok":True,"service":"cockpit-dashboard"}\n        mime="application/json"\n        if mode=="wrong": data["service"]="other"\n        if mode=="not-ok": data["ok"]=False\n        if mode=="html": mime="text/html"\n        payload=json.dumps(data).encode() if mime=="application/json" else b"<html>hello</html>"\n        self.send_response(200);self.send_header("Content-Type",mime);self.send_header("Content-Length",str(len(payload)));self.end_headers();self.wfile.write(payload)\nfd=int(sys.argv[-2]);sock=socket.socket(fileno=fd)\nassert sock.getsockname()[1]==int(sys.argv[-1])==int(os.environ["COCKPIT_DASHBOARD_PORT"])\nserver=http.server.HTTPServer(("127.0.0.1",0),Handler,bind_and_activate=False)\nserver.socket.close();server.socket=sock;server.serve_forever()\n"""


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
    assert run("status")[1]["state"] == "STOPPED"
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
    assert run("stop")[1]["state"] == "STOPPED"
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
