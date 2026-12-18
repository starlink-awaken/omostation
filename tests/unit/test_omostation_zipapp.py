from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_build_zipapp_and_run_init(tmp_path):
    out = tmp_path / "omostation.pyz"
    build = subprocess.run([sys.executable, str(ROOT / "bin" / "build-omostation-zipapp.py"),
                            "--output", str(out)], capture_output=True, text=True)
    assert build.returncode == 0, build.stderr
    assert out.is_file()
    home = tmp_path / "home"
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin"}
    run = subprocess.run([sys.executable, str(out), "init", "--json"], capture_output=True, text=True, env=env)
    assert run.returncode == 0, run.stderr
    data = json.loads(run.stdout)
    assert data["ok"] is True
    assert (home / ".omostation" / ".omo" / "tasks" / "planned").is_dir()
    assert (home / ".omostation" / "runtime" / "omo").is_dir()
