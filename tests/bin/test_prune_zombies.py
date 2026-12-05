"""`bin/gac/swarm-prune-zombies.py --dir <tmp>` 的 dry-run 语义。

脚本路径与 cwd 都由本文件的 `__file__` 解析, **不依赖 pytest 的 cwd** ——
CI 是在 `projects/omo` 下跑这个文件的 (workflow 里 `cd projects/omo` 之后的那条
pytest), 旧实现写相对路径 `bin/gac/...` 且不给 `cwd=`, 只有从仓库根跑才过得去
(2026-12-05 实测: 仓库根 121 passed / omo 检出 1 failed)。
"""

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "bin" / "gac" / "swarm-prune-zombies.py"


def test_prune_zombies_dry_run(tmp_path):
    assert SCRIPT.is_file(), f"脚本不在预期位置: {SCRIPT}"
    run_dir = tmp_path / ".omo" / "_delivery" / "agent-workflows" / "runs" / "r1"
    run_dir.mkdir(parents=True)
    # Set mtime to 4 days ago
    past_time = time.time() - (4 * 24 * 3600)
    os.utime(run_dir, (past_time, past_time))

    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--dir", str(tmp_path)],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    assert "Found 1 zombie runs" in result.stdout
    assert run_dir.exists()  # dry-run should not delete
