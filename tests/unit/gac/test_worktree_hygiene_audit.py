"""Unit tests for bin/gac/worktree-hygiene-audit.py."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

import pytest

_MODULE_PATH = Path(__file__).resolve().parents[3] / "bin" / "gac" / "worktree-hygiene-audit.py"
_spec = importlib.util.spec_from_file_location("worktree_hygiene_audit", _MODULE_PATH)
wha = importlib.util.module_from_spec(_spec)
sys.modules["worktree_hygiene_audit"] = wha
_spec.loader.exec_module(wha)  # type: ignore[union-attr]


def _completed(rc: int = 0, stdout: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=rc, stdout=stdout, stderr="")


class FakeGit:
    """Scripted stand-in for ``wha._run`` covering the git surface the audit uses.

    Records every ``(cmd, cwd)`` it is handed. Asserting on that record is the
    point of the repo-aware ancestry fix: the audit must ask each repo its own
    ancestry question, so *where* a command ran is part of the contract, not an
    implementation detail.

    ``cwd`` equal to ``wt_path`` is the superproject; anything below it is a
    submodule checkout (which, for a real worktree, has its own gitdir and its
    own remote-tracking refs).
    """

    def __init__(
        self,
        wt_path: Path | None = None,
        *,
        dirty: int = 0,
        upstream: str = "origin/feature",
        super_has_origin_main: bool = True,
        super_merged: bool = True,
        submodule_status: str = "",
        sub_has_origin_main: bool = True,
        sub_head_resolves: bool = True,
        sub_git_dir: Path | None = None,
        sub_merged: bool = True,
    ) -> None:
        self.wt_path = Path(wt_path) if wt_path is not None else None
        self.dirty = dirty
        self.upstream = upstream
        self.super_has_origin_main = super_has_origin_main
        self.super_merged = super_merged
        self.submodule_status = submodule_status
        self.sub_has_origin_main = sub_has_origin_main
        self.sub_head_resolves = sub_head_resolves
        self.sub_git_dir = sub_git_dir
        self.sub_merged = sub_merged
        self.calls: list[tuple[list[str], Path | None]] = []

    def __call__(
        self,
        cmd: list[str],
        cwd: Path | None = None,
        check: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        self.calls.append((list(cmd), cwd))
        in_submodule = cwd is not None and Path(cwd) != self.wt_path
        if cmd[:2] == ["git", "status"]:
            return _completed(0, "\n".join(" M file" for _ in range(self.dirty)))
        if cmd[:2] == ["git", "rev-parse"]:
            ref = cmd[-1]
            if ref == "HEAD@{upstream}":
                return _completed(0, self.upstream + "\n") if self.upstream else _completed(1)
            if ref == "HEAD" and cmd[-2] == "--git-path":
                # Only reached on the unresolvable-HEAD diagnosis path.
                return _completed(0, f"{self.sub_git_dir / 'HEAD'}\n") if self.sub_git_dir else _completed(128)
            if ref == "HEAD":
                return _completed(0, "a" * 40 + "\n") if self.sub_head_resolves else _completed(1)
        if cmd[:2] == ["git", "submodule"]:
            return _completed(0, self.submodule_status)
        if cmd[:2] == ["git", "merge-base"]:
            # Real exit codes: 0 ancestor, 1 not an ancestor, 128 a side unresolvable.
            if in_submodule:
                if not (self.sub_head_resolves and self.sub_has_origin_main):
                    return _completed(128)
                return _completed(0 if self.sub_merged else 1)
            if not self.super_has_origin_main:
                return _completed(128)
            return _completed(0 if self.super_merged else 1)
        raise AssertionError(f"unexpected git command: {cmd} (cwd={cwd})")

    def cwds_for(self, *prefix: str) -> list[Path | None]:
        return [cwd for cmd, cwd in self.calls if tuple(cmd[: len(prefix)]) == prefix]


@contextmanager
def _fake_worktree(fake: FakeGit, sub_checkout: bool = True):
    """Real temp tree so path-existence logic in the submodule probe is exercised.

    Also materialises the submodule's gitdir with a HEAD file, because the
    unresolvable-HEAD diagnosis reads that file directly (git itself refuses to
    resolve `refs/heads/.invalid` as a refname).
    """
    with tempfile.TemporaryDirectory(prefix="wt-hygiene-") as td:
        wt = Path(td)
        if sub_checkout:
            sub = wt / "projects" / "knowledge" / "kairon"
            sub.mkdir(parents=True)
            (sub / ".git").write_text("gitdir: ../../../../.git/modules/kairon\n")
            git_dir = wt / "fake-submodule-gitdir"
            git_dir.mkdir()
            (git_dir / "HEAD").write_text("ref: refs/heads/.invalid\n")
            fake.sub_git_dir = git_dir
        fake.wt_path = wt
        with mock.patch.object(wha, "_run", fake):
            yield wt


def _wt_entry(wt: Path) -> dict[str, str]:
    return {"path": str(wt), "branch": "work/feature", "head": "b" * 40}


_KAIRON_MERGED = " " + "c" * 40 + " projects/knowledge/kairon (remotes/origin/HEAD)"
_KAIRON_UNMERGED = "+" + "c" * 40 + " projects/knowledge/kairon (remotes/origin/main-13-gc0ffee)"
_KAIRON_UNINITIALIZED = "-" + "c" * 40 + " projects/knowledge/kairon"


def _categorize(fake: FakeGit, *, mtime_days: float = 0.1, sub_checkout: bool = True) -> wha.WorktreeInfo:
    with _fake_worktree(fake, sub_checkout=sub_checkout) as wt:
        with mock.patch.object(wha, "_mtime_days", return_value=mtime_days):
            return wha._categorize_worktree(_wt_entry(wt))


class TestCategorizeWorktree:
    def test_safe_to_remove_when_clean_and_merged(self):
        wt = {"path": "/tmp/ws-foo", "branch": "work/foo", "head": "abc123"}
        with mock.patch.object(wha, "_worktree_status", return_value=(0, "origin/work/foo")):
            with mock.patch.object(wha, "_is_merged_to_origin_main", return_value=True):
                with mock.patch.object(wha, "_mtime_days", return_value=0.5):
                    info = wha._categorize_worktree(wt)
        assert info.category == "safe_to_remove"
        assert info.dirty == 0
        assert info.merged_to_origin_main is True

    def test_stale_dirty_when_dirty_and_old(self):
        wt = {"path": "/tmp/ws-bar", "branch": "work/bar", "head": "def456"}
        with mock.patch.object(wha, "_worktree_status", return_value=(3, "none")):
            with mock.patch.object(wha, "_is_merged_to_origin_main", return_value=False):
                with mock.patch.object(wha, "_mtime_days", return_value=5.0):
                    info = wha._categorize_worktree(wt)
        assert info.category == "stale_dirty"
        assert info.dirty == 3

    def test_active_when_dirty_but_recent(self):
        wt = {"path": "/tmp/ws-baz", "branch": "work/baz", "head": "ghi789"}
        with mock.patch.object(wha, "_worktree_status", return_value=(1, "origin/work/baz")):
            with mock.patch.object(wha, "_is_merged_to_origin_main", return_value=False):
                with mock.patch.object(wha, "_mtime_days", return_value=0.1):
                    info = wha._categorize_worktree(wt)
        assert info.category == "active"


class TestUnregisteredDirInfo:
    def test_empty_abandoned(self):
        with tempfile.TemporaryDirectory(prefix="ws-empty-") as td:
            info = wha._unregistered_dir_info(Path(td))
        assert info.category == "empty_abandoned"
        assert info.file_count == 0

    def test_log_only_abandoned(self):
        with tempfile.TemporaryDirectory(prefix="ws-log-") as td:
            (Path(td) / "watch_stdout.log").write_text("log")
            (Path(td) / "watch_stderr.log").write_text("err")
            info = wha._unregistered_dir_info(Path(td))
        assert info.category == "log_only_abandoned"
        assert info.file_count == 2

    def test_needs_review_with_files(self):
        with tempfile.TemporaryDirectory(prefix="ws-files-") as td:
            (Path(td) / "foo.txt").write_text("data")
            info = wha._unregistered_dir_info(Path(td))
        assert info.category == "needs_review"
        assert info.file_count == 1


class TestIsRegistered:
    def test_resolves_paths(self):
        registered = {str(Path("/tmp/ws-foo").resolve())}
        assert wha._is_registered(Path("/tmp/ws-foo"), registered) is True
        assert wha._is_registered(Path("/tmp/ws-bar"), registered) is False


class TestSummaryCounts:
    def test_counts_group_by_category(self):
        wts = [
            wha.WorktreeInfo("/a", "work/a", "h1", 0, True, 0.0, "o/a", "safe_to_remove", ""),
            wha.WorktreeInfo("/b", "work/b", "h2", 0, False, 5.0, "o/b", "stale_clean", ""),
        ]
        dirs = [
            wha.UnregisteredDirInfo("/c", 0, False, "", 0, "empty_abandoned", ""),
            wha.UnregisteredDirInfo("/d", 2, False, "", 0, "needs_review", ""),
        ]
        counts = wha._summary_counts(wts, dirs)
        assert counts["total_worktrees"] == 2
        assert counts["worktrees"]["safe_to_remove"] == 1
        assert counts["worktrees"]["stale_clean"] == 1
        assert counts["total_unregistered_dirs"] == 2
        assert counts["unregistered_dirs"]["empty_abandoned"] == 1
        assert counts["unregistered_dirs"]["needs_review"] == 1


class TestCronParity:
    """A4 registry pattern 静态 parity：registry ↔ Makefile ↔ script 不可漂移。

    不碰 live crontab（CI runner 上 crontab 为空），只校验声明面一致性：
    退役链路必须 dry-run-first（无 --execute），N=14 天阈值必须显式声明，
    registry 新增条目在安装前必须保持 proposed/declared_only（否则
    scheduler-compile --check 会报 drift）。
    """

    REPO_ROOT = Path(__file__).resolve().parents[3]

    def _recipe_lines(self, target: str) -> list[str]:
        lines = (self.REPO_ROOT / "Makefile").read_text(encoding="utf-8").splitlines()
        recipe: list[str] = []
        in_target = False
        for ln in lines:
            if in_target:
                if ln.startswith("\t"):
                    recipe.append(ln)
                else:
                    break
            elif ln.startswith(target + ":"):
                in_target = True
        return recipe

    def _registry_block(self, job_name: str) -> str:
        text = (self.REPO_ROOT / ".omo" / "cron" / "registry.yaml").read_text(encoding="utf-8")
        start = text.find(f"- name: {job_name}")
        assert start != -1, f"registry 缺少条目 {job_name}"
        nxt = text.find("\n  - name: ", start)
        return text[start : nxt if nxt != -1 else len(text)]

    def test_retire_target_is_dry_run_first(self):
        recipe = self._recipe_lines("worktree-hygiene-retire")
        assert recipe, "Makefile 缺少 worktree-hygiene-retire 目标"
        body = "\n".join(recipe)
        assert "worktree-hygiene-audit.py" in body
        assert "--stale-days 14" in body, "退役阈值必须显式声明 N=14"
        assert "--execute" not in body, "退役步骤必须 dry-run-first，禁止 --execute"

    def test_daily_target_is_dry_run_first(self):
        recipe = self._recipe_lines("worktree-hygiene")
        assert recipe, "Makefile 缺少 worktree-hygiene 目标"
        body = "\n".join(recipe)
        assert "worktree-hygiene-audit.py" in body
        assert "--execute" not in body, "日检必须 dry-run-first，禁止 --execute"

    def test_registry_retire_entry_is_enabled_and_dry_run(self):
        """启用后的状态 + 启用后仍不许变成真删。

        2026-12-05 由 ``test_registry_retire_entry_is_proposed`` 改写: #5799 已启用
        本条 (判据是 Makefile 目标不带 ``--execute``, 只报告不删除)。原用例把
        「尚未启用」这个**当时状态**钉死成契约, 启用后即失效 —— 这里改为钉
        「已启用 + 落点仍是 dry-run」, 后者才是本条真正的安全边界。
        """
        block = self._registry_block("worktree-retire-14d-weekly")
        assert "make worktree-hygiene-retire" in block
        # 2026-12-06 调度面分层复活: 独立 crontab 行退役 (retired+declared_only),
        # 活动由 cron-weekly 批承载。安全边界断言不变: 登记命令与批承载语义
        # 均不得引入真删开关。
        assert "status: retired" in block
        assert "cron-weekly" in block, "条目须注明批承载归宿"
        command = next(ln for ln in block.splitlines() if ln.strip().startswith("command:"))
        assert "--execute" not in command, "登记命令不得引入真删开关"

    def test_registry_daily_entry_links_makefile_target(self):
        block = self._registry_block("worktree-hygiene-daily")
        assert "make worktree-hygiene" in block
        assert self._recipe_lines("worktree-hygiene"), "registry 引用的 make 目标不存在"

    def test_script_default_threshold_untouched(self):
        assert wha.STALE_DAYS == 2, "脚本默认阈值被改动会静默改变日检行为，须显式评审"


class TestRepoAwareAncestry:
    """Ancestry must be decided by the repo that owns the worktree, not WORKSPACE."""

    def test_ancestry_command_runs_in_the_worktree_not_the_superproject(self):
        wt = Path("/tmp/ws-ancestry-probe")
        assert wt != wha.WORKSPACE, "fixture must not be the superproject"
        fake = FakeGit(wt, super_merged=True)
        with mock.patch.object(wha, "_run", fake):
            assert wha._is_merged_to_origin_main("b" * 40, wt) is True
        cwds = fake.cwds_for("git", "merge-base")
        assert cwds, "no merge-base invocation was recorded"
        assert all(cwd == wt for cwd in cwds), f"ancestry evaluated outside the worktree: {cwds}"

    def test_unmerged_head_reports_false(self):
        wt = Path("/tmp/ws-ancestry-unmerged")
        fake = FakeGit(wt, super_merged=False)
        with mock.patch.object(wha, "_run", fake):
            assert wha._is_merged_to_origin_main("b" * 40, wt) is False

    def test_missing_origin_main_is_not_merged(self):
        """Unknown must never read as merged: merge-base exits 128 without origin/main."""
        wt = Path("/tmp/ws-ancestry-no-ref")
        fake = FakeGit(wt, super_has_origin_main=False, super_merged=True)
        with mock.patch.object(wha, "_run", fake):
            assert wha._is_merged_to_origin_main("b" * 40, wt) is False

    def test_empty_head_is_not_merged_and_runs_nothing(self):
        fake = FakeGit(Path("/tmp/ws-ancestry-empty"))
        with mock.patch.object(wha, "_run", fake):
            assert wha._is_merged_to_origin_main("", Path("/tmp/ws-ancestry-empty")) is False
        assert fake.calls == []


class TestSubmoduleGate:
    """Regression lock for the incident: unpushed submodule commits read as merged.

    A worktree whose superproject HEAD really is merged, and whose tree is
    otherwise clean, still holds real work if a submodule checkout sits on
    commits that were never pushed. That must not be `safe_to_remove`.
    """

    def test_unmerged_submodule_is_unsafe_even_when_superproject_merged_and_clean(self):
        info = _categorize(FakeGit(dirty=0, super_merged=True, submodule_status=_KAIRON_UNMERGED, sub_merged=False))
        assert info.merged_to_origin_main is True
        assert info.dirty == 0
        assert info.category == "unmerged_submodule"
        assert "unmerged_submodule" in wha.UNSAFE_WORKTREE_CATEGORIES
        assert "kairon" in info.reason
        assert "not in its origin/main" in info.reason

    def test_submodule_without_origin_main_ref_is_unsafe(self):
        info = _categorize(FakeGit(submodule_status=_KAIRON_MERGED, sub_has_origin_main=False))
        assert info.category == "unmerged_submodule"
        assert "origin/main" in info.reason

    def test_unresolved_submodule_head_is_unsafe_and_shows_head_file(self):
        """Half-initialized clones report a *matching* status flag; only HEAD tells the truth."""
        info = _categorize(FakeGit(submodule_status=_KAIRON_MERGED, sub_head_resolves=False))
        assert info.category == "unmerged_submodule"
        assert "unresolvable HEAD" in info.reason
        assert "refs/heads/.invalid" in info.reason

    def test_dirty_worktree_with_unpushed_submodule_is_not_blamed_on_uncommitted_changes(self):
        """The gitlink dirtiness is a symptom; unpushed history is the finding."""
        info = _categorize(FakeGit(dirty=1, super_merged=True, submodule_status=_KAIRON_UNMERGED, sub_merged=False))
        assert info.category == "unmerged_submodule"
        assert "uncommitted changes" not in info.reason

    def test_uninitialized_submodule_is_skipped_and_tree_stays_safe(self):
        """`-` prefix means no local commits to lose — must not crash, must not block."""
        fake = FakeGit(submodule_status=_KAIRON_UNINITIALIZED)
        info = _categorize(fake, sub_checkout=False)
        assert info.category == "safe_to_remove"
        assert not any(cwd != fake.wt_path for cwd in fake.cwds_for("git", "merge-base"))

    def test_merged_submodule_leaves_worktree_safe(self):
        info = _categorize(FakeGit(submodule_status=_KAIRON_MERGED, sub_merged=True))
        assert info.category == "safe_to_remove"

    def test_submodule_probe_reads_this_worktree_only(self):
        fake = FakeGit(submodule_status=_KAIRON_MERGED, sub_merged=True)
        _categorize(fake)
        wt = fake.wt_path
        assert fake.cwds_for("git", "submodule") == [wt]
        assert set(fake.cwds_for("git", "merge-base")) == {wt, wt / "projects" / "knowledge" / "kairon"}

    def test_merged_submodule_costs_one_subprocess(self):
        """Happy path: a single merge-base per submodule, diagnosis only on a gap."""
        fake = FakeGit(submodule_status=_KAIRON_MERGED, sub_merged=True)
        _categorize(fake)
        sub = fake.wt_path / "projects" / "knowledge" / "kairon"
        assert [cmd for cmd, cwd in fake.calls if cwd == sub] == [
            ["git", "merge-base", "--is-ancestor", "HEAD", "origin/main"]
        ]

    def test_unmerged_superproject_skips_the_submodule_probe(self):
        """The probe can only change a merged verdict, so it must not run otherwise."""
        fake = FakeGit(super_merged=False, submodule_status=_KAIRON_UNMERGED, sub_merged=False)
        info = _categorize(fake, mtime_days=5.0)
        assert info.category == "stale_clean"
        assert fake.cwds_for("git", "submodule") == []


class TestSafeToRemoveConjunction:
    """safe_to_remove == clean AND superproject merged AND no unmerged submodule."""

    def test_safe_to_remove_requires_clean_and_merged(self):
        assert _categorize(FakeGit(dirty=0, super_merged=True)).category == "safe_to_remove"

    def test_not_safe_when_superproject_unmerged(self):
        info = _categorize(FakeGit(dirty=0, super_merged=False))
        assert info.category == "active"
        assert info.category not in wha.UNSAFE_WORKTREE_CATEGORIES

    def test_not_safe_when_dirty(self):
        info = _categorize(FakeGit(dirty=2, super_merged=True))
        assert info.category == "merged_with_dirty"
        assert info.category in wha.UNSAFE_WORKTREE_CATEGORIES

    def test_unsafe_categories_cannot_be_auto_cleaned(self):
        assert "unmerged_submodule" in wha.UNSAFE_WORKTREE_CATEGORIES
        assert "safe_to_remove" not in wha.UNSAFE_WORKTREE_CATEGORIES
        assert wha.UNSAFE_WORKTREE_CATEGORIES.isdisjoint(wha.AUTO_DIR_CATEGORIES)
        assert wha.UNSAFE_WORKTREE_CATEGORIES.isdisjoint(wha.UNSAFE_DIR_CATEGORIES)


class TestPreExistingCategoryMeanings:
    """The submodule gate must not silently re-label the existing categories."""

    @pytest.mark.parametrize(
        ("dirty", "super_merged", "submodule_status", "sub_merged", "mtime_days", "expected"),
        [
            pytest.param(3, True, _KAIRON_MERGED, True, 0.1, "merged_with_dirty", id="merged_with_dirty"),
            pytest.param(0, False, "", True, 5.0, "stale_clean", id="stale_clean"),
            pytest.param(3, False, "", True, 5.0, "stale_dirty", id="stale_dirty"),
            pytest.param(1, False, "", True, 0.1, "active", id="active"),
            # A stale worktree with unpushed submodules stays `stale_*` (already unsafe):
            # the new category only speaks for superproject-merged worktrees.
            pytest.param(0, False, _KAIRON_UNMERGED, False, 5.0, "stale_clean", id="no_hijack_of_stale"),
        ],
    )
    def test_category_unchanged(self, dirty, super_merged, submodule_status, sub_merged, mtime_days, expected):
        fake = FakeGit(dirty=dirty, super_merged=super_merged, submodule_status=submodule_status, sub_merged=sub_merged)
        info = _categorize(fake, mtime_days=mtime_days)
        assert info.category == expected
        assert info.dirty == dirty


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "protocol.file.allow=always", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def superproject_with_submodule(tmp_path):
    """Real repos: a superproject whose submodule has its own bare remote.

    Returns (super_dir, sub_dir). The submodule HEAD starts out pushed.
    """
    env_id = ["-c", "user.name=t", "-c", "user.email=t@t"]
    sub_remote = tmp_path / "sub.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(sub_remote))
    seed = tmp_path / "seed"
    _git(tmp_path, "clone", "-q", str(sub_remote), str(seed))
    (seed / "f").write_text("1")
    _git(seed, "add", "f")
    _git(seed, *env_id, "commit", "-q", "-m", "seed")
    _git(seed, "push", "-q", "origin", "HEAD:main")
    sup = tmp_path / "super"
    _git(tmp_path, "init", "-q", "-b", "main", str(sup))
    _git(sup, "submodule", "add", "-q", str(sub_remote), "kairon")
    _git(sup, *env_id, "commit", "-q", "-m", "add submodule")
    return sup, sup / "kairon"


def _commit(repo: Path, msg: str) -> None:
    (repo / "f").write_text(msg)
    _git(repo, "add", "f")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", msg)


def _run_gate(path: Path) -> subprocess.CompletedProcess[str]:
    script = Path(__file__).resolve().parents[3] / "bin" / "gac" / "worktree-hygiene-audit.py"
    return subprocess.run(
        [sys.executable, str(script), "--check-submodules", str(path)], capture_output=True, text=True
    )


class TestSubmodulePushGate:
    """Deletion gate (TASK-263EF9EC): removal must not destroy commits that exist only in this clone."""

    def test_pushed_submodule_lets_removal_through(self, superproject_with_submodule):
        sup, _ = superproject_with_submodule
        result = _run_gate(sup)
        assert result.returncode == 0, result.stdout + result.stderr
        assert result.stdout == ""

    def test_unpushed_submodule_commit_blocks_removal(self, superproject_with_submodule):
        sup, sub = superproject_with_submodule
        _commit(sub, "local only")
        result = _run_gate(sup)
        assert result.returncode == 1
        assert "kairon" in result.stdout
        assert "not on any remote branch" in result.stdout

    def test_pushing_to_any_branch_clears_the_gate(self, superproject_with_submodule):
        """Pushed but unmerged is safe to delete — the cross-repo PR flow depends on it."""
        sup, sub = superproject_with_submodule
        _commit(sub, "feature work")
        _git(sub, "push", "-q", "origin", "HEAD:refs/heads/feature")
        result = _run_gate(sup)
        assert result.returncode == 0, result.stdout
        assert wha._unmerged_submodules(sup), "audit's stricter merged rule must still flag it"

    def test_missing_path_has_nothing_to_lose(self, tmp_path):
        assert _run_gate(tmp_path / "gone").returncode == 0


class TestSquashMergeAwareness:
    """TASK-152D15B1 / BET-Y2Q4-T10-251: squash 落地的分支不再是 origin/main
    祖先, 祖先判定失败后必须由 tree 等价 / PR MERGED 兜底; 判不清一律 False."""

    def test_real_squash_merge_reads_merged(self, tmp_path):
        """端到端: 真 git 仓, feature 经 squash 合并到 main 后 origin/main 指向
        squash commit —— (a) tree 等价必须命中 (祖先判定此时必败)."""
        repo = tmp_path / "r"
        repo.mkdir()
        _git(repo, "init", "-q", "-b", "main")
        _git(repo, "config", "user.email", "t@t")
        _git(repo, "config", "user.name", "t")
        _commit(repo, "base")
        _git(repo, "checkout", "-q", "-b", "feature")
        _commit(repo, "f1")
        _commit(repo, "f2")  # 多 commit squash: patch-id 单提交比对必败, 累积 diff 必须成立
        _git(repo, "checkout", "-q", "main")
        _git(repo, "merge", "--squash", "feature")
        _git(repo, "commit", "-q", "-m", "squashed feature")
        _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        head = _git(repo, "rev-parse", "feature")
        assert wha._is_merged_to_origin_main(head, repo) is True

    def test_real_main_moved_on_breaks_equivalence(self, tmp_path):
        """squash 后 main 又改了分支触碰的文件 → diff 不等价 → 必须判 unmerged."""
        repo = tmp_path / "r"
        repo.mkdir()
        _git(repo, "init", "-q", "-b", "main")
        _git(repo, "config", "user.email", "t@t")
        _git(repo, "config", "user.name", "t")
        _commit(repo, "base")
        _git(repo, "checkout", "-q", "-b", "feature")
        _commit(repo, "f1")
        _git(repo, "checkout", "-q", "main")
        _git(repo, "merge", "--squash", "feature")
        _git(repo, "commit", "-q", "-m", "squashed feature")
        # main 上追加一笔, 触碰 feature 改过的文件 (打破累积 diff 等价)
        touched = _git(repo, "diff", "--name-only", "feature~1", "feature")
        assert touched, "fixture 前置: feature 必须有变更"
        (repo / touched.splitlines()[0]).write_text("changed later\n", encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "later edit")
        _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        head = _git(repo, "rev-parse", "feature")
        assert wha._is_merged_to_origin_main(head, repo) is False

    def test_pr_merged_and_no_extra_commits_reads_merged(self, tmp_path):
        """(b) 兜底: tree 不等价但 gh 报 PR MERGED 且本地无超出 PR head 的提交."""
        wt = tmp_path
        pr_head = "c" * 40
        fake = FakeGit(wt, super_merged=False)

        def gh_and_revlist(cmd, cwd=None, check=False):
            fake.calls.append((list(cmd), cwd))
            if cmd[:2] == ["git", "merge-base"] and "--is-ancestor" not in cmd:
                return _completed(0, "a" * 40 + "\n")  # merge-base 可解析
            if cmd[:3] == ["git", "diff", "--name-only"]:
                return _completed(0, "src/a.py\n")
            if cmd[:2] == ["git", "diff"]:
                ours = cmd[3] == "b" * 40
                return _completed(0, "--- f\n+++ f\n@@\n-different\n+%s\n" % ("x" if ours else "y"))
            if cmd[:2] == ["git", "rev-parse"] and cmd[-1] == "HEAD":
                return _completed(0, "work/pr-branch\n")
            if cmd[0] == "gh":
                return _completed(0, '{"state": "MERGED", "headRefOid": "%s"}' % pr_head)
            if cmd[:2] == ["git", "rev-list"]:
                return _completed(0, "0\n")  # 无超出 PR head 的提交
            return fake(cmd, cwd, check)

        with mock.patch.object(wha, "_run", gh_and_revlist):
            assert wha._is_merged_to_origin_main("b" * 40, wt) is True

    def test_pr_merged_but_extra_local_commits_stay_unmerged(self, tmp_path):
        """本地超出 PR head (squash 后又加活) → (b) 拒绝, fail-safe."""
        wt = tmp_path
        fake = FakeGit(wt, super_merged=False)

        def runner(cmd, cwd=None, check=False):
            fake.calls.append((list(cmd), cwd))
            if cmd[:2] == ["git", "merge-base"] and "--is-ancestor" not in cmd:
                return _completed(0, "a" * 40 + "\n")
            if cmd[:3] == ["git", "diff", "--name-only"]:
                return _completed(0, "src/a.py\n")
            if cmd[:2] == ["git", "diff"]:
                return _completed(1)  # (a) 探测失败
            if cmd[:2] == ["git", "rev-parse"] and cmd[-1] == "HEAD":
                return _completed(0, "work/pr-branch\n")
            if cmd[0] == "gh":
                return _completed(0, '{"state": "MERGED", "headRefOid": "%s"}' % ("c" * 40))
            if cmd[:2] == ["git", "rev-list"]:
                return _completed(0, "2\n")  # 两笔超出
            return fake(cmd, cwd, check)

        with mock.patch.object(wha, "_run", runner):
            assert wha._is_merged_to_origin_main("b" * 40, wt) is False

    def test_gh_unavailable_fails_safe(self, tmp_path):
        """gh 不存在/未认证 → (b) 静默 False, 不抛错不放宽."""
        wt = tmp_path
        fake = FakeGit(wt, super_merged=False)

        def runner(cmd, cwd=None, check=False):
            fake.calls.append((list(cmd), cwd))
            if cmd[:2] == ["git", "merge-base"] and "--is-ancestor" not in cmd:
                return _completed(0, "a" * 40 + "\n")
            if cmd[:3] == ["git", "diff", "--name-only"]:
                return _completed(0, "src/a.py\n")
            if cmd[:2] == ["git", "diff"]:
                return _completed(1)  # (a) 失败
            if cmd[:2] == ["git", "rev-parse"] and cmd[-1] == "HEAD":
                return _completed(0, "work/pr-branch\n")
            if cmd[0] == "gh":
                return _completed(1, "")  # gh 未认证
            return fake(cmd, cwd, check)

        with mock.patch.object(wha, "_run", runner):
            assert wha._is_merged_to_origin_main("b" * 40, wt) is False

    def test_detached_head_never_asks_gh(self, tmp_path):
        """DETACHED 分支没法查 PR → 不调 gh, 直接 False."""
        wt = tmp_path
        fake = FakeGit(wt, super_merged=False)

        def runner(cmd, cwd=None, check=False):
            fake.calls.append((list(cmd), cwd))
            if cmd[:2] == ["git", "merge-base"] and "--is-ancestor" in cmd:
                return _completed(1)  # 祖先判定必败 (squash 场景)
            if cmd[:2] == ["git", "merge-base"]:
                return _completed(0, "a" * 40 + "\n")
            if cmd[:3] == ["git", "diff", "--name-only"]:
                return _completed(0, "src/a.py\n")
            if cmd[:2] == ["git", "diff"]:
                return _completed(1)
            if cmd[:2] == ["git", "rev-parse"] and cmd[-1] == "HEAD":
                return _completed(0, "DETACHED\n")
            raise AssertionError(f"gh must not be consulted for DETACHED: {cmd}")

        with mock.patch.object(wha, "_run", runner):
            assert wha._is_merged_to_origin_main("b" * 40, wt) is False


class TestPrimaryWorktreeExclusion:
    """主检出 (superproject 本体) 不是可清理的 worktree。

    AGENTS.md 明确主工作区是**共享只读**的; 把它报成 `merged_with_dirty`
    会让 `make worktree-hygiene` 在共享主工作区**必然失败** —— 那是误报。
    """

    def test_primary_is_first_entry_of_porcelain_list(self):
        out = (
            "worktree /srv/repo\nHEAD abc\nbranch refs/heads/main\n\n"
            "worktree /srv/repo-ws\nHEAD def\nbranch refs/heads/work/x\n"
        )
        with mock.patch.object(wha, "_run", return_value=_completed(0, out)):
            assert wha._primary_worktree_path() == Path("/srv/repo").resolve()

    def test_primary_none_when_list_empty(self):
        with mock.patch.object(wha, "_run", return_value=_completed(0, "")):
            assert wha._primary_worktree_path() is None
