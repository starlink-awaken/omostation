"""门禁的「检出是否备齐」结构化 preflight。

契约来源：2026-11-15 实测 —— `gac-local-gate --strict` 在 `origin/main` 的 fresh
worktree（不 init 子模块、不物化生成态）上 **16/87 hard fail**，逐条定性后
**16/16 都是缺输入**（15 条子模块未初始化 + 1 条生成态未物化）；同一份 295 条
BOS 声明在 canonical 检出上是 `score 94.0 / gap 0`，在 fresh worktree 上是
`62.6 / gap 184`。

`preflight` 字段**不改变** `hard_fails` 与退出码：它只把「这棵树没备齐」变成
机器可读的信号，让缺输入造成的红不再与真缺陷同形。
"""

from __future__ import annotations

import importlib.util
import io
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "bin" / "gac" / "gac-local-gate.py"


def _load():
    spec = importlib.util.spec_from_file_location("gac_local_gate_preflight", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _fake_subprocess(monkeypatch: pytest.MonkeyPatch, module, stdout: str) -> None:
    class _Proc:
        def __init__(self, out: str) -> None:
            self.stdout = out

    monkeypatch.setattr(module.subprocess, "run", lambda *a, **k: _Proc(stdout))


def test_uninitialized_submodules_parses_dash_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _load()
    _fake_subprocess(
        monkeypatch,
        module,
        "-aaaaaaa projects/agora (heads/main)\n"
        " bbbbbbb projects/ecos (heads/main)\n"
        "-ccccccc projects/omo (heads/main)\n",
    )
    assert module._uninitialized_submodules() == ["projects/agora", "projects/omo"]


def test_uninitialized_submodules_empty_when_all_checked_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load()
    _fake_subprocess(monkeypatch, module, " aaaaaaa projects/ecos (heads/main)\n")
    assert module._uninitialized_submodules() == []


def test_preflight_incomplete_when_inputs_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _load()
    monkeypatch.setattr(module, "declared_source_preflight", lambda: {"status": "OBSERVED"}, raising=False)
    monkeypatch.setattr(module, "SGF_POLICY_YAML", module.WORKSPACE / "does-not-exist.yaml")
    monkeypatch.setattr(module, "_uninitialized_submodules", lambda: ["projects/agora"])
    monkeypatch.setattr(module, "GENERATED_INPUTS", (module.WORKSPACE / "absent.yaml",))

    report = module.preflight_report()

    assert report["complete"] is False
    assert report["sgf_policy_loaded"] is False
    assert report["uninitialized_submodules"] == ["projects/agora"]
    assert report["missing_generated_inputs"] == [str(module.WORKSPACE / "absent.yaml")]
    assert len(report["reasons"]) == 3  # policy + 子模块 + 生成态，三条都在


def test_preflight_complete_when_inputs_present(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _load()
    monkeypatch.setattr(module, "declared_source_preflight", lambda: {"status": "OBSERVED"}, raising=False)
    existing = module.WORKSPACE / "README.md"
    monkeypatch.setattr(module, "SGF_POLICY_YAML", existing)
    monkeypatch.setattr(module, "_uninitialized_submodules", lambda: [])
    monkeypatch.setattr(module, "GENERATED_INPUTS", (Path("README.md"),))

    report = module.preflight_report()

    assert report["complete"] is True
    assert report["reasons"] == []


def test_run_gate_carries_preflight(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _load()
    monkeypatch.setattr(module, "gate_checks", lambda *a, **k: ())
    monkeypatch.setattr(module, "run_checks", lambda checks: [])
    monkeypatch.setattr(module, "change_lane_files_for_scope", lambda *a, **k: [])
    monkeypatch.setattr(module, "_read_state_fingerprint", lambda: {})
    monkeypatch.setattr(module, "_check_drift", lambda snap: None)
    monkeypatch.setattr(module, "_update_drift_topic", lambda report, drift: None)
    monkeypatch.setattr(module, "extract_finding_topics", lambda results: [])
    monkeypatch.setattr(module, "preflight_report", lambda: {"complete": False, "reasons": ["x"]})

    report = module.run_gate(scope="files", files=["README.md"], strict=True)

    assert report["preflight"] == {"complete": False, "reasons": ["x"]}
    # preflight 不得改变判定语义：没有 hard_fails 时门仍是绿的
    assert report["ok"] is True


def test_print_human_banner_only_when_incomplete(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _load()
    base = {
        "ok": True,
        "scope": "files",
        "change_lane_files": [],
        "checks": [],
        "hard_fails": [],
        "soft_warns": [],
        "finding_topics": [],
    }

    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        module.print_human({**base, "preflight": {"complete": True, "reasons": []}})
    assert "检出未备齐" not in err.getvalue()

    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        module.print_human(
            {**base, "preflight": {"complete": False, "reasons": ["子模块未初始化: projects/agora"]}}
        )
    assert "检出未备齐" in err.getvalue()
    assert "projects/agora" in err.getvalue()


def _git_fixture(path: Path, *args: str) -> str:
    import subprocess

    result = subprocess.run(
        ["git", "-C", str(path), "-c", "user.name=Fixture", "-c",
         "user.email=fixture@example.invalid", "-c", "core.hooksPath=/dev/null", *args],
        check=True, capture_output=True, text=True, timeout=10,
    )
    return result.stdout.strip()


def _source_fixture(tmp_path: Path, *, gitlink: bool = False) -> Path:
    root = tmp_path / "root"
    root.mkdir()
    _git_fixture(root, "init", "-q")
    (root / ".gitmodules").write_text(
        '[submodule "fixture"]\n\tpath = projects/fixture\n'
        '\turl = https://github.com/example/fixture.git\n',
        encoding="utf-8",
    )
    _git_fixture(root, "add", ".gitmodules")
    if gitlink:
        child = root / "projects/fixture"
        child.mkdir(parents=True)
        _git_fixture(child, "init", "-q")
        _git_fixture(child, "remote", "add", "origin", "https://github.com/example/fixture.git")
        (child / "README.md").write_text("fixture only\n")
        _git_fixture(child, "add", "README.md")
        _git_fixture(child, "commit", "-qm", "fixture")
        pin = _git_fixture(child, "rev-parse", "HEAD")
        _git_fixture(root, "update-index", "--add", "--cacheinfo", f"160000,{pin},projects/fixture")
    _git_fixture(root, "commit", "-qm", "fixture declaration")
    return root


def test_detached_declaration_missing_and_cache_only(monkeypatch, tmp_path):
    module = _load()
    root = _source_fixture(tmp_path)
    monkeypatch.setattr(module, "WORKSPACE", root)
    assert module._uninitialized_submodules() == []
    absent = module.declared_source_preflight()
    assert absent["declared_count"] == absent["detached_count"] == 1
    assert absent["gitlink_count"] == 0
    assert absent["status"] == "INCOMPLETE"
    assert absent["projects"] == [
        {"path": "projects/fixture", "layout": "DETACHED_DECLARATION", "status": "ABSENT"}
    ]
    (root / "projects/fixture/.venv").mkdir(parents=True)
    cached = module.declared_source_preflight()
    assert cached["status"] == "INCOMPLETE"
    assert cached["unverified_paths"] == ["projects/fixture"]
    assert cached["status_counts"] == {"NOT_OWN_GIT_ROOT": 1}
    assert cached["release_pin_verified"] is False
    assert cached["runtime_verified"] is False


def test_detached_identity_then_wrong_identity(monkeypatch, tmp_path):
    module = _load()
    root = _source_fixture(tmp_path)
    monkeypatch.setattr(module, "WORKSPACE", root)
    child = root / "projects/fixture"
    child.mkdir(parents=True)
    _git_fixture(child, "init", "-q")
    _git_fixture(child, "remote", "add", "origin", "https://github.com/example/fixture.git")
    (child / "README.md").write_text("fixture only\n")
    _git_fixture(child, "add", "README.md")
    _git_fixture(child, "commit", "-qm", "fixture")
    observed = module.declared_source_preflight()
    assert observed["status"] == "OBSERVED"
    assert observed["status_counts"] == {"OBSERVED_UNPINNED": 1}
    assert observed["release_pin_verified"] is False
    _git_fixture(child, "remote", "set-url", "origin", "https://github.com/example/other.git")
    wrong = module.declared_source_preflight()
    assert wrong["status"] == "INCOMPLETE"
    assert wrong["status_counts"] == {"WRONG_OR_UNKNOWN_REPOSITORY": 1}


def test_legacy_gitlink_is_distinct(monkeypatch, tmp_path):
    module = _load()
    root = _source_fixture(tmp_path, gitlink=True)
    monkeypatch.setattr(module, "WORKSPACE", root)
    result = module.declared_source_preflight()
    assert result["gitlink_count"] == result["declared_count"] == 1
    assert result["detached_count"] == 0
    assert result["projects"] == [
        {"path": "projects/fixture", "layout": "GITLINK", "status": "PIN_MATCH"}
    ]
    assert result["release_pin_verified"] is False


def test_declared_source_unknown_never_empty_pass(monkeypatch, tmp_path):
    module = _load()
    root = _source_fixture(tmp_path)
    monkeypatch.setattr(module, "WORKSPACE", root)
    (root / ".gitmodules").write_text("invalid metadata", encoding="utf-8")
    result = module.declared_source_preflight()
    assert result["status"] == "NOT_MEASURED"
    assert result["declared_count"] is None
    assert result["reason"] == "DECLARED_SOURCE_TOPOLOGY_UNAVAILABLE"


def test_declared_source_gap_is_reported_without_changing_legacy_status(monkeypatch, tmp_path):
    module = _load()
    root = _source_fixture(tmp_path)
    monkeypatch.setattr(module, "WORKSPACE", root)
    monkeypatch.setattr(module, "SGF_POLICY_YAML", root / ".gitmodules")
    monkeypatch.setattr(module, "GENERATED_INPUTS", ())
    result = module.preflight_report()
    assert result["complete"] is False
    assert result["uninitialized_submodules"] == []
    assert result["declared_sources"]["unverified_paths"] == ["projects/fixture"]
    assert any("declared source" in reason for reason in result["reasons"])


def test_declared_source_observation_does_not_suppress_hard_failure(monkeypatch, tmp_path):
    module = _load()
    root = _source_fixture(tmp_path)
    (root / "bin").mkdir()
    (root / "bin/check.py").write_text("# fixture\n")
    monkeypatch.setattr(module, "WORKSPACE", root)
    monkeypatch.setattr(module, "SGF_POLICY_YAML", root / ".gitmodules")
    monkeypatch.setattr(module, "GENERATED_INPUTS", ())
    monkeypatch.setattr(module, "gate_checks", lambda *a, **kw: (("fixture-check", ["bin/check.py"]),))
    monkeypatch.setattr(module, "run_checks", lambda _: [{
        "name": "fixture-check", "command": "bin/check.py", "ok": False,
        "returncode": 1, "skipped": False, "stdout": "",
        "stderr": "synthetic timeout", "duration_ms": 1,
    }])
    monkeypatch.setattr(module, "change_lane_files_for_scope", lambda *a, **kw: [])
    monkeypatch.setattr(module, "_read_state_fingerprint", lambda: {})
    monkeypatch.setattr(module, "_check_drift", lambda _: None)
    monkeypatch.setattr(module, "_update_drift_topic", lambda *a: None)
    monkeypatch.setattr(module, "extract_finding_topics", lambda _: [])
    monkeypatch.setattr(module, "projection_read", lambda *a, **kw: (tmp_path / "metrics.jsonl",))
    monkeypatch.setattr(module, "interpreter_roots_report", lambda: {})
    monkeypatch.setattr(module, "gate_coverage_report", lambda: {"source": "sgf_policy"})
    report = module.run_gate(scope="files", files=["bin/check.py"], strict=True)
    assert not report["ok"]
    assert report["coverage_status"] == "INCOMPLETE"
    assert [row["name"] for row in report["hard_fails"]] == ["fixture-check"]
    assert report["preflight"]["declared_sources"]["unverified_paths"] == ["projects/fixture"]
