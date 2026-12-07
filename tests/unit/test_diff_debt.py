"""测试 check-diff-debt.py — BET-Y1Q4-T10-146"""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent.parent / "bin" / "gac" / "check-diff-debt.py"


def load_module():
    spec = importlib.util.spec_from_file_location(
        "check_diff_debt", str(SCRIPT))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_script(*args, workspace=None):
    cmd = [sys.executable, str(SCRIPT)]
    if workspace:
        cmd += ["--workspace", str(workspace)]
    cmd += list(args)
    return subprocess.run(cmd, capture_output=True, text=True)


def setup_git(workspace):
    # 显式 -b main: 被检脚本的默认 base ref 就是 main, 而 `git init` 建在哪个分支
    # 取决于 init.defaultBranch —— 本机全局与 Xcode 系统 gitconfig 都配了 main,
    # CI 两边都没有 ⇒ 不写死就当场 `无法解析 ref 'main'`。
    subprocess.run(["git", "init", "-q", "-b", "main", str(workspace)], check=True,
                   capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@test.com"],
                   cwd=workspace, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"],
                   cwd=workspace, capture_output=True)


class TestScanDebtMarkers:
    def test_find_todos(self, tmp_path):
        setup_git(tmp_path)
        (tmp_path / "file.py").write_text("# Initial\n")
        subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"],
                       cwd=tmp_path, capture_output=True)
        (tmp_path / "file.py").write_text(
            "# Initial\ndef foo():\n    # TODO: fix this later\n    pass\n")
        subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "commit", "-m", "add TODO"],
                       cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "commit", "-m", "add TODO"],
                       cwd=tmp_path, capture_output=True)
        mod = load_module()
        debts = mod.scan_debt_markers(tmp_path, "file.py", "HEAD~1", "HEAD")
        markers = [d["marker"] for d in debts]
        assert "TODO" in markers


class TestCheckDebtInBase:
    def test_debt_in_base(self, tmp_path):
        setup_git(tmp_path)
        (tmp_path / "file.py").write_text("# HACK: workaround\nx = 1\n")
        subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init with HACK"],
                       cwd=tmp_path, capture_output=True)
        mod = load_module()
        assert mod.check_debt_in_base(tmp_path, "file.py", "HACK", "HEAD") is True

    def test_debt_not_in_base(self, tmp_path):
        setup_git(tmp_path)
        (tmp_path / "file.py").write_text("x = 1\n")
        subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"],
                       cwd=tmp_path, capture_output=True)
        mod = load_module()
        assert mod.check_debt_in_base(tmp_path, "file.py", "FIXME", "HEAD") is False


class TestCLI:
    def test_json_output(self, tmp_path):
        setup_git(tmp_path)
        (tmp_path / "file.py").write_text("x = 1\n")
        subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"],
                       cwd=tmp_path, capture_output=True)
        result = run_script("--json", workspace=tmp_path)
        assert result.returncode == 0
        data = json.loads(result.stdout)
        assert "total_files_scanned" in data
        assert "total_debt_markers" in data
        assert "existing_debt" in data
        assert "new_debt" in data

    def test_no_git_repo(self, tmp_path):
        non_repo = tmp_path / "non-repo"
        non_repo.mkdir()
        result = run_script("--workspace", str(non_repo))
        assert result.returncode != 0

    def test_empty_diff(self, tmp_path):
        setup_git(tmp_path)
        (tmp_path / "file.py").write_text("x = 1\n")
        subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"],
                       cwd=tmp_path, capture_output=True)
        result = run_script("--json", workspace=tmp_path)
        assert result.returncode == 0

    def test_stale_local_main_is_not_used_as_base(self, tmp_path):
        """本地 `main` 停在旧位时，base 必须取 `origin/main`。

        工作树共享 refs，本地 `main` 不会随 `git fetch` 前进。实测（2026-12-07）：
        本地 main 落后 origin/main 87 提交时，`check-diff-debt` 把 #5946 已并入
        的债务标记报成「新增债务」—— 与 PITFALL-COO-006 同族的假结论。
        """
        setup_git(tmp_path)
        f = tmp_path / "file.py"
        f.write_text("x = 1\n")
        subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"],
                       cwd=tmp_path, capture_output=True)

        # 远端前进一格（多了一个债务标记），本地 main 留在原地
        subprocess.run(["git", "checkout", "-q", "-b", "feature"],
                       cwd=tmp_path, capture_output=True)
        f.write_text("x = 1\n# TODO: already on origin/main\n")
        subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "commit", "-m", "add marker"],
                       cwd=tmp_path, capture_output=True)
        remote_sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=tmp_path,
            capture_output=True, text=True).stdout.strip()
        subprocess.run(["git", "update-ref", "refs/remotes/origin/main", remote_sha],
                       cwd=tmp_path, capture_output=True)

        result = run_script("--json", workspace=tmp_path)
        assert result.returncode == 0, result.stderr
        data = json.loads(result.stdout)
        assert data["new_debt"] == [], (
            f"已在 origin/main 的标记被报成新增: {data['new_debt']}"
        )
