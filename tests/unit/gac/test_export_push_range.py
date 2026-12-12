"""`export-push-range.py` 的范围解析 —— 重点钉住非 fast-forward（force-push）。

缺陷（2026-12-13 实证）：base 取 `merge-base(origin/<branch>, local)`。force-push
重放分支后，远端 tip 不是 local 的祖先，merge-base 落在**旧** base 上，于是范围
把「远端有而本地没有」的 commit 的净效果算进本次交付 —— 实测范围变成
`6c3997f90..HEAD`，把上游已合并的 `.omo/debt/…` 改动算成本次交付，
`write-owner-audit` 当场假报。

修法：非 fast-forward 时改用 `merge-base(origin/main, local)` —— 即「本分支相对
main 交付了什么」。这不是 SKIP：范围仍然解析出来，判据照样跑。
"""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "bin" / "gac" / "export-push-range.py"


def _load():
    spec = importlib.util.spec_from_file_location("export_push_range", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = _load()


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=True
    ).stdout.strip()


def _commit(repo: Path, name: str) -> str:
    _git(repo, "commit", "--allow-empty", "-q", "-m", name)
    return _git(repo, "rev-parse", "HEAD")


def _make_repo(tmp_path: Path) -> Path:
    """构造 main(A→M) / 旧分支(A→O) / 重放分支(M→N) 三岔历史。"""
    repo = tmp_path / "r"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    a = _commit(repo, "A")
    m = _commit(repo, "M")  # main 前进 (模拟上游合入了 #6148)
    _git(repo, "checkout", "-q", "-b", "agent/x", a)
    o = _commit(repo, "O")  # 旧分支 tip (远端当前指向它)
    _git(repo, "checkout", "-q", "main")
    _git(repo, "checkout", "-q", "-b", "rebuild", m)
    n = _commit(repo, "N")  # 重放后的分支 tip
    _git(repo, "checkout", "-q", "main")
    # remote-tracking refs: 远端 agent/x 仍在 O, 远端 main 在 M
    _git(repo, "update-ref", "refs/remotes/origin/agent/x", o)
    _git(repo, "update-ref", "refs/remotes/origin/main", m)
    _git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    _git(repo, "branch", "-q", "-D", "agent/x")
    _git(repo, "branch", "-q", "-D", "rebuild")
    _git(repo, "checkout", "-q", "-b", "agent/x", n)
    return repo


def _resolve(repo: Path, monkeypatch, local_sha: str, remote_sha: str) -> tuple[str, str]:
    monkeypatch.setattr(MODULE, "WORKSPACE", repo)
    refs = repo / "refs.txt"
    refs.write_text(f"refs/heads/agent/x {local_sha} refs/heads/agent/x {remote_sha}\n")
    return MODULE.resolve_range(str(refs))


def test_fast_forward_uses_remote_tip_as_base(tmp_path, monkeypatch) -> None:
    """FF：范围 = 远端 tip..local (既有语义不变)。"""
    repo = _make_repo(tmp_path)
    m = _git(repo, "rev-parse", "refs/remotes/origin/main")
    n = _git(repo, "rev-parse", "HEAD")
    # 真 FF: 远端 agent/x 的 tip 就是 m, 且 m 是 local 的祖先
    _git(repo, "update-ref", "refs/remotes/origin/agent/x", m)
    rng, reason = _resolve(repo, monkeypatch, n, m)
    assert reason == "", reason
    assert rng == f"{m}..{n}", rng


def test_non_fast_forward_falls_back_to_main_not_old_base(tmp_path, monkeypatch) -> None:
    """非 FF：范围取 merge-base(origin/main, local)，不取旧远端 tip 的 merge-base。

    旧实现会给 `A..N` —— 把上游 M 的净效果算进本次交付。
    """
    repo = _make_repo(tmp_path)
    a = _git(repo, "rev-parse", "refs/remotes/origin/main~1")
    m = _git(repo, "rev-parse", "refs/remotes/origin/main")
    o = _git(repo, "rev-parse", "refs/remotes/origin/agent/x")
    n = _git(repo, "rev-parse", "HEAD")
    assert o != n
    rng, reason = _resolve(repo, monkeypatch, n, o)
    assert reason == "", reason
    assert rng == f"{m}..{n}", (rng, "应为 main..local")
    assert rng != f"{a}..{n}", "旧 base 会把上游 commit 算进本次交付"


def test_range_diff_excludes_upstream_commits(tmp_path, monkeypatch) -> None:
    """端到端：按解析出的范围取 diff，不该含上游 main 的文件。"""
    repo = _make_repo(tmp_path)
    (repo / "debt.yaml").write_text("upstream\n")
    _git(repo, "add", "debt.yaml")
    _git(repo, "commit", "-q", "-m", "M2")
    m = _git(repo, "rev-parse", "HEAD")
    _git(repo, "update-ref", "refs/remotes/origin/main", m)
    (repo / "gate.py").write_text("mine\n")
    _git(repo, "add", "gate.py")
    _git(repo, "commit", "-q", "-m", "N2")
    n = _git(repo, "rev-parse", "HEAD")
    o = _git(repo, "rev-parse", "refs/remotes/origin/agent/x")
    rng, reason = _resolve(repo, monkeypatch, n, o)
    assert reason == "", reason
    files = _git(repo, "diff", "--name-only", rng).splitlines()
    assert files == ["gate.py"], (rng, files)


def test_unresolvable_is_skip_not_empty_range(tmp_path, monkeypatch) -> None:
    """定不了基 ⇒ range 为空串 (调用方据此 SKIP), 不返回一个错的范围。"""
    repo = _make_repo(tmp_path)
    refs = repo / "refs.txt"
    refs.write_text(f"refs/heads/other {'0' * 40} refs/heads/other {'0' * 40}\n")
    monkeypatch.setattr(MODULE, "WORKSPACE", repo)
    rng, reason = MODULE.resolve_range(str(refs))
    assert rng == "", rng
    assert reason, "SKIP 必须给出理由"


def test_refs_file_absent_is_skip(tmp_path, monkeypatch) -> None:
    repo = tmp_path / "r"
    repo.mkdir()
    monkeypatch.setattr(MODULE, "WORKSPACE", repo)
    rng, reason = MODULE.resolve_range(str(repo / "nope.txt"))
    assert rng == ""
    assert reason
