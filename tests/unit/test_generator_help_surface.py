"""生成器脚本的 `--help` 面 (GENERATOR-SCRIPTS-IGNORE-HELP)。

背景 (2026-12-08 实测): 5 个生成器**没有 argparse**, `--help` 只是被忽略, 于是照常执行 ——
它们会重写**受跟踪**文档/注册表 (`docs/INDEX-TOOLS.md` / `docs/INDEX-AGENTS.md` /
`.omo/_truth/registry/external-channels.yaml` / `docs/generated/scene-card-lineage.yaml`),
把干净检出弄脏; `gen-agent-redlines.py` 更把 `sys.argv[1]` 当输出路径,
`--help` 直接在 cwd 打出一个叫 `--help` 的文件。

判据: `--help` 要么真的输出帮助, 要么显式拒绝未知参数 —— 不能「忽略后照常执行」。
本文件把这条钉住, 新增同类生成器时请一并加进来。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

GENERATORS = [
    "bin/mof/gen-agent-redlines.py",
    "bin/ssot/gen-tools-index.py",
    "bin/ssot/gen-agents-index.py",
    "bin/ssot/gen-external-channels-inventory.py",
    "bin/ssot/gen-scene-card-lineage.py",
]


def _run(script: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(ROOT / script), *args],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )


def test_generators_support_help() -> None:
    """`--help` 必须输出 usage 且 rc=0, 而不是照常执行。"""
    for script in GENERATORS:
        r = _run(script, "--help")
        assert r.returncode == 0, f"{script}: --help rc={r.returncode} (被忽略后执行了？)"
        assert "usage:" in r.stdout, (
            f"{script}: --help 没输出 usage —— 生成器忽略未知参数后会重写受跟踪文档"
        )


def test_generators_reject_unknown_flags() -> None:
    """未知 flag 必须报错, 不能静默执行。"""
    for script in GENERATORS:
        r = _run(script, "--definitely-not-a-flag")
        assert r.returncode != 0, f"{script}: 未知参数被静默接受"
        assert "unrecognized arguments" in (r.stderr + r.stdout), (
            f"{script}: 未给出 unrecognized arguments 报错"
        )


def test_gen_agent_redlines_help_does_not_create_a_file(tmp_path) -> None:
    """回归本体: `--help` 不得在 cwd 落出一个叫 `--help` 的文件。

    原实现 `OUTPUT = sys.argv[1] if len(sys.argv) > 1 else 默认` ⇒
    `python3 gen-agent-redlines.py --help` 把帮助旗标当成了输出路径。
    """
    script = tmp_path / "cwd"
    script.mkdir()
    r = subprocess.run(
        [sys.executable, str(ROOT / "bin/mof/gen-agent-redlines.py"), "--help"],
        cwd=script, capture_output=True, text=True, timeout=60,
    )
    assert r.returncode == 0
    assert "usage:" in r.stdout
    assert not (script / "--help").exists(), "--help 被当成输出路径, 落了一个文件"
    assert list(script.iterdir()) == [], f"cwd 里多了东西: {list(script.iterdir())}"
