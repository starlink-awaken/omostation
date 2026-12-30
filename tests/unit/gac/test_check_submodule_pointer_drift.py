"""Tests for check-submodule-pointer-drift.py (BET-Y1Q2-T1-05)."""

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "bin" / "gac" / "check-submodule-pointer-drift.py"

#: Every status ``check_drift`` can report. Kept in sync with the emitter by
#: ``test_declared_statuses_match_the_emitter``.
DRIFT_STATUSES = ("aligned", "behind", "ahead", "DIVERGED", "skip", "unverifiable")


def _load_module():
    spec = importlib.util.spec_from_file_location("check_submodule_pointer_drift", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run(*extra_args: str) -> subprocess.CompletedProcess:
    # --no-fetch: 本文件多条用例都会跑真实检测器, 而检测器默认对每个子模块
    # `git fetch`(15s 超时)。网络慢时整套用例被拖成「挂起」——测试不该依赖网络。
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--no-fetch", *extra_args],
        cwd=REPO_ROOT,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )


def test_annotations_are_deferred_for_python39_compatibility() -> None:
    """The pre-push hook uses Python 3.9, where ``Path | None`` evaluates eagerly."""
    source = SCRIPT.read_text(encoding="utf-8")
    assert "from __future__ import annotations" in source


def test_detect_runs_cleanly():
    result = _run()
    assert result.returncode in (0, 1)
    assert "子模块" in result.stdout or "aligned" in result.stdout


def test_json_output():
    result = _run("--json")
    assert result.returncode in (0, 1)
    data = json.loads(result.stdout)
    assert "results" in data
    assert "diverged" in data
    assert "behind" in data
    assert isinstance(data["results"], list)
    assert len(data["results"]) > 0
    assert data["coverage"]["declared_count"] == len(data["results"])
    assert data["coverage"]["gitlink_count"] + data["coverage"]["detached_declaration_count"] == len(data["results"])
    assert data["source_verification"] == "NOT_MEASURED"


def test_fix_dry_run():
    result = _run("--fix")
    assert result.returncode in (0, 1)
    has_diverged_result = any(line.lstrip().startswith("FAIL ") for line in result.stdout.splitlines())
    if has_diverged_result:
        assert "would fix" in result.stdout or "→" in result.stdout


def test_each_result_has_required_fields():
    result = _run("--json")
    data = json.loads(result.stdout)
    for r in data["results"]:
        assert "submodule" in r
        assert "status" in r
        assert r["status"] in DRIFT_STATUSES


def test_declared_statuses_match_the_emitter() -> None:
    """The contract list must cover every status the detector can produce.

    ``unverifiable`` was added for shallow clones without updating this file. No
    CI job runs it (``integration.yml`` names two other ``tests/unit/`` files), so
    the stale tuple only surfaced where a submodule genuinely is shallow — a PASW
    worktree, measured 2026-09-24: ``projects/cockpit-ui`` reports
    ``--is-shallow-repository=true`` and failed the sampled assertion.
    """
    source = SCRIPT.read_text(encoding="utf-8")
    emitted = set(re.findall(r'"status": "(\w+)"', source))

    assert emitted == set(DRIFT_STATUSES)


def test_detects_omo_divergence():
    """omo pointer was diverged (4acece91b on side branch) — verify detection."""
    result = _run("--json")
    data = json.loads(result.stdout)
    omo_results = [r for r in data["results"] if r["submodule"] == "projects/omo"]
    if omo_results:
        r = omo_results[0]
        assert r["status"] in DRIFT_STATUSES


def test_submodule_git_clears_superproject_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pre-push Git state must not force submodule commands into the root repo."""
    module = _load_module()
    monkeypatch.setenv("GIT_DIR", "/tmp/root.git")
    monkeypatch.setenv("GIT_WORK_TREE", "/tmp/root-worktree")

    completed = subprocess.CompletedProcess(
        args=["git", "rev-parse", "origin/main"],
        returncode=0,
        stdout="abc123\n",
        stderr="",
    )
    with (
        patch.object(
            module,
            "_git_local_env_vars",
            return_value=frozenset({"GIT_DIR", "GIT_WORK_TREE"}),
        ),
        patch.object(module.subprocess, "run", return_value=completed) as run,
    ):
        result = module._git(
            "rev-parse",
            "origin/main",
            cwd=REPO_ROOT / "projects" / "aetherforge",
        )

    assert result == "abc123"
    child_env = run.call_args.kwargs["env"]
    assert "GIT_DIR" not in child_env
    assert "GIT_WORK_TREE" not in child_env


def test_no_fetch_skips_the_network_probe(monkeypatch) -> None:
    """--no-fetch 必须真的不发起 git fetch（否则这条用例只是换个旗标继续等网络）。"""
    module = _load_module()
    calls: list[list[str]] = []
    real_run = subprocess.run

    def spy(args, **kwargs):
        calls.append(list(args))
        return real_run(args, **kwargs)

    monkeypatch.setattr(module.subprocess, "run", spy)
    module.get_submodule_origin_main("projects/omo", fetch=False)

    assert not any("fetch" in c for c in calls), calls


def test_diverged_result_carries_full_shas_and_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    """DIVERGED 必须可归因: 全 sha + hint (债 …VERDICT-FLIPS-ON-EXTERNAL-PUSH 选项 ①)。

    两向 `is_ancestor` 皆假、非浅克隆 ⇒ DIVERGED。此前读数只有 12 位短 sha、
    无采样时刻, 红的时候无法回答「是子仓动了还是我动了」。
    """
    mod = _load_module()
    monkeypatch.setattr(mod, "get_gitlink", lambda sub_path, from_head=False: "b" * 40)
    monkeypatch.setattr(mod, "get_submodule_origin_main", lambda sub_path, fetch=True: "c" * 40)
    monkeypatch.setattr(mod, "is_ancestor", lambda commit, ancestor, sub_path: False)
    monkeypatch.setattr(mod, "_is_shallow", lambda sub_path: False)

    r = mod.check_drift("projects/omo")

    assert r["status"] == "DIVERGED"
    assert r["gitlink_full"] == "b" * 40
    assert r["origin_main_full"] == "c" * 40
    assert r["gitlink"] == "b" * 12
    assert r["origin_main"] == "c" * 12
    assert "squash" in r["hint"]


def test_main_attaches_sampled_at_to_every_result(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """每条结果都带采样时刻 —— 判决依赖「查 origin/main 的那一刻它在哪」。"""
    mod = _load_module()
    monkeypatch.setattr(mod, "get_submodules", lambda from_head=False: ["projects/omo", "projects/ecos"])
    monkeypatch.setattr(mod, "get_gitlink_inventory", lambda from_head=False: {"projects/omo": "a" * 40, "projects/ecos": "a" * 40})
    monkeypatch.setattr(
        mod,
        "check_drift",
        lambda sub, from_head=False, fetch=True: {"submodule": sub, "status": "aligned", "gitlink": "a" * 12},
    )
    monkeypatch.setattr(sys, "argv", ["check-submodule-pointer-drift", "--no-fetch", "--json"])

    rc = mod.main()

    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert len(out["results"]) == 2
    assert all(r["sampled_at"] for r in out["results"])
    assert out["results"][0]["sampled_at"] == out["results"][1]["sampled_at"]


def _fixture_git(root, *args):
    run = subprocess.run(
        ["git", "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid", *args],
        cwd=root, capture_output=True, text=True, check=True,
    )
    return run.stdout.strip()


@pytest.fixture
def mixed_gitlink_layout(tmp_path):
    parent = tmp_path / "parent"
    parent.mkdir()
    _fixture_git(parent, "init", "-b", "main")
    real = parent / "projects" / "real"
    detached = parent / "projects" / "detached"
    for child in (real, detached):
        child.mkdir(parents=True)
        _fixture_git(child, "init", "-b", "main")
        (child / "README.md").write_text(child.name)
        _fixture_git(child, "add", "README.md")
        _fixture_git(child, "commit", "-m", "child")
        _fixture_git(child, "update-ref", "refs/remotes/origin/main", "HEAD")
    child_pin = _fixture_git(real, "rev-parse", "HEAD")
    (parent / ".gitmodules").write_text(
        '[submodule "real"]\n\tpath = projects/real\n\turl = https://github.com/starlink-awaken/real.git\n'
        '[submodule "detached"]\n\tpath = projects/detached\n\turl = https://github.com/starlink-awaken/detached.git\n'
    )
    (parent / ".gitignore").write_text("projects/detached/\n")
    _fixture_git(parent, "add", ".gitmodules", ".gitignore")
    _fixture_git(parent, "update-index", "--add", "--cacheinfo", f"160000,{child_pin},projects/real")
    _fixture_git(parent, "commit", "-m", "mixed selected layout")
    return parent, real, detached, child_pin


def _invoke_fixture(mod, monkeypatch, capsys, root, *args):
    monkeypatch.setattr(mod, "REPO_ROOT", root)
    monkeypatch.setattr(sys, "argv", ["drift", "--json", "--no-fetch", *args])
    rc = mod.main()
    return rc, json.loads(capsys.readouterr().out)


def test_mixed_layout_counts_real_pin_and_detached_without_probe(mixed_gitlink_layout, monkeypatch, capsys):
    parent, real, detached, pin = mixed_gitlink_layout
    mod = _load_module()
    actual = mod.get_submodule_origin_main
    calls = []

    def observe(path, *, fetch=True):
        calls.append((path, fetch))
        return actual(path, fetch=fetch)

    monkeypatch.setattr(mod, "get_submodule_origin_main", observe)
    rc, report = _invoke_fixture(mod, monkeypatch, capsys, parent)
    assert rc == 0 and report["scope_status"] == "MEASURED"
    assert report["coverage"] == {
        "root_surface": "INDEX", "declared_count": 2, "gitlink_count": 1,
        "detached_declaration_count": 1, "measured_gitlink_count": 1, "unmeasured_gitlink_count": 0,
    }
    by_path = {r["submodule"]: r for r in report["results"]}
    assert by_path["projects/real"]["status"] == "aligned"
    assert by_path["projects/real"]["gitlink"] == pin[:12]
    assert by_path["projects/real"]["layout"] == "GITLINK"
    assert by_path["projects/detached"]["layout"] == "DETACHED_DECLARATION"
    assert by_path["projects/detached"]["status"] == "skip"
    assert calls == [("projects/real", False)]
    assert report["source_verification"] == "NOT_MEASURED"


def test_selected_index_vs_head_and_no_apply_on_detached(mixed_gitlink_layout, monkeypatch, capsys):
    parent, real, detached, pin = mixed_gitlink_layout
    # The real child remains physically checked out after the index deletes its Gitlink.
    _fixture_git(parent, "update-index", "--force-remove", "projects/real")
    initial_tree = _fixture_git(parent, "write-tree")
    mod = _load_module()
    actual = mod.get_submodule_origin_main
    calls = []

    def observe(path, *, fetch=True):
        calls.append(path)
        return actual(path, fetch=fetch)

    monkeypatch.setattr(mod, "get_submodule_origin_main", observe)
    rc, report = _invoke_fixture(mod, monkeypatch, capsys, parent, "--strict", "--fix", "--apply")
    assert rc == 0 and report["scope_status"] == "NOT_APPLICABLE"
    assert report["coverage"]["gitlink_count"] == 0
    assert report["coverage"]["detached_declaration_count"] == 2
    assert all(r["status"] == "skip" and "fix" not in r for r in report["results"])
    assert calls == []
    assert _fixture_git(parent, "write-tree") == initial_tree
    assert _fixture_git(real, "rev-parse", "HEAD") == pin
    monkeypatch.setattr(sys, "argv", ["drift", "--no-fetch"])
    assert mod.main() == 0
    out = capsys.readouterr().out
    assert "NOT_APPLICABLE" in out and "ALL ALIGNED" not in out
    rc, head_report = _invoke_fixture(mod, monkeypatch, capsys, parent, "--from-head")
    assert rc == 0 and head_report["coverage"]["root_surface"] == "HEAD"
    assert head_report["coverage"]["gitlink_count"] == 1
    assert calls == ["projects/real"]
    # A behind real Gitlink in HEAD does not authorize recreating a removed
    # index Gitlink even when the legacy repair switch is used.
    (real / "README.md").write_text("new child")
    _fixture_git(real, "add", "README.md")
    _fixture_git(real, "commit", "-m", "new child")
    _fixture_git(real, "update-ref", "refs/remotes/origin/main", "HEAD")
    rc, refused = _invoke_fixture(mod, monkeypatch, capsys, parent, "--from-head", "--strict", "--apply")
    assert rc == 2 and refused["reason"] == "FIX_INDEX_GITLINK_MISMATCH"
    assert _fixture_git(parent, "write-tree") == initial_tree


def test_unmeasured_gitlink_not_all_aligned(mixed_gitlink_layout, monkeypatch, capsys):
    parent, real, _, _ = mixed_gitlink_layout
    _fixture_git(real, "update-ref", "-d", "refs/remotes/origin/main")
    mod = _load_module()
    rc, report = _invoke_fixture(mod, monkeypatch, capsys, parent)
    assert rc == 0 and report["scope_status"] == "PARTIAL"
    assert report["coverage"]["unmeasured_gitlink_count"] == 1
    assert report["coverage"]["measured_gitlink_count"] == 0
    monkeypatch.setattr(sys, "argv", ["drift", "--no-fetch"])
    assert mod.main() == 0
    out = capsys.readouterr().out
    assert "PARTIAL" in out and "ALL ALIGNED" not in out


def test_checked_root_git_error_is_incomplete_not_empty(tmp_path, monkeypatch, capsys):
    root = tmp_path / "not-a-repo"
    root.mkdir()
    mod = _load_module()
    rc, report = _invoke_fixture(mod, monkeypatch, capsys, root)
    assert rc == 2 and report["scope_status"] == "INCOMPLETE"
    assert report["coverage"] is None and report["source_verification"] == "NOT_MEASURED"


def test_unregistered_actual_gitlink_is_incomplete(mixed_gitlink_layout, monkeypatch, capsys):
    parent, _, _, pin = mixed_gitlink_layout
    _fixture_git(parent, "update-index", "--add", "--cacheinfo", f"160000,{pin},projects/undeclared")
    mod = _load_module()
    rc, report = _invoke_fixture(mod, monkeypatch, capsys, parent)
    assert rc == 2 and report["reason"] == "UNDECLARED_GITLINK" and report["coverage"] is None


def test_actual_unmerged_index_is_incomplete(mixed_gitlink_layout, monkeypatch, capsys):
    parent, _, _, pin = mixed_gitlink_layout
    _fixture_git(parent, "update-index", "--force-remove", "projects/real")
    subprocess.run(
        ["git", "update-index", "--index-info"],
        input=f"160000 {pin} 1\tprojects/real\n160000 {pin} 2\tprojects/real\n",
        text=True, cwd=parent, check=True, capture_output=True,
    )
    mod = _load_module()
    rc, report = _invoke_fixture(mod, monkeypatch, capsys, parent)
    assert rc == 2 and report["reason"] == "GIT_INDEX_UNMERGED" and report["coverage"] is None


def test_real_gitlink_strict_behind_policy_and_dry_run_preserved(mixed_gitlink_layout, monkeypatch, capsys):
    parent, real, _, pin = mixed_gitlink_layout
    (real / "README.md").write_text("advance")
    _fixture_git(real, "add", "README.md")
    _fixture_git(real, "commit", "-m", "advance")
    _fixture_git(real, "update-ref", "refs/remotes/origin/main", "HEAD")
    prior_tree = _fixture_git(parent, "write-tree")
    mod = _load_module()
    rc, report = _invoke_fixture(mod, monkeypatch, capsys, parent)
    assert rc == 0 and report["behind"] == 1
    assert report["coverage"]["measured_gitlink_count"] == 1
    rc, strict = _invoke_fixture(mod, monkeypatch, capsys, parent, "--strict", "--fix")
    assert rc == 1 and strict["behind"] == 1
    rows = {r["submodule"]: r for r in strict["results"]}
    assert rows["projects/real"]["status"] == "behind"
    assert rows["projects/real"]["gitlink"] == pin[:12]
    assert rows["projects/real"]["fix"].startswith("would fix ->")
    assert "fix" not in rows["projects/detached"]
    assert _fixture_git(parent, "write-tree") == prior_tree
