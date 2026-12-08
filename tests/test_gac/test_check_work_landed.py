"""Tests for the G1.1 work-landed gate."""

from __future__ import annotations

import importlib.util
import sys
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

_SCRIPT_PATH = Path(__file__).resolve().parents[2] / "bin" / "gac" / "check-work-landed.py"
_MODULE_NAME = "bin.check_work_landed"
_SPEC = importlib.util.spec_from_file_location(_MODULE_NAME, _SCRIPT_PATH)
_module = importlib.util.module_from_spec(_SPEC)
sys.modules[_MODULE_NAME] = _module
_SPEC.loader.exec_module(_module)

PR_RE = _module.PR_RE
SHA_RE = _module.SHA_RE
_parse_ts = _module._parse_ts
_extract_landing_refs = _module._extract_landing_refs
main = _module.main


def _patch_subprocess_run(monkeypatch, fake_run) -> None:
    real_subprocess = _module.subprocess
    monkeypatch.setattr(
        _module,
        "subprocess",
        SimpleNamespace(
            run=fake_run,
            CompletedProcess=real_subprocess.CompletedProcess,
            TimeoutExpired=real_subprocess.TimeoutExpired,
        ),
    )


# ── regex extraction ────────────────────────────────────────


def test_pr_regex_extracts_mentioned_pr_numbers():
    assert PR_RE.findall("see PR #521 and PR#522") == ["521", "522"]
    assert PR_RE.findall("issue#12 not a PR") == ["12"]  # #\d+ matches any
    assert PR_RE.findall("no refs here") == []


def test_sha_regex_extracts_hex_only():
    assert SHA_RE.findall("merged c79ef06cc") == ["c79ef06cc"]
    assert SHA_RE.findall("0123456789abcdef0123") == ["0123456789abcdef0123"]


# ── run yaml parsing ────────────────────────────────────────


def test_extract_landing_refs_finds_pr_and_sha():
    run = {
        "evidence": ["kairon cleanup landed (PR #521 merged c79ef06cc)"],
        "objective": "ship kairon pointer bump",
    }
    refs = _extract_landing_refs(run)
    assert "pr:521" in refs
    assert "sha:c79ef06cc" in refs



def test_extract_landing_refs_finds_github_pr_url(monkeypatch):
    monkeypatch.setattr(_module, "_origin_repo_slug", lambda: "starlink-awaken/omostation", raising=False)
    refs = _extract_landing_refs(
        {"evidence": ["https://github.com/starlink-awaken/omostation/pull/5553"]}
    )
    assert refs == {"pr:5553"}


def test_extract_landing_refs_preserves_sha_tokens_inside_url_text(monkeypatch):
    monkeypatch.setattr(_module, "_origin_repo_slug", lambda: "deadbeefcafe/repo", raising=False)
    refs = _extract_landing_refs(
        {"evidence": ["https://github.com/deadbeefcafe/repo/pull/5553"]}
    )
    assert refs == {"pr:5553", "sha:deadbeefcafe"}


def test_github_repo_slug_normalizes_common_remote_forms():
    assert _module._github_repo_slug("https://github.com/Starlink-Awaken/omostation.git/") == (
        "starlink-awaken/omostation"
    )
    assert _module._github_repo_slug("http://github.com/Starlink-Awaken/omostation") == (
        "starlink-awaken/omostation"
    )
    assert _module._github_repo_slug("ssh://git@github.com/Starlink-Awaken/omostation.git") == (
        "starlink-awaken/omostation"
    )
    assert _module._github_repo_slug("git@github.com:Starlink-Awaken/omostation.git") == (
        "starlink-awaken/omostation"
    )
    assert _module._github_repo_slug("https://gitlab.com/Starlink-Awaken/omostation.git") is None


def test_origin_repo_slug_reads_configured_git_remote(tmp_path, monkeypatch):
    git_global_config = tmp_path / ".gitconfig"
    git_global_config.write_text("", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(git_global_config))
    git_dir = tmp_path / ".git"
    (git_dir / "objects" / "info").mkdir(parents=True)
    (git_dir / "refs" / "heads").mkdir(parents=True)
    (git_dir / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (git_dir / "config").write_text(
        '[core]\n\trepositoryformatversion = 0\n\tbare = false\n'
        '[remote "origin"]\n\turl = git@github.com:Starlink-Awaken/omostation.git\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(_module, "WORKSPACE", tmp_path)
    _module._origin_repo_slug.cache_clear()
    try:
        assert _module._origin_repo_slug() == "starlink-awaken/omostation"
    finally:
        _module._origin_repo_slug.cache_clear()


def test_extract_landing_refs_fails_closed_without_origin(tmp_path, monkeypatch):
    monkeypatch.setattr(_module, "WORKSPACE", tmp_path)
    _module._origin_repo_slug.cache_clear()
    try:
        refs = _extract_landing_refs(
            {"evidence": ["https://github.com/starlink-awaken/omostation/pull/5553"]}
        )
        origin = _module._origin_repo_slug()
    finally:
        _module._origin_repo_slug.cache_clear()
    assert origin is None
    assert refs == set()



def test_extract_landing_refs_ignores_sibling_repo_pr_url(monkeypatch):
    monkeypatch.setattr(_module, "_origin_repo_slug", lambda: "starlink-awaken/omostation", raising=False)
    refs = _extract_landing_refs(
        {"evidence": ["https://github.com/starlink-awaken/omostation-omlxc/pull/56"]}
    )
    assert refs == set()


def test_extract_landing_refs_handles_empty_run():
    assert _extract_landing_refs({}) == set()
    assert _extract_landing_refs({"evidence": ["text only, no refs"]}) == set()


# ── timestamp parsing ──────────────────────────────────────


def test_parse_ts_handles_z_suffix():
    ts = _parse_ts("2026-07-28T07:19:47Z")
    assert ts is not None
    assert ts.tzinfo is not None


def test_parse_ts_returns_none_for_garbage():
    assert _parse_ts("") is None
    assert _parse_ts("not a date") is None


# ── main end-to-end with fixture ────────────────────────────


def _timestamp_days_ago(days: int) -> str:
    return (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _make_run_yaml(run_id: str, status: str, age_days: int, evidence: list[str]) -> dict:
    ts = _timestamp_days_ago(age_days)
    return {
        "run_id": run_id,
        "workflow_id": "project-code-change",
        "status": status,
        "agent_profile": "governance-agent",
        "objective": "fixture",
        "evidence": evidence,
        "created_at": ts,
        "updated_at": ts,
    }


def test_main_blocks_aged_run_without_landing_ref(tmp_path: Path, monkeypatch, capsys):
    # Land-lost run: closed 30 days ago, no PR ref. Must BLOCK.
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    ts = _timestamp_days_ago(30)
    (runs_dir / "lost.yaml").write_text(
        "run_id: 20260101T000000Z-project-code-change-stale\n"
        "workflow_id: project-code-change\n"
        "status: ok\n"
        "agent_profile: governance-agent\n"
        "objective: stranded run, no PR ref\n"
        "evidence:\n"
        "- stranded work, no landing yet\n"
        f"created_at: '{ts}'\n"
        f"updated_at: '{ts}'\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(_module, "RUNS_DIR", runs_dir)
    rc = main(["--unconditional", "--window-days", "90"])
    captured = capsys.readouterr()
    assert rc == 1, captured.out
    assert "FAIL" in captured.out
    assert "blocking" in captured.out
    assert "20260101T000000Z-project-code-change-stale" in captured.out


def test_main_passes_for_run_with_landed_pr(tmp_path: Path, monkeypatch, capsys):
    # Inject landing results so this main-flow test needs no fetched origin/main.
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    ts = _timestamp_days_ago(30)
    (runs_dir / "fresh.yaml").write_text(
        "run_id: 20260727T100000Z-project-code-change-fresh\n"
        "workflow_id: project-code-change\n"
        "status: ok\n"
        "agent_profile: governance-agent\n"
        "objective: 'shipped via PR #556'\n"
        "evidence:\n"
        "- 'merged in PR #556'\n"
        f"created_at: '{ts}'\n"
        f"updated_at: '{ts}'\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(_module, "RUNS_DIR", runs_dir)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setattr(_module, "WORKSPACE", workspace)
    landed_calls = []

    def mark_landed(refs):
        landed_calls.append(set(refs))
        return {ref: True for ref in refs}

    monkeypatch.setattr(_module, "_load_baseline", lambda: set())
    monkeypatch.setattr(_module, "_refs_landed", mark_landed)
    rc = main(["--unconditional", "--window-days", "90"])
    captured = capsys.readouterr()
    assert rc == 0, captured.out
    assert "PASS" in captured.out
    assert landed_calls == [{"pr:556"}]


def test_main_passes_for_run_with_landed_pr_url(tmp_path: Path, monkeypatch, capsys):
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    ts = _timestamp_days_ago(30)
    (runs_dir / "url.yaml").write_text(
        "run_id: 20260727T100000Z-project-code-change-url\n"
        "workflow_id: project-code-change\n"
        "status: ok\n"
        "agent_profile: governance-agent\n"
        "objective: shipped\n"
        "evidence:\n"
        "- merged via https://github.com/starlink-awaken/omostation/pull/5553\n"
        f"created_at: '{ts}'\n"
        f"updated_at: '{ts}'\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(_module, "RUNS_DIR", runs_dir)
    monkeypatch.setattr(_module, "_origin_repo_slug", lambda: "starlink-awaken/omostation", raising=False)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setattr(_module, "WORKSPACE", workspace)
    git_log_calls = []
    real_subprocess = _module.subprocess

    def fake_git_log(command, **kwargs):
        git_log_calls.append(command)
        return real_subprocess.CompletedProcess(command, 0, "change (#5553)\n", "")

    _patch_subprocess_run(monkeypatch, fake_git_log)
    monkeypatch.setattr(_module, "_load_baseline", lambda: set())
    rc = main(["--window-days", "90", "--unconditional"])
    captured = capsys.readouterr()
    assert rc == 0, captured.out
    assert "PASS" in captured.out
    assert git_log_calls == [["git", "log", "origin/main", "--oneline"]]


def test_main_passes_for_run_with_landed_sha(tmp_path: Path, monkeypatch, capsys):
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    ts = _timestamp_days_ago(30)
    (runs_dir / "sha.yaml").write_text(
        "run_id: 20260727T100000Z-project-code-change-sha\n"
        "workflow_id: project-code-change\n"
        "status: ok\n"
        "agent_profile: governance-agent\n"
        "objective: landed via commit be0575690\n"
        "evidence:\n"
        "- merged in commit be0575690\n"
        f"created_at: '{ts}'\n"
        f"updated_at: '{ts}'\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(_module, "RUNS_DIR", runs_dir)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setattr(_module, "WORKSPACE", workspace)
    sha_calls = []

    def sha_is_landed(sha):
        sha_calls.append(sha)
        return sha == "be0575690"

    monkeypatch.setattr(_module, "_load_baseline", lambda: set())
    monkeypatch.setattr(_module, "_sha_landed", sha_is_landed)
    rc = main(["--unconditional", "--window-days", "90"])
    captured = capsys.readouterr()
    assert rc == 0, captured.out
    assert "PASS" in captured.out
    assert sha_calls == ["be0575690"]

# --- BET landing fallback (2026-10-25) ---
# run's own landing refs (intermediate SHA / superseded PR) expire, the check
# used to flag 13 already-finished BETs as blocking -- the work landed via
# later PRs, whose refs live in main's commit messages (squash writes
# "title (#NNNN)"). The tests below pin the INVERSE criterion: loosening the
# fallback is the easiest way to turn this gate into "never alarms".


def _write_bet_run(runs_dir: Path, run_id: str, bet: str | None, sha: str) -> None:
    ts = _timestamp_days_ago(30)
    lines = [
        "run_id: " + run_id,
        "workflow_id: project-code-change",
        "status: ok",
        "agent_profile: governance-agent",
        "objective: fixture",
    ]
    if bet:
        lines.append("bet_id: " + bet)
    lines.extend([
        "evidence:",
        "- landed as " + sha,
        f"created_at: '{ts}'",
        f"updated_at: '{ts}'",
    ])
    (runs_dir / f"{run_id}.yaml").write_text(
        chr(10).join(lines) + chr(10), encoding="utf-8"
    )


def test_fake_bet_with_no_main_trace_stays_blocking(tmp_path: Path, monkeypatch, capsys):
    """BET id has no trace in main -> must stay blocking (fallback must not mask)."""
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    _write_bet_run(
        runs_dir,
        "20260101T000000Z-project-code-change-fakebet",
        "BET-Y2Q9-ZZZ-999",
        "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef",
    )
    monkeypatch.setattr(_module, "RUNS_DIR", runs_dir)
    rc = main(["--unconditional", "--window-days", "90"])
    captured = capsys.readouterr()
    assert rc == 1, captured.out
    assert "blocking" in captured.out
    assert "sha:deadbeefdeadbeefdeadbeefdeadbeefdeadbeef" in captured.out


def test_nonexistent_bet_stays_blocking(tmp_path: Path, monkeypatch, capsys):
    """Fabricated BET -> still blocking."""
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    _write_bet_run(
        runs_dir,
        "20260101T000001Z-project-code-change-nobet",
        "BET-NOT-EXIST-12345",
        "cafecafecafecafecafecafecafecafecafe",
    )
    monkeypatch.setattr(_module, "RUNS_DIR", runs_dir)
    rc = main(["--unconditional", "--window-days", "90"])
    captured = capsys.readouterr()
    assert rc == 1, captured.out
    assert "blocking" in captured.out


def test_run_without_bet_id_stays_blocking(tmp_path: Path, monkeypatch, capsys):
    """Run without bet_id never uses the fallback -> still blocking."""
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    _write_bet_run(
        runs_dir,
        "20260101T000003Z-project-code-change-nobetid",
        None,
        "2222222222222222222222222222222222222222",
    )
    monkeypatch.setattr(_module, "RUNS_DIR", runs_dir)
    rc = main(["--unconditional", "--window-days", "90"])
    captured = capsys.readouterr()
    assert rc == 1, captured.out
    assert "blocking" in captured.out


def test_real_bet_with_main_commit_is_settled(tmp_path: Path, monkeypatch, capsys):
    """A landed BET fallback ref settles without reading the live origin."""
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    _write_bet_run(
        runs_dir,
        "20260101T000002Z-project-code-change-realbet",
        "BET-Y2Q3-T9-01",
        "1111111111111111111111111111111111111111",
    )
    monkeypatch.setattr(_module, "RUNS_DIR", runs_dir)
    monkeypatch.setattr(_module, "_load_baseline", lambda: set())
    monkeypatch.setattr(_module, "_bet_landed_refs", lambda run: {"pr:4304"})
    monkeypatch.setattr(_module, "_bet_log_refs", lambda bet: set())
    landed_calls = []

    def mark_pr_landed(refs):
        refs = set(refs)
        landed_calls.append(refs)
        return {ref: ref == "pr:4304" for ref in refs}

    monkeypatch.setattr(_module, "_refs_landed", mark_pr_landed)
    rc = main(["--unconditional", "--window-days", "90"])
    captured = capsys.readouterr()
    assert rc == 0, captured.out
    assert "PASS" in captured.out
    assert landed_calls == [
        {"sha:1111111111111111111111111111111111111111"},
        {"pr:4304"},
    ]


def test_bet_log_refs_extracts_pr_from_main(tmp_path: Path, monkeypatch):
    """_bet_log_refs extracts matching PR refs from a deterministic git log."""
    bet = "BET-Y2Q3-T9-01"
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setattr(_module, "WORKSPACE", workspace)
    calls = []
    real_subprocess = _module.subprocess

    def fake_git_log(command, **kwargs):
        calls.append((command, kwargs))
        return real_subprocess.CompletedProcess(
            command,
            0,
            f"abcd {bet}: merged change (#4304)\n"
            "efgh BET-Y2Q3-T9-02: unrelated change (#9999)\n",
            "",
        )

    _patch_subprocess_run(monkeypatch, fake_git_log)
    refs = _module._bet_log_refs(bet)
    assert refs == {"pr:4304"}
    assert calls == [
        (
            [
                "git",
                "log",
                "origin/main",
                "--oneline",
                "--grep",
                bet,
                "--fixed-strings",
            ],
            {
                "cwd": str(workspace),
                "capture_output": True,
                "text": True,
                "timeout": 30,
            },
        )
    ]


# ── git log 全文的进程内缓存 ───────────────────────────────────────────


def test_main_log_blob_cached_across_calls(monkeypatch):
    """`git log origin/main --oneline` 整进程只跑一次。

    回归 (2026-12-08 实测): 原实现把 log_blob 放在 `_refs_landed` 的**局部变量**
    里, 而该函数是在 `main()` 的 per-run 循环里逐个调用的 ⇒ 225 个 run 跑
    225 次 `git log`, 累计 27.8s (其中 `select.poll` 等待 21.5s), 是
    `check-work-landed` 在并行门禁里**偶发超时被杀**的根因 (串行 PASS /
    并行 FAIL; 门禁 `:307` 早已把 timeout 提到 240 仍不够)。
    缓存到模块级后整进程只跑一次, 读数逐字节不变 (43.7s → 5.9s)。
    """
    calls: list = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return SimpleNamespace(returncode=0, stdout="abc1234 fix (#123)\n", stderr="")

    _patch_subprocess_run(monkeypatch, fake_run)
    monkeypatch.setattr(_module, "_LOG_BLOB", None)

    for n in (123, 12, 1234):
        _module._refs_landed({f"pr:{n}"})

    assert len(calls) == 1, f"`git log origin/main --oneline` 被调了 {len(calls)} 次，应只 1 次"

    # 词边界语义不回退: #12 不得命中 #123
    assert _module._refs_landed({"pr:123"})["pr:123"] is True
    assert _module._refs_landed({"pr:12"})["pr:12"] is False


def test_main_log_blob_failure_is_fail_closed(monkeypatch):
    """git log 失败时 pr# 一律判未落地 (与原实现等价, 不静默)。"""
    def fake_run(cmd, **kwargs):
        return SimpleNamespace(returncode=1, stdout="", stderr="fatal: no origin/main")

    _patch_subprocess_run(monkeypatch, fake_run)
    monkeypatch.setattr(_module, "_LOG_BLOB", None)

    assert _module._refs_landed({"pr:1"})["pr:1"] is False
