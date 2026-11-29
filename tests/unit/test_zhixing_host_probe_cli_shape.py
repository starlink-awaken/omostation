"""宿主资产的 CLI 调用形状守卫 —— 资产里的旗标必须被目标脚本的 argparse 接受。

背景 (BET-Y2Q4-T10-374, 2026-11-29): `bin/panorama/assets/host/refresh.py.asset` 的
`probe_scheduler()` 调 `bin/scheduler-compile.py --check --json`，而该脚本的 argparse
**没有 `--json`**:

    $ python3 bin/scheduler-compile.py --check --json
    scheduler-compile.py: error: unrecognized arguments: --json

`bounded_probe()` 捕获异常后返回错误标记 ⇒ 不崩整轮刷新，但 scheduler 那一格永远
「没测成」: 既不是 DEGRADED 也不是 OK。

问题不是这一处，而是「资产里的命令串」与「目标脚本的 argparse 契约」之间**没有任何
机械连接** —— 下一次没人会再扫一遍。本用例把这条连接做成机械的:

- 扫 `bin/panorama/assets/**/*.asset`，用 **AST**(不是正则)取出对**仓内脚本**的命令
  列表字面量;
- 逐条起真实子进程跑目标脚本的 `--help`，用 usage 文本核对每个旗标是否被接受。

判据只用 `--help` 的 usage 文本，**不执行目标脚本的业务逻辑** ⇒ 不读宿主态、
不产生副作用(`scheduler-compile --check` 会读 launchd 面，所以它只出现在「探针可执行性」
那条用例里，且那条只断言「能解析出 JSON 且有 ok 键」，不断言具体门禁数 ——
宿主态差异不得让用例变红)。
"""

from __future__ import annotations

import ast
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ASSET_ROOT = ROOT / "bin" / "panorama" / "assets"
SCHEDULER_REL = "bin/scheduler-compile.py"


def _python_assets() -> list[Path]:
    return sorted(p for p in ASSET_ROOT.rglob("*.py.asset") if p.is_file())


def _in_repo_commands(asset: Path) -> list[tuple[str, list[str]]]:
    """取出该资产里对仓内脚本的命令列表字面量 → [(脚本相对路径, 旗标列表)]。

    只认**列表字面量**里的仓内脚本路径；旗标取脚本元素**之后**的 `-` 开头字符串
    —— 解释器自身的旗标(如 `-B`)在脚本之前，不属于目标脚本的契约。
    """
    tree = ast.parse(asset.read_text(encoding="utf-8"), filename=str(asset))
    found: list[tuple[str, list[str]]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.List):
            continue
        script_at = None
        for idx, elem in enumerate(node.elts):
            if (
                isinstance(elem, ast.Constant)
                and isinstance(elem.value, str)
                and elem.value.startswith("bin/")
                and elem.value.endswith(".py")
            ):
                script_at = idx
                break
        if script_at is None:
            continue
        script = node.elts[script_at].value
        flags = [
            e.value
            for e in node.elts[script_at + 1:]
            if isinstance(e, ast.Constant) and isinstance(e.value, str) and e.value.startswith("-")
        ]
        found.append((script, flags))
    return found


def _all_in_repo_commands() -> list[tuple[Path, str, list[str]]]:
    out: list[tuple[Path, str, list[str]]] = []
    for asset in _python_assets():
        for script, flags in _in_repo_commands(asset):
            out.append((asset, script, flags))
    return out


def _help_text(script: Path) -> str:
    proc = subprocess.run(
        [sys.executable, str(script), "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )
    return proc.stdout + proc.stderr


def _interpreter_with_yaml() -> str | None:
    """找一个能 import yaml 的解释器 —— `scheduler-compile.py` 依赖 PyYAML。

    `uv run` 会把 venv 的 bin 目录顶到 PATH 最前，`python3` 会解析到没有 PyYAML 的
    venv 解释器 ⇒ 这里显式带上系统解释器的绝对路径。
    """
    candidates = [
        sys.executable,
        shutil.which("python3"),
        "/opt/homebrew/bin/python3",
        "/usr/bin/python3",
    ]
    for exe in candidates:
        if not exe:
            continue
        try:
            probe = subprocess.run(
                [exe, "-c", "import yaml"], capture_output=True, timeout=60
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if probe.returncode == 0:
            return exe
    return None


def test_instrument_finds_the_known_in_repo_invocations() -> None:
    """守卫本身要能看见东西 —— 扫描器失灵时不能让用例变成空绿。"""
    found = _all_in_repo_commands()
    scripts = {script for _, script, _ in found}
    assert SCHEDULER_REL in scripts, "扫描器没找到 scheduler 探针调用"
    assert "bin/gac/meta-doctor.py" in scripts, "扫描器没找到 meta-doctor 探针调用"
    assert len(found) >= 3, f"扫到的仓内调用过少 ({len(found)})，扫描口径可能失效"


def test_every_in_repo_flag_is_accepted_by_the_target_script() -> None:
    """硬不变量: 资产里的命令串必须被目标脚本的 argparse 接受。"""
    problems: list[str] = []
    for asset, script, flags in _all_in_repo_commands():
        target = ROOT / script
        if not target.is_file():
            problems.append(f"{asset.relative_to(ROOT)}: 目标脚本不存在 {script}")
            continue
        usage = _help_text(target)
        if not usage.strip():
            problems.append(f"{asset.relative_to(ROOT)}: {script} --help 无输出，判据失灵")
            continue
        for flag in flags:
            if flag not in usage:
                problems.append(
                    f"{asset.relative_to(ROOT)}: {script} 不接受 {flag}(usage 文本里没有)"
                )
    assert not problems, "资产里的旗标不被目标脚本接受:\n" + "\n".join(problems)


def test_scheduler_probe_does_not_pass_the_unsupported_json_flag() -> None:
    """回归钉住: 那个想当然的旗标不许被顺手加回来。"""
    sched = [
        (script, flags)
        for _, script, flags in _all_in_repo_commands()
        if script.endswith("scheduler-compile.py")
    ]
    assert sched, "找不到 scheduler 探针命令"
    for script, flags in sched:
        assert "--json" not in flags, f"{script} 的探针又传了 --json"
        assert "--check" in flags, f"{script} 的探针丢了 --check"


def test_scheduler_compile_usage_contract() -> None:
    """`--check` 在、`--json` 不在 —— argparse 的 usage 文本是权威契约面。"""
    usage = _help_text(ROOT / SCHEDULER_REL)
    assert "--check" in usage
    assert "--json" not in usage


def test_scheduler_probe_is_executable_and_keeps_its_read_shape() -> None:
    """探针可执行性: 仓根执行 `--check` 能拿到 JSON 且含 `ok` 键(读数形态没变)。

    只断言形状，不断言具体门禁数 —— 宿主态差异不得让用例变红。
    """
    exe = _interpreter_with_yaml()
    if exe is None:
        pytest.skip("没有带 PyYAML 的解释器，无法核对读数形态")

    bad = subprocess.run(
        [exe, SCHEDULER_REL, "--check", "--json"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert "unrecognized arguments" in (bad.stderr + bad.stdout), (
        "scheduler-compile.py 开始接受 --json 了 —— 探针里那句想当然的旗标不再是死参数，"
        "本用例与资产修复需要重新对齐"
    )

    good = subprocess.run(
        [exe, SCHEDULER_REL, "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert "unrecognized arguments" not in (good.stderr + good.stdout)
    if not good.stdout.strip():
        pytest.skip("scheduler-compile --check 无输出(宿主态不可用)，读数形态在本机无法核对")
    payload = json.loads(good.stdout.strip().splitlines()[-1])
    assert "ok" in payload, "读数形态变了: 不再是含 ok 键的 JSON"
