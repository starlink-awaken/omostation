"""pre-push 网络预检不得依赖 GNU `timeout`。

背景（2026-12-14）：`bin/gac/pre-push-network-check.sh` 用 `timeout 2 ssh ...`
做连通性探测。retro BET-Y1Q4-T10-133 明确「不要用 GNU `timeout`」，理由是
**当时**的 macOS 没有该命令；本机装了 coreutils 所以一直没暴露。

⚠️ 平台事实（本文件被测的判据就建立在这上面，别绕过）：
macOS **15 (Sequoia) 起** `/usr/bin/timeout` 已是系统自带（本机 macOS 27 实测
存在且可跑），所以「无 timeout」只发生在 **macOS ≤14** 与未装 coreutils 的环境。
本测试用**真隔离 PATH** 复刻那个环境，而不是把 PATH 前缀换掉就自称隔离 ——
第一版测试就是那样，结果 `/usr/bin/timeout` 仍在解析面上，变异对照跑不出来。

判据：PATH 里没有 `timeout` 时，预检退回 ssh 自己的 `ConnectTimeout`，
探测成功就不许输出「不可达」。
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "bin" / "gac" / "pre-push-network-check.sh"

# 脚本实际用到的外部命令（`command` / `printf` 是内建，列出来是为了不漏）
NEEDED = ("bash", "cat", "git", "grep", "sed", "printf")


def _write_executable(path: Path, body: str) -> None:
    path.write_text(f"#!/bin/sh\n{body}", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def _isolated_path(tmp_path: Path, *, with_timeout: bool) -> Path:
    """造一个**只含脚本所需命令**的 PATH 目录 —— 不含 `timeout`（除非显式加）。"""
    bin_dir = tmp_path / "isolated-bin"
    bin_dir.mkdir()
    for name in NEEDED:
        real = shutil.which(name)
        assert real, f"宿主上找不到 {name}，无法构造隔离 PATH"
        (bin_dir / name).symlink_to(real)
    _write_executable(bin_dir / "ssh", "exit 0\n")  # 桩: 连通
    if with_timeout:
        _write_executable(bin_dir / "timeout", "shift\nexec \"$@\"\n")
    return bin_dir


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "remote", "add", "probe", "git@github.com:x/y.git"],
        check=True,
    )
    return repo


def _run(repo: Path, stub_dir: Path, extra_env: dict | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PATH"] = str(stub_dir)  # 只有桩 + 显式链接进来的命令, 没有别的
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        ["bash", str(SCRIPT), "probe"],
        capture_output=True,
        text=True,
        cwd=repo,
        env=env,
        check=False,
    )


def test_probe_passes_without_gnu_timeout(tmp_path: Path) -> None:
    """PATH 里没有 `timeout` ⇒ 退回 ssh 的 ConnectTimeout，探测成功、不误报。"""
    stubs = _isolated_path(tmp_path, with_timeout=False)
    result = _run(_repo(tmp_path), stubs)
    assert result.returncode == 0, result.stderr
    assert "不可达" not in result.stdout, result.stdout


def test_probe_uses_timeout_when_available(tmp_path: Path) -> None:
    """正控制：有 `timeout` 时它确实被用上（桩会写一个标记文件）。

    这条与上一条一起，才证明「无 timeout 时不误报」不是因为探测整块没跑。
    （`ssh_probe` 把 stderr 导向 /dev/null，所以只能靠标记文件观测。）
    """
    stubs = _isolated_path(tmp_path, with_timeout=True)
    marker = tmp_path / "timeout-used"
    stubs.joinpath("timeout").write_text(
        f'#!/bin/sh\necho yes > {marker}\nshift\nexec "$@"\n', encoding="utf-8"
    )
    result = _run(_repo(tmp_path), stubs)
    assert result.returncode == 0, result.stderr
    assert marker.read_text(encoding="utf-8").strip() == "yes", "timeout 没被用上"


def test_probe_reports_unreachable_when_ssh_fails(tmp_path: Path) -> None:
    """反例保护：ssh 真连不上时**必须**报 —— 否则这条预检就空转了。"""
    stubs = _isolated_path(tmp_path, with_timeout=False)
    _write_executable(stubs / "ssh", "exit 255\n")
    result = _run(_repo(tmp_path), stubs)
    assert "不可达" in result.stdout, result.stdout
