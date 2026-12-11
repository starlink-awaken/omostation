"""测试 check-orphan-files.py"""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent.parent / "bin" / "gac" / "check-orphan-files.py"


def load_module():
    spec = importlib.util.spec_from_file_location(
        "check_orphan_files", str(SCRIPT))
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
    subprocess.run(["git", "init", str(workspace)], check=True,
                   capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@test.com"],
                   cwd=workspace, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"],
                   cwd=workspace, capture_output=True)


class TestScanFiles:
    def test_scan_omo_dir(self, tmp_path):
        setup_git(tmp_path)
        omo_dir = tmp_path / ".omo"
        omo_dir.mkdir()
        (omo_dir / "test.yaml").write_text("key: value")
        (omo_dir / "script.py").write_text("print('hello')")
        mod = load_module()
        files = mod.scan_files(tmp_path, [".omo"])
        assert len(files) == 2
        assert ".omo/test.yaml" in files
        assert ".omo/script.py" in files

    def test_scan_bin_dir(self, tmp_path):
        setup_git(tmp_path)
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        (bin_dir / "test.sh").write_text("#!/bin/bash\necho hello")
        mod = load_module()
        files = mod.scan_files(tmp_path, ["bin"])
        assert len(files) == 1
        assert "bin/test.sh" in files

    def test_scan_nonexistent_dir(self, tmp_path):
        setup_git(tmp_path)
        mod = load_module()
        files = mod.scan_files(tmp_path, ["nonexistent"])
        assert files == []


class TestFindReferences:
    def test_find_referenced_file(self, tmp_path):
        setup_git(tmp_path)
        (tmp_path / "README.md").write_text("See test.py for details")
        (tmp_path / "test.py").write_text("print('hello')")
        subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"],
                       cwd=tmp_path, capture_output=True)
        mod = load_module()
        refs = mod.find_references(tmp_path, "test.py")
        assert "README.md" in refs


class TestRunChecks:
    def test_no_orphans(self, tmp_path):
        setup_git(tmp_path)
        (tmp_path / "README.md").write_text("See script.py")
        script_dir = tmp_path / "bin"
        script_dir.mkdir()
        (script_dir / "script.py").write_text("print('hello')")
        subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"],
                       cwd=tmp_path, capture_output=True)
        mod = load_module()
        results = mod.run_checks(tmp_path, ["bin"])
        assert results["orphaned_count"] == 0


class TestCLI:
    def test_json_output(self, tmp_path):
        setup_git(tmp_path)
        (tmp_path / "README.md").write_text("See script.py")
        script_dir = tmp_path / "bin"
        script_dir.mkdir()
        (script_dir / "script.py").write_text("print('hello')")
        subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"],
                       cwd=tmp_path, capture_output=True)
        result = run_script("--json", workspace=tmp_path)
        assert result.returncode == 0
        data = json.loads(result.stdout)
        assert "total_files" in data
        assert "referenced" in data
        assert "orphaned_count" in data
        assert "orphaned_files" in data

    def test_custom_dirs(self, tmp_path):
        setup_git(tmp_path)
        custom_dir = tmp_path / "custom"
        custom_dir.mkdir()
        (custom_dir / "file.py").write_text("x = 1")
        subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"],
                       cwd=tmp_path, capture_output=True)
        result = run_script("--json", "--dirs", "custom", workspace=tmp_path)
        assert result.returncode == 0
        data = json.loads(result.stdout)
        assert data["total_files"] >= 0


class TestAhoCorasick:
    """多模式匹配器本体 —— 后缀/重叠关系是最容易写错的地方。"""

    def test_overlapping_and_suffix_patterns(self):
        mod = load_module()
        ac = mod._AhoCorasick(["foo", "bar.foo", "foo.py", "xyz"])
        text = "a foo.py and bar.foo but nothing else"
        # 0=foo 命中（foo.py / bar.foo 里都有），1=bar.foo，2=foo.py；3=xyz 未命中
        assert sorted(set(ac.iter_matches(text))) == [0, 1, 2]

    def test_no_match_yields_nothing(self):
        mod = load_module()
        ac = mod._AhoCorasick(["alpha", "beta"])
        assert list(ac.iter_matches("gamma delta")) == []

    def test_patterns_longer_than_text(self):
        mod = load_module()
        ac = mod._AhoCorasick(["a-very-long-pattern-that-cannot-fit"])
        assert list(ac.iter_matches("short")) == []


class TestRunChecksCostModel:
    """牙齿：旧实现每个候选两次 `git grep -l`（本仓 1.6 万次子进程 ⇒ 780s 跑不完，
    债 CHECK-ORPHAN-FILES-UNUSABLE-COST）。新实现必须零 `git grep` 调用。"""

    def test_no_per_file_git_grep(self, tmp_path, monkeypatch):
        setup_git(tmp_path)
        (tmp_path / "README.md").write_text("m0 m1 m2 m3 m4")
        b = tmp_path / "bin"
        b.mkdir()
        for i in range(5):
            (b / f"m{i}.py").write_text("x = 1")
        subprocess.run(["git", "add", "README.md", "bin"], cwd=tmp_path,
                       capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path,
                       capture_output=True)

        mod = load_module()
        calls = []
        real = subprocess.run

        def counting(*args, **kwargs):
            calls.append(args[0])
            return real(*args, **kwargs)

        monkeypatch.setattr(mod.subprocess, "run", counting)
        res = mod.run_checks(tmp_path, ["bin"])
        assert res["orphaned_count"] == 0, res
        assert not any("grep" in c for c in calls), f"仍有 git grep 调用: {calls}"

    def test_untracked_mention_does_not_count_as_reference(self, tmp_path):
        """与 `git grep` 同口径：未跟踪文件不参与引用检索。"""
        setup_git(tmp_path)
        (tmp_path / "README.md").write_text("nothing here")
        b = tmp_path / "bin"
        b.mkdir()
        (b / "lonely.py").write_text("x = 1")
        (tmp_path / "untracked.md").write_text("see lonely.py")
        subprocess.run(["git", "add", "README.md", "bin/lonely.py"],
                       cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path,
                       capture_output=True)
        mod = load_module()
        res = mod.run_checks(tmp_path, ["bin"])
        assert [o["path"] for o in res["orphaned_files"]] == ["bin/lonely.py"]

    def test_self_reference_does_not_count(self, tmp_path):
        """文件提到自己的名字不算被引用（旧实现同样排除自身）。"""
        setup_git(tmp_path)
        b = tmp_path / "bin"
        b.mkdir()
        (b / "selfref.py").write_text("# see selfref.py for details")
        subprocess.run(["git", "add", "bin"], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path,
                       capture_output=True)
        mod = load_module()
        res = mod.run_checks(tmp_path, ["bin"])
        assert [o["path"] for o in res["orphaned_files"]] == ["bin/selfref.py"]
