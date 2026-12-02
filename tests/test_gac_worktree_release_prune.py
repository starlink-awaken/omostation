"""`gac-worktree.sh release` 必须真的剪掉登记的分支 —— 走真实入口的回归。

缺陷（2026-12-02 实测）: release 先释放分支占用锁（`branch-release` 会删掉
`.omo/_delivery/branch-claims/<session>.json`），分支名却在**之后**才解析，
于是 `resolve_branch_for` 回退 `work/<session>`，`prune_local_branch` 永远空转 ——
每次 release 都在主仓留下一条残枝。

用例走真实 CLI 入口而不是抽函数体直接调：后者在 2026-09-28 的 #4513 事故里
全程绿灯 7 周（派发分支被替换，测试绕过接线就钉不住接线）。这里用
`WS_ROOT`/`WS_PARENT` 注入临时仓库，真的执行
`bash bin/gac/gac-worktree.sh release <session>`。
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "bin" / "gac" / "gac-worktree.sh"
RESOLVE_ROOT_REMOTE = ROOT / "bin" / "gac" / "resolve-root-remote.sh"
HYGIENE_AUDIT = ROOT / "bin" / "gac" / "worktree-hygiene-audit.py"
PASW_CORE = ROOT / "lib" / "pasw-core.sh"
SWARM_CLI = ROOT / "bin" / "gac" / "swarm-discipline-cli.py"

SESSION = "release-prune-case"
BRANCH = f"agent/governance-agent/{SESSION}"
WORKTREE = f"ws-{SESSION}"


def _git(path: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(path), *args], capture_output=True, text=True, check=check
    )


def _branch_exists(ws_root: Path) -> bool:
    probe = _git(ws_root, "rev-parse", "--verify", "--quiet", f"refs/heads/{BRANCH}", check=False)
    return probe.returncode == 0


def _build_repo(tmp_path: Path) -> tuple[Path, Path]:
    """构造 (WS_ROOT 仓库, WS_PARENT)；分支已登记在 claim JSON 且已推到远端跟踪引用。"""
    ws_root = tmp_path / "root"
    ws_root.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(ws_root)], check=True)
    _git(ws_root, "config", "user.email", "prune@test.invalid")
    _git(ws_root, "config", "user.name", "prune test")
    (ws_root / "tracked.txt").write_text("initial\n")
    _git(ws_root, "add", "tracked.txt")
    _git(ws_root, "commit", "-q", "-m", "initial")

    _git(ws_root, "checkout", "-q", "-b", BRANCH)
    (ws_root / "feature.txt").write_text("feature\n")
    _git(ws_root, "add", "feature.txt")
    _git(ws_root, "commit", "-q", "-m", "feature")
    # prune_local_branch 的「无未推送提交」判据读的是 `--not --remotes`，
    # 所以登记一条远端跟踪引用（等价于已 push）。
    _git(ws_root, "update-ref", f"refs/remotes/origin/{BRANCH}", "HEAD")
    _git(ws_root, "checkout", "-q", "main")

    ws_parent = tmp_path / "worktrees"
    ws_parent.mkdir()
    _git(ws_root, "worktree", "add", "-q", str(ws_parent / WORKTREE), BRANCH)

    claims = ws_root / ".omo" / "_delivery" / "branch-claims"
    claims.mkdir(parents=True)
    (claims / f"{SESSION}.json").write_text(
        json.dumps({"branch": BRANCH, "session": SESSION}), encoding="utf-8"
    )
    # 真实的占用锁 CLI: branch-release 会删掉上面的 claim JSON —— 正是缺陷的成因。
    (ws_root / "bin" / "gac").mkdir(parents=True)
    os.symlink(SWARM_CLI, ws_root / "bin" / "gac" / "swarm-discipline-cli.py")
    return ws_root, ws_parent


def _run_release(ws_root: Path, ws_parent: Path, script: Path = SCRIPT) -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        "WS_ROOT": str(ws_root),
        "WS_PARENT": str(ws_parent),
        "WORKTREE_HYGIENE_AUDIT": str(HYGIENE_AUDIT),
    }
    return subprocess.run(
        ["bash", str(script), "release", SESSION],
        cwd=str(ws_root),
        env=env,
        capture_output=True,
        text=True,
    )


def _reverted_script(tmp_path: Path) -> Path:
    """把 release 臂改回缺陷版本（分支名在占用锁释放之后才解析）。"""
    src = SCRIPT.read_text(encoding="utf-8")
    start = src.index("\n  release)\n")
    end = src.index("\n  merge)\n", start)
    arm = src[start:end]

    early = '    branch="$(resolve_branch_for "$session")"'
    early_exit_prune = '      prune_local_branch "$branch" || true'
    late = '    prune_local_branch "$branch" || true'

    lines = arm.split("\n")
    assert lines.count(early) == 1, "早期解析点定位失败 —— 变异体失真"
    assert lines.count(early_exit_prune) == 1, "worktree 缺席分支的剪枝点定位失败"
    assert lines.count(late) == 1, "尾部剪枝点定位失败"

    reverted: list[str] = []
    for line in lines:
        if line in (early, early_exit_prune):
            continue
        if line == late:
            reverted.append(early)
        reverted.append(line)

    gac_dir = tmp_path / "mutant" / "bin" / "gac"
    gac_dir.mkdir(parents=True)
    script = gac_dir / "gac-worktree.sh"
    script.write_text(src[:start] + "\n".join(reverted) + src[end:], encoding="utf-8")
    os.symlink(RESOLVE_ROOT_REMOTE, gac_dir / "resolve-root-remote.sh")
    lib_dir = tmp_path / "mutant" / "lib"
    lib_dir.mkdir(parents=True)
    os.symlink(PASW_CORE, lib_dir / "pasw-core.sh")
    return script


def test_release_prunes_registered_branch(tmp_path: Path) -> None:
    ws_root, ws_parent = _build_repo(tmp_path)
    proc = _run_release(ws_root, ws_parent)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert not _branch_exists(ws_root), "release 留下了残枝 —— 分支剪枝空转"
    assert not (ws_parent / WORKTREE).exists(), "worktree 未释放"
    assert not (ws_root / ".omo" / "_delivery" / "branch-claims" / f"{SESSION}.json").exists()


def test_release_prunes_branch_when_worktree_already_gone(tmp_path: Path) -> None:
    ws_root, ws_parent = _build_repo(tmp_path)
    _git(ws_root, "worktree", "remove", "--force", str(ws_parent / WORKTREE))
    proc = _run_release(ws_root, ws_parent)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert not _branch_exists(ws_root), "worktree 已缺席时仍留下残枝"


def test_release_keeps_branch_with_unpushed_commits(tmp_path: Path) -> None:
    ws_root, ws_parent = _build_repo(tmp_path)
    _git(ws_parent / WORKTREE, "commit", "-q", "--allow-empty", "-m", "unpushed")
    proc = _run_release(ws_root, ws_parent)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _branch_exists(ws_root), "有未推送提交的分支被误删 —— 剪枝守卫失效"


def test_detector_catches_reverted_ordering(tmp_path: Path) -> None:
    """自证: 缺陷版本（占用锁先释放、分支名后解析）必须被本组用例判红。"""
    ws_root, ws_parent = _build_repo(tmp_path)
    proc = _run_release(ws_root, ws_parent, script=_reverted_script(tmp_path))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _branch_exists(ws_root), "变异体没有复现缺陷 —— 断言空转，测法无效"
