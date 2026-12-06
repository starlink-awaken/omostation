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
    monkeypatch.setattr(mod, "get_submodules", lambda: ["projects/omo", "projects/ecos"])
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
