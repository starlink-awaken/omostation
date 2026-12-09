"""Contract tests for the bounded Codex exec worker adapter."""

from __future__ import annotations

import importlib.util
import json
import os
import signal
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

SCRIPT = Path(__file__).parents[3] / "bin/gac/codex-worker-adapter.py"

# 重度环境依赖守卫 (2026-09-21): `test_worker_adapter_reconciles_both_planes_and_appends_real_origin_ack`
# 是**集成级**测试 —— 它 symlink 真实 `projects/ecos` (work_packet_compiler) 并经
# `uv run --project projects/omo ... omo.cli worker mesh-ack` 调用外部子进程,
# 而后者要求 omo 的 workspace 依赖链 (bus-foundation 等) 全部可构建。
# 缺任一项时该测试必然失败, 但其失败原因与断言正确性无关 —— 属环境性, 故优雅跳过。
# 注: CI 的 actions/checkout 带 `submodules: recursive`, 环境齐备, 故 CI 侧会真实执行。
#
# 2026-11-24 补强: 原先只探三个文件存在, 但**浅 init 的 worktree** 里这三个文件都在,
# 而依赖链仍缺 (实测 `projects/agora` 未 init ⇒ 空目录无 pyproject ⇒ `uv run` 构建失败),
# 于是守卫放行、测试以 `WORKER_ACK_REJECTED` 红 —— 与上面这段声明不符。改成直接探
# 「omo 工程能否经 uv 构建」, 让判据去问被检对象本身。
_WORKSPACE_ROOT = Path(__file__).parents[3]
_ECOS_COMPILER = _WORKSPACE_ROOT / "projects/ecos/src/ecos/ssot/tools/work_packet_compiler.py"
_OMO_CLI = _WORKSPACE_ROOT / "projects/omo/src/omo/cli.py"
_BUS_FOUNDATION_PYPROJECT = _WORKSPACE_ROOT / "projects/bus-foundation/pyproject.toml"
_OMO_PROJECT = _WORKSPACE_ROOT / "projects" / "omo"

_INTEGRATION_ENV_REASON = (
    "需 ecos(work_packet_compiler) + omo(src/omo/cli.py) + bus-foundation(pyproject) "
    "三者齐备才能经 uv 构建 omo 环境; 缺项属环境性, 非断言失败"
)

_OMO_BUILDABLE: bool | None = None


def _omo_env_buildable() -> bool:
    """探测一次并缓存: omo 工程能否经 uv 构建 (缺嵌套子模块时按构造失败)。"""
    global _OMO_BUILDABLE
    if _OMO_BUILDABLE is None:
        try:
            probe = subprocess.run(
                # --frozen: 用 lock 原样装, 不回写。少了它, manifest 与 lock 不一致时
                # `uv run` 会**重解析并改写子模块的 uv.lock** —— 2026-12-09 实证:
                # dependabot 抬了下限之后, 每跑一次这个文件都会改 projects/omo/uv.lock,
                # 测试污染跟踪文件且让「谁改的」无法归因。
                ["uv", "run", "--project", str(_OMO_PROJECT), "--frozen", "python", "-c", "import omo.cli"],
                cwd=_WORKSPACE_ROOT,
                capture_output=True,
                text=True,
                timeout=300,
                check=False,
            )
            _OMO_BUILDABLE = probe.returncode == 0
        except (OSError, subprocess.SubprocessError):
            _OMO_BUILDABLE = False
    return _OMO_BUILDABLE


def integration_env_ready() -> tuple[bool, str]:
    """(是否具备真实前提, 不具备时的跳过理由)。"""
    if not all(p.is_file() for p in (_ECOS_COMPILER, _OMO_CLI, _BUS_FOUNDATION_PYPROJECT)):
        return False, _INTEGRATION_ENV_REASON
    if not _omo_env_buildable():
        return False, "omo 环境不可构建 (uv run --project projects/omo 失败) —— 环境性, 非断言失败"
    return True, ""


WORKERS = Path(__file__).parents[3] / ".omo/_truth/registry/workers.yaml"
SPEC = importlib.util.spec_from_file_location("codex_worker_adapter", SCRIPT)
assert SPEC and SPEC.loader
adapter = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(adapter)


@pytest.fixture(autouse=True)
def _admitted_binding(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        adapter,
        "_validate_execution_binding",
        lambda **_kwargs: {
            "run_id": "run-1",
            "packet_id": "WP-1",
            "packet_hash": "sha256:" + "a" * 64,
            "instruction_digest": "sha256:" + "b" * 64,
        },
    )


def test_omo_env_probe_does_not_rewrite_uv_lock() -> None:
    """探活不得改写子模块的 `uv.lock`。

    `uv run --project projects/omo`（无 `--frozen`）在 manifest 与 lock 不一致时会
    **重解析并回写** lockfile —— 2026-12-09 实证：dependabot 抬了下限之后，每跑一次
    这个文件都会改 `projects/omo/uv.lock`（sha 变化），测试污染跟踪文件，且让
    「是谁改的」无法归因。修法：探活带 `--frozen`（用 lock 原样装，不回写）。
    """
    lock = _OMO_PROJECT / "uv.lock"
    if not lock.is_file():
        pytest.skip("omo 子模块未检出")
    before = lock.read_bytes()
    _omo_env_buildable()
    assert lock.read_bytes() == before, "探活改写了 projects/omo/uv.lock —— 缺 --frozen?"


def test_mesh_ack_dispatch_command_is_frozen() -> None:
    """bet-ledger 构造的 mesh-ack 派发命令必须带 `--frozen`。

    那是**运行期**命令: 少了 `--frozen`, manifest 与 lock 不一致时每次 worker 派发
    都会重解析并回写仓库的 `projects/omo/uv.lock` (2026-12-09 实证)。
    用 AST 定位命令字面量, 避免「按行号/窗口匹配」那种会漂的断言。
    """
    import ast

    path = SCRIPT.parents[2] / "bin" / "plan" / "bet-ledger.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = False
    for node in ast.walk(tree):
        if not isinstance(node, ast.List):
            continue
        vals = [e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
        if "mesh-ack" in vals and "omo.cli" in vals:
            assert "--frozen" in vals, "mesh-ack 派发命令缺 --frozen ⇒ 运行期会回写 uv.lock"
            found = True
    assert found, "没找到 mesh-ack 派发命令的构造点 —— 断言本身失效了"


def clone_root(tmp_path: Path) -> Path:
    root = tmp_path / "clone"
    git_dir = root / ".git"
    git_dir.mkdir(parents=True)
    (git_dir / "agent-clone-identity.json").write_text(
        json.dumps(
            {
                "schema": "agent-clone-identity/v1",
                "canonical_root": str(root),
                "ready": True,
            }
        ),
        encoding="utf-8",
    )
    return root


def test_validate_workspace_accepts_attempt_qualified_clone_identity(tmp_path: Path) -> None:
    root = clone_root(tmp_path)
    (root / ".git" / "agent-clone-identity.json").write_text(
        json.dumps(
            {
                "schema": "agent-clone-identity/v2",
                "agent_id": "actor-1",
                "actor_id": "actor-1",
                "delivery_attempt_id": "attempt-001",
                "working_branch": "agent/actor-1--attempt-001",
                "canonical_root": str(root),
                "ready": True,
            }
        ),
        encoding="utf-8",
    )

    assert adapter.validate_workspace(root) == root.resolve()

    identity = json.loads((root / ".git" / "agent-clone-identity.json").read_text())
    identity["delivery_attempt_id"] = "attempt-002"
    (root / ".git" / "agent-clone-identity.json").write_text(json.dumps(identity))
    with pytest.raises(adapter.AdapterError, match="workspace_not_independent_clone"):
        adapter.validate_workspace(root)


def real_clone_root(tmp_path: Path) -> Path:
    root = tmp_path / "real-clone"
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "-b", "task", str(root)], check=True)
    subprocess.run(
        ["git", "-C", str(root), "config", "user.name", "Test Worker"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(root), "config", "user.email", "worker@example.invalid"],
        check=True,
    )
    (root / "README.md").write_text("baseline\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "README.md"], check=True)
    subprocess.run(["git", "-C", str(root), "commit", "-q", "-m", "baseline"], check=True)
    (root / ".git/agent-clone-identity.json").write_text(
        json.dumps(
            {
                "schema": "agent-clone-identity/v1",
                "canonical_root": str(root),
                "ready": True,
            }
        ),
        encoding="utf-8",
    )
    return root


def write_prompt(*paths: str) -> str:
    constraints = "\n".join(f"- You may write to `{path}`" for path in paths)
    return f"# Worker Prompt Contract\n\n## Constraints\n\n{constraints}\n\n## Required deliverables\n"


def jsonl(message: str = "final answer") -> str:
    return "\n".join(
        [
            json.dumps({"type": "thread.started", "thread_id": "secret"}),
            json.dumps(
                {
                    "type": "item.completed",
                    "item": {"type": "agent_message", "text": "earlier"},
                }
            ),
            json.dumps(
                {
                    "type": "item.completed",
                    "item": {"type": "agent_message", "text": message},
                }
            ),
        ]
    )


class FakeProcess:
    def __init__(self, *, stdout: str | None = None, stderr: str = "", returncode: int = 0) -> None:
        self.pid = 43210
        self.stdout = jsonl() if stdout is None else stdout
        self.stderr = stderr
        self.returncode = returncode
        self.wait_calls: list[float | None] = []

    def communicate(self, timeout: float | None = None) -> tuple[str, str]:
        return self.stdout, self.stderr

    def wait(self, timeout: float | None = None) -> int:
        self.wait_calls.append(timeout)
        return self.returncode


class HungProcess(FakeProcess):
    def communicate(self, timeout: float | None = None) -> tuple[str, str]:
        raise subprocess.TimeoutExpired("codex", timeout)

    def wait(self, timeout: float | None = None) -> int:
        self.wait_calls.append(timeout)
        if len(self.wait_calls) == 1:
            raise subprocess.TimeoutExpired("codex", timeout)
        return self.returncode


class PartialHungProcess(HungProcess):
    def communicate(self, timeout: float | None = None) -> tuple[str, str]:
        raise subprocess.TimeoutExpired("codex", timeout, output=self.stdout)


def run_success(tmp_path: Path, **overrides):
    arguments = {
        "workspace_root": real_clone_root(tmp_path),
        "prompt": write_prompt("allowed.txt"),
        "execute": True,
        "popen_factory": lambda *_args, **_kwargs: FakeProcess(),
        "codex_resolver": lambda: Path("/usr/local/bin/codex"),
        "version_reader": lambda _binary: "codex-cli 0.147.0",
    }
    arguments.update(overrides)
    return adapter.run_worker(**arguments)


def test_dry_run_is_default_and_returns_only_fixed_command(tmp_path: Path):
    root = clone_root(tmp_path)

    result = adapter.run_worker(workspace_root=root, prompt="do work")

    assert result == {
        "binding_required": True,
        "binding_validation": "not_executed",
        "command": [
            "codex",
            "exec",
            "--approve-for-me",
            "--ephemeral",
            "--ignore-user-config",
            "--json",
            "--color",
            "never",
            "-C",
            str(root),
            "do work",
        ],
        "mode": "dry-run",
    }


def test_execute_uses_exact_argv_no_shell_and_scrubbed_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = real_clone_root(tmp_path)
    captured: dict[str, object] = {}
    monkeypatch.setenv("OPENAI_API_KEY", "secret")
    monkeypatch.setenv("HTTPS_PROXY", "http://secret")
    monkeypatch.setenv("SSH_AUTH_SOCK", "/tmp/secret")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "secret")
    monkeypatch.setenv("GITHUB_TOKEN", "secret")
    monkeypatch.setenv("CODEX_HOME", "/safe/codex-home")

    def start(argv, **kwargs):
        captured["argv"] = argv
        captured.update(kwargs)
        return FakeProcess()

    adapter.run_worker(
        workspace_root=root,
        prompt=write_prompt("allowed.txt"),
        execute=True,
        popen_factory=start,
        codex_resolver=lambda: Path("/opt/codex/bin/codex"),
        version_reader=lambda _binary: "codex-cli 0.147.0",
        group_probe=lambda _pid: False,
    )

    argv = captured["argv"]
    assert (
        argv[: argv.index("-C")]
        == adapter.fixed_argv(Path("/opt/codex/bin/codex"), root, write_prompt("allowed.txt"))[: argv.index("-C")]
    )
    execution_root = Path(argv[argv.index("-C") + 1])
    assert execution_root != root
    assert argv[-1] == write_prompt("allowed.txt")
    assert captured["shell"] is False
    assert captured["start_new_session"] is True
    assert captured["text"] is True
    env = captured["env"]
    assert env["CODEX_HOME"] == "/safe/codex-home"
    for name in (
        "OPENAI_API_KEY",
        "HTTPS_PROXY",
        "SSH_AUTH_SOCK",
        "AWS_SECRET_ACCESS_KEY",
        "GITHUB_TOKEN",
    ):
        assert name not in env


def test_scrubbed_environment_removes_incomplete_git_config_tuple(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("GIT_CONFIG_COUNT", "2")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "safe.directory")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "/private/tmp/one")
    monkeypatch.setenv("GIT_CONFIG_KEY_1", "safe.directory")
    monkeypatch.setenv("GIT_CONFIG_VALUE_1", "/private/tmp/two")

    env = adapter._scrubbed_environment()

    assert "GIT_CONFIG_COUNT" not in env
    assert not any(name.startswith("GIT_CONFIG_KEY_") for name in env)
    assert not any(name.startswith("GIT_CONFIG_VALUE_") for name in env)


@pytest.mark.parametrize(
    "version",
    [
        "codex 0.147.0",
        "codex-cli dev",
        "codex-cli 0.146.9",
        "",
        "codex-cli 0.147.0 extra",
    ],
)
def test_invalid_or_unsupported_codex_version_fails_before_launch(tmp_path: Path, version: str):
    called = False

    def start(*_args, **_kwargs):
        nonlocal called
        called = True
        raise AssertionError("must not launch")

    with pytest.raises(adapter.AdapterError, match="codex_identity_invalid"):
        adapter.run_worker(
            workspace_root=clone_root(tmp_path),
            prompt="x",
            execute=True,
            popen_factory=start,
            codex_resolver=lambda: Path("/usr/local/bin/codex"),
            version_reader=lambda _binary: version,
        )

    assert called is False


def test_missing_or_non_regular_codex_is_unavailable(tmp_path: Path):
    with pytest.raises(adapter.AdapterError, match="codex_unavailable"):
        adapter.run_worker(
            workspace_root=clone_root(tmp_path),
            prompt="x",
            execute=True,
            codex_resolver=lambda: None,
        )


@pytest.mark.parametrize("case", ["missing_identity", "linked_git", "identity_mismatch", "not_ready"])
def test_non_independent_workspace_is_rejected_before_launch(tmp_path: Path, case: str):
    root = clone_root(tmp_path)
    identity = root / ".git/agent-clone-identity.json"
    if case == "missing_identity":
        identity.unlink()
    elif case == "linked_git":
        identity.unlink()
        (root / ".git").rmdir()
        (root / ".git").write_text("gitdir: /shared/worktrees/x\n", encoding="utf-8")
    else:
        payload = json.loads(identity.read_text(encoding="utf-8"))
        payload["canonical_root" if case == "identity_mismatch" else "ready"] = (
            str(tmp_path / "other") if case == "identity_mismatch" else False
        )
        identity.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(adapter.AdapterError, match="workspace_not_independent_clone"):
        adapter.run_worker(workspace_root=root, prompt="x", execute=True)


def test_symlink_workspace_is_rejected(tmp_path: Path):
    root = clone_root(tmp_path)
    link = tmp_path / "linked"
    link.symlink_to(root, target_is_directory=True)

    with pytest.raises(adapter.AdapterError, match="workspace_not_independent_clone"):
        adapter.run_worker(workspace_root=link, prompt="x", execute=True)


def test_jsonl_projects_only_last_assistant_message(tmp_path: Path):
    result = run_success(
        tmp_path,
        popen_factory=lambda *_args, **_kwargs: FakeProcess(stdout=jsonl("safe final")),
    )

    assert result["output"] == "safe final"


def test_unknown_jsonl_event_keeps_provider_review_unknown(tmp_path: Path) -> None:
    receipt = tmp_path / "receipt.json"
    stdout = "\n".join(
        [
            json.dumps({"type": "future.provider.event", "detail": "secret"}),
            jsonl("safe final"),
        ]
    )

    result = run_success(
        tmp_path,
        receipt_path=receipt,
        popen_factory=lambda *_args, **_kwargs: FakeProcess(stdout=stdout),
    )

    assert result["receipt"]["supervision"]["provider_review"] == "unknown"
    assert "future.provider.event" not in receipt.read_text(encoding="utf-8")


@pytest.mark.parametrize("approval_event_type", ["exec_approval_request", "apply_patch_approval_request"])
def test_observed_approval_event_fails_closed_without_receipt_or_patch(
    tmp_path: Path, approval_event_type: str
) -> None:
    root = real_clone_root(tmp_path)
    receipt = tmp_path / "receipt.json"
    stdout = "\n".join(
        [
            json.dumps({"type": approval_event_type, "command": "secret"}),
            jsonl("safe final"),
        ]
    )

    def start(argv, **_kwargs):
        execution_root = Path(argv[argv.index("-C") + 1])
        (execution_root / "allowed.txt").write_text("candidate\n", encoding="utf-8")
        return FakeProcess(stdout=stdout)

    with pytest.raises(adapter.AdapterError, match="human_approval_required") as raised:
        adapter.run_worker(
            workspace_root=root,
            prompt=write_prompt("allowed.txt"),
            execute=True,
            receipt_path=receipt,
            popen_factory=start,
            codex_resolver=lambda: Path("/usr/local/bin/codex"),
            version_reader=lambda _binary: "codex-cli 0.147.0",
            group_probe=lambda _pid: False,
        )

    assert raised.value.provider_review == "human_required"
    assert raised.value.provider_attempt["state"] == "failed"
    assert raised.value.provider_attempt["error_code"] == "human_approval_required"
    assert not receipt.exists()
    assert not (root / "allowed.txt").exists()
    assert (
        subprocess.run(
            ["git", "-C", str(root), "status", "--short"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        == ""
    )


@pytest.mark.parametrize(
    ("stdout", "returncode", "error"),
    [
        (jsonl(), 7, "worker_nonzero"),
        ("", 0, "worker_output_invalid"),
        ("not-json\n", 0, "worker_output_invalid"),
        (
            json.dumps({"type": "item.completed", "item": {"type": "command_execution"}}),
            0,
            "worker_output_invalid",
        ),
    ],
)
def test_nonzero_empty_or_malformed_output_fails_closed(tmp_path: Path, stdout: str, returncode: int, error: str):
    with pytest.raises(adapter.AdapterError, match=error):
        run_success(
            tmp_path,
            popen_factory=lambda *_args, **_kwargs: FakeProcess(stdout=stdout, returncode=returncode),
        )


def test_provider_quota_failure_is_explicit_and_redacted(tmp_path: Path) -> None:
    with pytest.raises(adapter.AdapterError, match="provider_quota_exhausted") as raised:
        run_success(
            tmp_path,
            popen_factory=lambda *_args, **_kwargs: FakeProcess(
                stdout="",
                stderr="insufficient_quota: private provider detail",
                returncode=7,
            ),
        )

    assert raised.value.provider_attempt["state"] == "failed"
    assert raised.value.provider_attempt["error_code"] == "provider_quota_exhausted"
    assert "private provider detail" not in json.dumps(raised.value.provider_attempt)


def test_exact_marker_must_match_final_message(tmp_path: Path):
    with pytest.raises(adapter.AdapterError, match="marker_mismatch"):
        run_success(tmp_path, expect_exact="expected")


def test_timeout_sends_term_then_kill_and_waits_after_each(tmp_path: Path):
    process = HungProcess()
    signals: list[tuple[int, signal.Signals]] = []

    with pytest.raises(adapter.AdapterError, match="worker_timeout"):
        run_success(
            tmp_path,
            popen_factory=lambda *_args, **_kwargs: process,
            group_terminator=lambda pid, value: signals.append((pid, value)),
            timeout_seconds=1,
        )

    assert signals == [(process.pid, signal.SIGTERM), (process.pid, signal.SIGKILL)]
    assert len(process.wait_calls) == 2


@pytest.mark.parametrize(
    ("partial_stdout", "provider_review"),
    [
        (json.dumps({"type": "turn.started"}), "timed_out"),
        (
            json.dumps({"type": "apply_patch_approval_request", "path": "/private/secret"}),
            "human_required",
        ),
    ],
)
def test_timeout_classifies_partial_jsonl_without_receipt_or_patch_application(
    tmp_path: Path, partial_stdout: str, provider_review: str
) -> None:
    root = real_clone_root(tmp_path)
    receipt = tmp_path / "receipt.json"
    process = PartialHungProcess(stdout=partial_stdout)

    def start(argv, **_kwargs):
        execution_root = Path(argv[argv.index("-C") + 1])
        (execution_root / "allowed.txt").write_text("candidate\n", encoding="utf-8")
        return process

    with pytest.raises(adapter.AdapterError, match="worker_timeout") as raised:
        adapter.run_worker(
            workspace_root=root,
            prompt=write_prompt("allowed.txt"),
            execute=True,
            receipt_path=receipt,
            popen_factory=start,
            codex_resolver=lambda: Path("/usr/local/bin/codex"),
            version_reader=lambda _binary: "codex-cli 0.147.0",
            group_terminator=lambda *_args: None,
            group_probe=lambda _pid: False,
            timeout_seconds=1,
        )

    assert raised.value.provider_review == provider_review
    assert not receipt.exists()
    assert not (root / "allowed.txt").exists()


def test_timeout_parent_exit_does_not_hide_surviving_process_group(tmp_path: Path):
    process = HungProcess()
    process.wait = lambda timeout=None: process.returncode
    signals: list[tuple[int, signal.Signals]] = []
    probe_results = iter([True, False])

    with pytest.raises(adapter.AdapterError, match="worker_timeout"):
        run_success(
            tmp_path,
            popen_factory=lambda *_args, **_kwargs: process,
            group_probe=lambda _pid: next(probe_results),
            group_terminator=lambda pid, value: signals.append((pid, value)),
            timeout_seconds=1,
        )

    assert signals == [
        (process.pid, signal.SIGTERM),
        (process.pid, signal.SIGKILL),
    ]


def test_unconfirmed_timeout_cleanup_has_stable_failure(tmp_path: Path):
    process = HungProcess()
    process.wait = lambda timeout=None: (_ for _ in ()).throw(subprocess.TimeoutExpired("codex", timeout))

    with pytest.raises(adapter.AdapterError, match="cleanup_unconfirmed"):
        run_success(
            tmp_path,
            popen_factory=lambda *_args, **_kwargs: process,
            group_terminator=lambda *_args: None,
            timeout_seconds=1,
        )


def test_git_status_failure_is_not_reported_as_no_changed_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        adapter.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=7, stdout=""),
    )

    with pytest.raises(adapter.AdapterError) as raised:
        adapter._default_changed_paths_reader(tmp_path)

    assert raised.value.code == "git_status_failed"


def test_git_status_timeout_is_not_reported_as_no_changed_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    def time_out(*_args, **_kwargs):
        raise subprocess.TimeoutExpired("git status", 10)

    monkeypatch.setattr(adapter.subprocess, "run", time_out)

    with pytest.raises(adapter.AdapterError) as raised:
        adapter._default_changed_paths_reader(tmp_path)

    assert raised.value.code == "git_status_timeout"


def test_surviving_process_group_after_parent_exit_fails_closed(tmp_path: Path):
    process = FakeProcess()
    signals: list[tuple[int, signal.Signals]] = []
    probe_results = iter([True, False])

    with pytest.raises(adapter.AdapterError) as raised:
        run_success(
            tmp_path,
            popen_factory=lambda *_args, **_kwargs: process,
            group_probe=lambda _pid: next(probe_results),
            group_terminator=lambda pid, value: signals.append((pid, value)),
        )

    assert raised.value.code == "process_leaked"
    assert signals == [(process.pid, signal.SIGTERM)]


def test_receipt_is_exclusive_temp_only_canonical_and_redacted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    receipt = Path(os.getenv("TMPDIR", "/tmp")) / f"codex-receipt-{tmp_path.name}.json"
    monkeypatch.setenv("PRIVATE_TOKEN", "receipt-secret")
    try:
        result = run_success(tmp_path, receipt_path=receipt)
        raw = receipt.read_text(encoding="utf-8")
        payload = json.loads(raw)

        assert raw == json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
        assert payload["schema"] == "codex-worker-execution/v1"
        assert payload["worker"] == "codex"
        assert payload["status"] == "succeeded"
        assert payload["changed_paths"] == []
        assert payload["output_sha256"] == adapter.digest_text("final answer")
        assert payload["supervision"] == {
            "controller_approval": "granted",
            "provider_review": "completed_without_observed_escalation",
        }
        assert payload["readiness"] == "model_output_observed"
        assert payload["provider_attempt"]["provider_id"] == "codex"
        assert payload["provider_attempt"]["transport"] == "codex_exec"
        assert payload["provider_attempt"]["route_ref"] is None
        assert payload["provider_attempt"]["state"] == "succeeded"
        assert payload["provider_attempt"]["authority"]["workspace_admission"] == ("verified_independent_clone")
        assert payload["baseline_digest"].startswith("sha256:")
        assert payload["post_digest"].startswith("sha256:")
        assert payload["patch_digest"].startswith("sha256:")
        assert payload["baseline_digest"] == payload["post_digest"]
        assert payload["receipt_sha256"] == adapter.receipt_digest(payload)
        assert result["receipt"] == payload
        for secret in (
            "allowed.txt",
            "final answer",
            "receipt-secret",
            "secret",
            "thread_id",
        ):
            assert secret not in raw

        with pytest.raises(adapter.AdapterError, match="unsafe_receipt"):
            run_success(tmp_path / "again", receipt_path=receipt)
    finally:
        receipt.unlink(missing_ok=True)


def test_receipt_outside_system_temp_is_rejected(tmp_path: Path):
    # 「仓外」目录用检出根: 结构上不在任何系统临时根之下 (worktree 约定落在 ~/ws-*)。
    # 原来用 `Path.cwd()` —— 在 /tmp/<worktree> 里跑时 cwd 解析到 /private/tmp 之内,
    # 会被判成「临时」⇒ 既不抛错也不写文件, 用例当场假红 (2026-11-24 实证)。
    receipt = SCRIPT.parents[2] / f"unsafe-codex-receipt-{tmp_path.name}.json"
    try:
        with pytest.raises(adapter.AdapterError, match="unsafe_receipt"):
            run_success(tmp_path, receipt_path=receipt)
    finally:
        receipt.unlink(missing_ok=True)


def test_receipt_write_failure_is_stable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    receipt = Path(os.getenv("TMPDIR", "/tmp")) / f"codex-receipt-fail-{tmp_path.name}.json"
    monkeypatch.setattr(
        adapter,
        "_write_receipt",
        lambda *_args: (_ for _ in ()).throw(OSError("secret")),
    )

    with pytest.raises(adapter.AdapterError, match="receipt_write_failed"):
        run_success(tmp_path, receipt_path=receipt)


def test_partial_staged_receipt_is_removed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    receipt = tmp_path / "receipt.json"

    def partial_write(path: Path, _payload) -> None:
        path.write_text("partial", encoding="utf-8")
        raise OSError("write failed")

    monkeypatch.setattr(adapter, "_write_receipt", partial_write)

    with pytest.raises(OSError, match="write failed"):
        adapter._stage_receipt(receipt, {"status": "candidate"})

    assert list(tmp_path.iterdir()) == []


def test_cli_exposes_only_bounded_options_and_emits_final_message(monkeypatch: pytest.MonkeyPatch, capsys):
    monkeypatch.setattr(adapter, "run_worker", lambda **_kwargs: {"output": "final\n", "receipt": None})

    assert adapter.main(["run", "--execute", "--workspace-root", "/clone", "--prompt", "x"]) == 0
    assert capsys.readouterr().out == "final\n"
    with pytest.raises(SystemExit):
        adapter.build_parser().parse_args(
            [
                "run",
                "--workspace-root",
                "/clone",
                "--prompt",
                "x",
                "--model",
                "dangerous",
            ]
        )


def test_cli_failure_emits_only_safe_provider_review(monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    monkeypatch.setattr(
        adapter,
        "run_worker",
        lambda **_kwargs: (_ for _ in ()).throw(
            adapter.AdapterError("worker_timeout", provider_review="human_required")
        ),
    )

    assert adapter.main(["run", "--execute", "--workspace-root", "/clone", "--prompt", "secret"]) == 2
    assert json.loads(capsys.readouterr().err) == {
        "error_code": "worker_timeout",
        "provider_review": "human_required",
        "status": "failed",
    }


def test_codex_worker_registry_admits_manual_orca_and_bounded_exec_profiles() -> None:
    registry = list(yaml.safe_load_all(WORKERS.read_text(encoding="utf-8")))[-1]
    codex = next(worker for worker in registry["workers"] if worker["id"] == "codex")

    assert codex["enabled"] is True
    assert codex["admission_state"] == "admitted"
    assert codex["provider_ref"] == "codex"
    assert codex["require_explicit_capabilities"] is True
    assert codex["allowed_operation_level"] == "L1"
    assert codex["write_scope"] == {
        "mode": "task_declared_only",
        "forbidden_paths": [
            ".omo/state/system.yaml",
            ".omo/goals/current.yaml",
            "convergence.yaml",
        ],
    }
    assert codex["transports"] == {
        "cli_prompt": {
            "command": ('uv run --with pyyaml python "{workspace_root}/bin/gac/orca-codex-supervisor.py" start'),
            "worker_ack_protocol": "omo-worker-origin-ack/v1",
            "provider_conformance": {
                "transport_id": "orca_manual_break_glass",
                "backend_ref": "codex",
                "route_ref": None,
                "operation_level": "L1",
                "write_scope": "human_gated",
                "workspace_admission": "verified_independent_clone",
                "states": ["awaiting_human_action", "settled_observed", "failed"],
            },
        },
        "bounded_exec": {
            "command": (
                'uv run --with pyyaml python "{workspace_root}/bin/gac/codex-worker-adapter.py" '
                'run --execute --workspace-root "{workspace_root}" --run-id "{run_id}" '
                '--packet-id "{packet_id}" --packet-hash "{packet_hash}" '
                '--instruction-binding-json "{instruction_binding_json}" '
                '--timeout-seconds 900 --prompt "{prompt}"'
            ),
            "worker_ack_protocol": "omo-worker-origin-ack/v1",
            "provider_conformance": {
                "transport_id": "codex_exec",
                "backend_ref": "codex",
                "route_ref": None,
                "operation_level": "L1",
                "write_scope": "bounded",
                "workspace_admission": "verified_independent_clone",
                "states": ["succeeded", "failed"],
            },
        },
    }
    assert codex["supervision"] == {
        "controller_approval": "required",
        "provider_review": "manual_click_required",
        "waiting_state": "awaiting_human_action",
        "readiness_evidence": "settled_worker_done_and_transcript_digest",
        "transport_ack_is_readiness": False,
        "controller_direct_start_required": True,
    }


def test_execution_clone_applies_only_declared_worker_delta(tmp_path: Path) -> None:
    root = real_clone_root(tmp_path)
    (root / "preexisting.txt").write_text("keep me\n", encoding="utf-8")
    receipt = tmp_path / "codex-worker-receipt.json"

    def start(argv, **_kwargs):
        execution_root = Path(argv[argv.index("-C") + 1])
        assert execution_root != root
        (execution_root / "allowed.txt").write_text("worker result\n", encoding="utf-8")
        return FakeProcess(stdout=jsonl("done"))

    result = adapter.run_worker(
        workspace_root=root,
        prompt=write_prompt("allowed.txt"),
        execute=True,
        receipt_path=receipt,
        popen_factory=start,
        codex_resolver=lambda: Path("/usr/local/bin/codex"),
        version_reader=lambda _binary: "codex-cli 0.147.0",
        group_probe=lambda _pid: False,
    )

    assert (root / "allowed.txt").read_text(encoding="utf-8") == "worker result\n"
    assert (root / "preexisting.txt").read_text(encoding="utf-8") == "keep me\n"
    payload = result["receipt"]
    assert payload["changed_paths"] == ["allowed.txt"]
    assert payload["baseline_digest"] != payload["post_digest"]
    assert payload["patch_digest"] != f"sha256:{adapter.digest_text('')}"
    assert "worker result" not in receipt.read_text(encoding="utf-8")


def test_out_of_scope_execution_is_discarded_without_touching_clone(
    tmp_path: Path,
) -> None:
    root = real_clone_root(tmp_path)

    def start(argv, **_kwargs):
        execution_root = Path(argv[argv.index("-C") + 1])
        (execution_root / "forbidden.txt").write_text("must not land\n", encoding="utf-8")
        return FakeProcess(stdout=jsonl("done"))

    with pytest.raises(adapter.AdapterError, match="write_scope_violation"):
        adapter.run_worker(
            workspace_root=root,
            prompt=write_prompt("allowed.txt"),
            execute=True,
            popen_factory=start,
            codex_resolver=lambda: Path("/usr/local/bin/codex"),
            version_reader=lambda _binary: "codex-cli 0.147.0",
            group_probe=lambda _pid: False,
        )

    assert not (root / "forbidden.txt").exists()
    assert (
        subprocess.run(
            ["git", "-C", str(root), "status", "--short"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        == ""
    )


def test_execution_commit_or_ignored_write_is_discarded(
    tmp_path: Path,
) -> None:
    for case in ("commit", "ignored"):
        root = real_clone_root(tmp_path / case)
        baseline = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

        def start(argv, _case=case, **_kwargs):
            execution_root = Path(argv[argv.index("-C") + 1])
            if _case == "commit":
                (execution_root / "allowed.txt").write_text("commit\n", encoding="utf-8")
                subprocess.run(
                    ["git", "-C", str(execution_root), "add", "allowed.txt"],
                    check=True,
                )
                subprocess.run(
                    [
                        "git",
                        "-C",
                        str(execution_root),
                        "-c",
                        "user.name=Worker",
                        "-c",
                        "user.email=worker@example.invalid",
                        "commit",
                        "-q",
                        "-m",
                        "must not land",
                    ],
                    check=True,
                )
            else:
                (execution_root / ".gitignore").write_text("ignored/\n", encoding="utf-8")
                (execution_root / "ignored").mkdir()
                (execution_root / "ignored/secret.txt").write_text("ignored\n", encoding="utf-8")
            return FakeProcess(stdout=jsonl("done"))

        with pytest.raises(
            adapter.AdapterError,
            match="worker_commit_forbidden|ignored_write_forbidden",
        ):
            adapter.run_worker(
                workspace_root=root,
                prompt=write_prompt("allowed.txt", ".gitignore"),
                execute=True,
                popen_factory=start,
                codex_resolver=lambda: Path("/usr/local/bin/codex"),
                version_reader=lambda _binary: "codex-cli 0.147.0",
                group_probe=lambda _pid: False,
            )

        assert (
            subprocess.run(
                ["git", "-C", str(root), "rev-parse", "HEAD"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
            == baseline
        )
        assert not (root / "allowed.txt").exists()
        assert not (root / "ignored").exists()


def test_receipt_publish_failure_rolls_back_applied_patch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = real_clone_root(tmp_path)
    receipt = tmp_path / "receipt.json"

    def start(argv, **_kwargs):
        execution_root = Path(argv[argv.index("-C") + 1])
        (execution_root / "allowed.txt").write_text("candidate\n", encoding="utf-8")
        return FakeProcess(stdout=jsonl("done"))

    monkeypatch.setattr(
        adapter,
        "_publish_receipt",
        lambda *_args: (_ for _ in ()).throw(OSError("publish failed")),
    )

    with pytest.raises(adapter.AdapterError, match="receipt_write_failed"):
        adapter.run_worker(
            workspace_root=root,
            prompt=write_prompt("allowed.txt"),
            execute=True,
            receipt_path=receipt,
            popen_factory=start,
            codex_resolver=lambda: Path("/usr/local/bin/codex"),
            version_reader=lambda _binary: "codex-cli 0.147.0",
            group_probe=lambda _pid: False,
        )

    assert not (root / "allowed.txt").exists()
    assert not receipt.exists()
    assert (
        subprocess.run(
            ["git", "-C", str(root), "status", "--short"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        == ""
    )


def test_delta_failure_removes_staged_receipt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = real_clone_root(tmp_path)
    receipt = tmp_path / "receipt.json"
    monkeypatch.setattr(
        adapter,
        "_apply_delta",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(adapter.AdapterError("delta_apply_unconfirmed")),
    )

    with pytest.raises(adapter.AdapterError, match="delta_apply_unconfirmed"):
        adapter.run_worker(
            workspace_root=root,
            prompt=write_prompt("allowed.txt"),
            execute=True,
            receipt_path=receipt,
            popen_factory=lambda *_args, **_kwargs: FakeProcess(stdout=jsonl("done")),
            codex_resolver=lambda: Path("/usr/local/bin/codex"),
            version_reader=lambda _binary: "codex-cli 0.147.0",
            group_probe=lambda _pid: False,
        )

    assert not receipt.exists()
    assert not list(tmp_path.glob(".receipt.json.*.tmp"))


def test_no_delta_rechecks_original_clone_before_success(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = real_clone_root(tmp_path)
    original_apply = adapter._apply_delta

    def mutate_then_apply(*args, **kwargs) -> None:
        (root / "README.md").write_text("concurrent\n", encoding="utf-8")
        original_apply(*args, **kwargs)

    monkeypatch.setattr(adapter, "_apply_delta", mutate_then_apply)

    with pytest.raises(adapter.AdapterError, match="workspace_changed_during_execution"):
        adapter.run_worker(
            workspace_root=root,
            prompt=write_prompt("allowed.txt"),
            execute=True,
            popen_factory=lambda *_args, **_kwargs: FakeProcess(stdout=jsonl("done")),
            codex_resolver=lambda: Path("/usr/local/bin/codex"),
            version_reader=lambda _binary: "codex-cli 0.147.0",
            group_probe=lambda _pid: False,
        )

    assert (root / "README.md").read_text(encoding="utf-8") == "concurrent\n"


def test_same_path_concurrent_mutation_blocks_apply_without_overwrite(
    tmp_path: Path,
) -> None:
    root = real_clone_root(tmp_path)
    allowed = root / "README.md"

    def start(argv, **_kwargs):
        execution_root = Path(argv[argv.index("-C") + 1])
        (execution_root / "README.md").write_text("worker\n", encoding="utf-8")
        allowed.write_text("concurrent\n", encoding="utf-8")
        return FakeProcess(stdout=jsonl("done"))

    with pytest.raises(adapter.AdapterError, match="workspace_changed_during_execution"):
        adapter.run_worker(
            workspace_root=root,
            prompt=write_prompt("README.md"),
            execute=True,
            popen_factory=start,
            codex_resolver=lambda: Path("/usr/local/bin/codex"),
            version_reader=lambda _binary: "codex-cli 0.147.0",
            group_probe=lambda _pid: False,
        )

    assert allowed.read_text(encoding="utf-8") == "concurrent\n"


def test_real_initialized_submodule_gitlink_change_is_rejected(
    tmp_path: Path,
) -> None:
    child = tmp_path / "child"
    child.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(child)], check=True)
    subprocess.run(["git", "-C", str(child), "config", "user.name", "Child"], check=True)
    subprocess.run(
        ["git", "-C", str(child), "config", "user.email", "child@example.invalid"],
        check=True,
    )
    (child / "child.txt").write_text("one\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(child), "add", "child.txt"], check=True)
    subprocess.run(["git", "-C", str(child), "commit", "-q", "-m", "one"], check=True)
    root = real_clone_root(tmp_path / "parent")
    subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "protocol.file.allow=always",
            "submodule",
            "add",
            "-q",
            str(child),
            "vendor/child",
        ],
        check=True,
    )
    subprocess.run(["git", "-C", str(root), "commit", "-qam", "submodule"], check=True)

    def start(argv, **_kwargs):
        execution_root = Path(argv[argv.index("-C") + 1])
        (execution_root / "vendor/child").mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "-C", str(execution_root), "rm", "-q", "vendor/child"], check=True)
        return FakeProcess(stdout=jsonl("done"))

    with pytest.raises(adapter.AdapterError, match="worker_gitlink_forbidden"):
        adapter.run_worker(
            workspace_root=root,
            prompt=write_prompt("vendor/child"),
            execute=True,
            popen_factory=start,
            codex_resolver=lambda: Path("/usr/local/bin/codex"),
            version_reader=lambda _binary: "codex-cli 0.147.0",
            group_probe=lambda _pid: False,
        )

    assert subprocess.run(
        ["git", "-C", str(root), "ls-files", "-s", "vendor/child"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.startswith("160000 ")


def test_shared_workspace_root_has_direct_rejection_regression() -> None:
    with pytest.raises(adapter.AdapterError, match="workspace_not_independent_clone"):
        adapter.validate_workspace(Path.home() / "Workspace")


def test_execute_rejects_binding_before_provider_resolution(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def reject(**_kwargs):
        raise adapter.AdapterError("instruction_binding_required")

    def forbidden():
        raise AssertionError("provider resolution must follow binding validation")

    monkeypatch.setattr(adapter, "_validate_execution_binding", reject)
    with pytest.raises(adapter.AdapterError, match="instruction_binding_required"):
        adapter.run_worker(
            workspace_root=tmp_path,
            prompt="x",
            execute=True,
            codex_resolver=forbidden,
        )


def test_execute_completes_pending_worker_ack_before_provider_resolution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = real_clone_root(tmp_path)
    order: list[str] = []
    delivery_binding = {
        "run_id": "run-ack-order",
        "packet_id": "WP-BET-1",
        "packet_hash": "sha256:" + "a" * 64,
        "instruction_binding": {
            "instruction_ref": "repo://docs/operations/blueprint-agent-instruction-pack-v1.md",
            "instruction_version": "blueprint-agent-instruction-pack/v1",
            "content_digest": "sha256:" + "b" * 64,
            "instruction_profile": "executor",
        },
    }
    monkeypatch.setattr(
        adapter,
        "_validate_execution_binding",
        lambda **_kwargs: {"worker_ack_state": "pending", "instruction_digest": "sha256:" + "b" * 64},
    )

    def acknowledge(**_kwargs):
        order.append("worker_ack")
        return {"worker_ack_state": "proceed", "instruction_digest": "sha256:" + "b" * 64}

    def resolve_provider():
        order.append("provider_resolution")
        return Path("/opt/codex/bin/codex")

    monkeypatch.setattr(adapter, "_complete_worker_origin_ack", acknowledge)
    adapter.run_worker(
        workspace_root=root,
        prompt=write_prompt("allowed.txt"),
        execute=True,
        delivery_binding=delivery_binding,
        popen_factory=lambda *_args, **_kwargs: FakeProcess(),
        codex_resolver=resolve_provider,
        version_reader=lambda _binary: "codex-cli 0.147.0",
        group_probe=lambda _pid: False,
    )

    assert order == ["worker_ack", "provider_resolution"]


def test_controller_facing_ack_subcommand_is_not_exposed() -> None:
    with pytest.raises(SystemExit):
        adapter.build_parser().parse_args(["ack"])


def test_shared_validator_rehashes_packet_and_remeasures_instruction_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ledger_path = SCRIPT.parents[1] / "plan" / "bet-ledger.py"
    spec = importlib.util.spec_from_file_location("test_worker_binding_contract", ledger_path)
    assert spec is not None and spec.loader is not None
    contract = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = contract
    spec.loader.exec_module(contract)

    instruction = tmp_path / "docs/operations/blueprint-agent-instruction-pack-v1.md"
    instruction.parent.mkdir(parents=True)
    instruction.write_bytes(b"canonical instruction bytes\n")
    instruction_binding = contract.resolve_instruction_binding(workspace=tmp_path)
    packet = {"packet_id": "WP-1", "instruction_binding": instruction_binding}

    def packet_hash(value: dict[str, object]) -> str:
        encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
        return "sha256:" + __import__("hashlib").sha256(encoded).hexdigest()

    declared_hash = packet_hash(packet)
    run_dir = tmp_path / ".omo/_delivery/agent-workflows/runs"
    run_dir.mkdir(parents=True)
    (run_dir / "run-1.yaml").write_text(
        yaml.safe_dump(
            {
                "run_id": "run-1",
                "instruction_binding": instruction_binding,
                "work_packet": packet,
                "work_packet_hash": declared_hash,
            }
        ),
        encoding="utf-8",
    )
    validated: list[dict[str, object]] = []
    monkeypatch.setattr(contract, "_work_packet_compiler", lambda _root: (lambda value: value, packet_hash))
    monkeypatch.setattr(
        contract,
        "validate_work_packet_run",
        lambda payload, _paths, **_kwargs: validated.append(payload),
    )

    receipt = contract.validate_worker_instruction_binding(
        workspace=tmp_path,
        run_id="run-1",
        packet_id="WP-1",
        packet_hash=declared_hash,
        instruction_binding=instruction_binding,
    )

    assert receipt["instruction_digest"] == instruction_binding["content_digest"]
    assert validated and validated[0]["run_id"] == "run-1"
    instruction.write_bytes(b"drifted instruction bytes\n")
    with pytest.raises(contract.SpecBindingContractError, match="INSTRUCTION_SOURCE_DRIFT"):
        contract.validate_worker_instruction_binding(
            workspace=tmp_path,
            run_id="run-1",
            packet_id="WP-1",
            packet_hash=declared_hash,
            instruction_binding=instruction_binding,
        )


def test_authenticated_ack_rejects_missing_malformed_or_mismatched_proof_before_broker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ledger_path = SCRIPT.parents[1] / "plan" / "bet-ledger.py"
    spec = importlib.util.spec_from_file_location("test_worker_ack_contract", ledger_path)
    assert spec is not None and spec.loader is not None
    contract = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(contract)
    instruction = {
        "instruction_ref": "repo://docs/operations/blueprint-agent-instruction-pack-v1.md",
        "instruction_version": "blueprint-agent-instruction-pack/v1",
        "content_digest": "sha256:" + "b" * 64,
        "instruction_profile": "executor",
    }
    kwargs = {
        "workspace": tmp_path,
        "workflow_run_id": "run-1",
        "trace_id": "trace-1",
        "dispatch_id": "dispatch-1",
        "worker_id": "codex",
        "step_run_id": "step-1",
        "admission_id": "admission-1",
        "packet_id": "WP-BET-1",
        "packet_hash": "sha256:" + "a" * 64,
        "instruction_binding": instruction,
        "ack_decision": "proceed",
        "lease_seconds": 1200,
        "omo_dir": ".omo",
    }
    monkeypatch.setattr(
        contract.subprocess,
        "run",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("OMO broker must stay untouched")),
    )

    with pytest.raises(contract.SpecBindingContractError, match="ORIGIN_PROOF_REQUIRED"):
        contract.perform_authenticated_worker_ack(**kwargs, origin_proof=None)
    with pytest.raises(contract.SpecBindingContractError, match="ORIGIN_PROOF_INVALID"):
        contract.perform_authenticated_worker_ack(
            **kwargs,
            origin_proof="controller-knows-only-public-fields",
        )

    monkeypatch.setattr(
        contract,
        "validate_worker_instruction_binding",
        lambda **_kwargs: (_ for _ in ()).throw(
            contract.SpecBindingContractError("WORKER_BINDING_MESH_SNAPSHOT_MISMATCH")
        ),
    )
    with pytest.raises(contract.SpecBindingContractError, match="MESH_SNAPSHOT_MISMATCH"):
        contract.perform_authenticated_worker_ack(**kwargs, origin_proof="p" * 43)


def test_shared_validator_reconciles_matching_workflow_and_mesh_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ledger_path = SCRIPT.parents[1] / "plan" / "bet-ledger.py"
    spec = importlib.util.spec_from_file_location("test_ambiguous_worker_binding_contract", ledger_path)
    assert spec is not None and spec.loader is not None
    contract = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(contract)
    instruction_path = tmp_path / "docs/operations/blueprint-agent-instruction-pack-v1.md"
    instruction_path.parent.mkdir(parents=True)
    instruction_path.write_text("instruction\n", encoding="utf-8")
    instruction = contract.resolve_instruction_binding(workspace=tmp_path)
    run_path = tmp_path / ".omo/_delivery/agent-workflows/runs/run-ambiguous.yaml"
    run_path.parent.mkdir(parents=True)
    run_path.write_text(
        yaml.safe_dump(
            {
                "run_id": "run-ambiguous",
                "work_packet": {"packet_id": "WP-BET-1", "instruction_binding": instruction},
                "work_packet_hash": "sha256:" + "a" * 64,
                "instruction_binding": instruction,
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        contract,
        "_load_durable_mesh_snapshot",
        lambda _root, _run_id: {
            "workflow_run_id": "run-ambiguous",
            "worker": {
                "packet_id": "WP-BET-1",
                "packet_hash": "sha256:" + "a" * 64,
                "instruction_binding": instruction,
            },
        },
    )
    monkeypatch.setattr(
        contract, "_work_packet_compiler", lambda _root: (lambda value: value, lambda _value: "sha256:" + "a" * 64)
    )
    monkeypatch.setattr(contract, "validate_work_packet_run", lambda *_args, **_kwargs: None)

    receipt = contract.validate_worker_instruction_binding(
        workspace=tmp_path,
        run_id="run-ambiguous",
        packet_id="WP-BET-1",
        packet_hash="sha256:" + "a" * 64,
        instruction_binding=instruction,
    )

    assert receipt["worker_ack_state"] == "pending"


def test_adapter_accepts_one_real_persisted_governed_run(tmp_path: Path) -> None:
    # 同文件第二个用例的既有惯例: 缺 ecos/omo 或 omo 环境不可构建属**环境性**
    # (未 init 子模块 / 干净检出 / 浅 init 的 worktree), 不是断言失败 —— 见文件头
    # `integration_env_ready()`。没有这道守卫时, 任何新 worktree 跑本文件都会红一条,
    # 而 CI 递归检出子模块所以绿。
    ready, reason = integration_env_ready()
    if not ready:
        pytest.skip(reason)
    workspace = tmp_path / "workspace"
    spec_path = workspace / "docs/superpowers/specs/worker-binding.md"
    instruction_path = workspace / "docs/operations/blueprint-agent-instruction-pack-v1.md"
    spec_path.parent.mkdir(parents=True)
    instruction_path.parent.mkdir(parents=True)
    spec_path.write_text(
        "---\n"
        "schema_version: specification/v1\n"
        "spec_version: 1.0.0\n"
        "status: accepted\n"
        "bet_id: BET-REAL-WORKER-BINDING\n"
        "---\n\n"
        "# Accepted worker binding specification\n",
        encoding="utf-8",
    )
    instruction_path.write_text("# Canonical worker instructions\n", encoding="utf-8")
    (workspace / "projects").mkdir()
    (workspace / "projects/ecos").symlink_to(SCRIPT.parents[2] / "projects/ecos")

    spec_digest = __import__("hashlib").sha256(spec_path.read_bytes()).hexdigest()
    ledger_path = workspace / "docs/plans/3y-bet-ledger.yaml"
    ledger_path.parent.mkdir(parents=True)
    ledger_path.write_text(
        f"""bets:
  - id: BET-REAL-WORKER-BINDING
    status: candidate
    track: T1-TRUTH
    window: Y1Q3
    title: Real worker binding
    appetite: 1 day
    priority: P0
    risk_level: L1
    human_gate: false
    goal: Prove the persisted delivery identity
    non_goals: [No provider launch]
    done_when: [Worker binding is accepted]
    verify:
      - cmd: python3 -c pass
        expect: exit 0
    workflow: bet-execution
    write_surfaces: [README.md]
    accepted_specifications:
      - spec_ref: repo://docs/superpowers/specs/worker-binding.md
        spec_version: 1.0.0
        content_digest: sha256:{spec_digest}
        decision_ref: decision://accepted/BET-REAL-WORKER-BINDING
""",
        encoding="utf-8",
    )

    ledger_path_module = SCRIPT.parents[1] / "plan" / "bet-ledger.py"
    module_spec = importlib.util.spec_from_file_location("real_worker_binding_contract", ledger_path_module)
    assert module_spec is not None and module_spec.loader is not None
    contract = importlib.util.module_from_spec(module_spec)
    sys.modules[module_spec.name] = contract
    module_spec.loader.exec_module(contract)
    prepared = contract.prepare_bet_execution("BET-REAL-WORKER-BINDING", workspace=workspace)
    run_id = "run-real-binding"
    run_path = workspace / ".omo/_delivery/agent-workflows/runs" / f"{run_id}.yaml"
    run_path.parent.mkdir(parents=True)
    run_path.write_text(
        yaml.safe_dump(
            {
                "run_id": run_id,
                "bet_id": "BET-REAL-WORKER-BINDING",
                **prepared,
            }
        ),
        encoding="utf-8",
    )
    packet = prepared["work_packet"]
    adapter_spec = importlib.util.spec_from_file_location("real_codex_worker_adapter", SCRIPT)
    assert adapter_spec is not None and adapter_spec.loader is not None
    real_adapter = importlib.util.module_from_spec(adapter_spec)
    adapter_spec.loader.exec_module(real_adapter)
    receipt = real_adapter._validate_execution_binding(
        workspace_root=workspace,
        delivery_binding={
            "run_id": run_id,
            "packet_id": packet["packet_id"],
            "packet_hash": prepared["work_packet_hash"],
            "instruction_binding": prepared["instruction_binding"],
        },
    )

    assert receipt == {
        "run_id": run_id,
        "packet_id": packet["packet_id"],
        "packet_hash": prepared["work_packet_hash"],
        "instruction_digest": prepared["instruction_binding"]["content_digest"],
        "worker_ack_state": "not_dispatched",
    }


def test_worker_adapter_reconciles_both_planes_and_appends_real_origin_ack(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 集成级: 见文件头守卫说明 —— 缺 ecos/omo/bus-foundation 或 omo 环境不可构建时优雅跳过
    ready, reason = integration_env_ready()
    if not ready:
        pytest.skip(reason)
    workspace = tmp_path / "workspace"
    spec_path = workspace / "docs/superpowers/specs/worker-mesh-ack.md"
    instruction_path = workspace / "docs/operations/blueprint-agent-instruction-pack-v1.md"
    spec_path.parent.mkdir(parents=True)
    instruction_path.parent.mkdir(parents=True)
    spec_path.write_text(
        "---\n"
        "schema_version: specification/v1\n"
        "spec_version: 1.0.0\n"
        "status: accepted\n"
        "bet_id: BET-REAL-MESH-ACK\n"
        "---\n\n"
        "# Accepted worker Mesh ACK specification\n",
        encoding="utf-8",
    )
    instruction_path.write_text("# Canonical worker instructions\n", encoding="utf-8")
    (workspace / "projects").mkdir()
    (workspace / "projects/ecos").symlink_to(SCRIPT.parents[2] / "projects/ecos")
    (workspace / "projects/omo").symlink_to(SCRIPT.parents[2] / "projects/omo")
    spec_digest = __import__("hashlib").sha256(spec_path.read_bytes()).hexdigest()
    ledger_path = workspace / "docs/plans/3y-bet-ledger.yaml"
    ledger_path.parent.mkdir(parents=True)
    ledger_path.write_text(
        f"""bets:
  - id: BET-REAL-MESH-ACK
    status: candidate
    track: T1-TRUTH
    window: Y1Q3
    title: Real Mesh ACK
    appetite: 1 day
    priority: P0
    risk_level: L1
    human_gate: false
    goal: Prove authenticated ACK transport
    non_goals: [No provider launch]
    done_when: [Worker ACK is durable]
    verify:
      - cmd: python3 -c pass
        expect: exit 0
    workflow: bet-execution
    write_surfaces: [README.md]
    accepted_specifications:
      - spec_ref: repo://docs/superpowers/specs/worker-mesh-ack.md
        spec_version: 1.0.0
        content_digest: sha256:{spec_digest}
        decision_ref: decision://accepted/BET-REAL-MESH-ACK
""",
        encoding="utf-8",
    )

    ledger_module = SCRIPT.parents[1] / "plan" / "bet-ledger.py"
    module_spec = importlib.util.spec_from_file_location("real_mesh_ack_contract", ledger_module)
    assert module_spec is not None and module_spec.loader is not None
    contract = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(contract)
    prepared = contract.prepare_bet_execution("BET-REAL-MESH-ACK", workspace=workspace)
    packet = prepared["work_packet"]

    omo_src = str(SCRIPT.parents[2] / "projects/omo/src")
    if omo_src not in sys.path:
        sys.path.insert(0, omo_src)
    from omo.worker_lifecycle import new_worker_ack_origin_proof, record_step_dispatch
    from omo.workflow_mesh import WorkflowMeshStore, new_workflow_event

    run_id = "run-real-mesh-ack"
    trace_id = "trace-real-mesh-ack"
    step_run_id = f"{run_id}:execute"
    admission_id = "admission-real-mesh-ack"
    now = __import__("datetime").datetime.now(__import__("datetime").UTC)
    grant = {
        "admission_id": admission_id,
        "status": "admitted",
        "workflow_run_id": run_id,
        "trace_id": trace_id,
        "backend": "test",
        "step_run_ids": [step_run_id],
        "capabilities": ["verification"],
        "policy_digest": "policy-real-mesh-ack",
        # record_step_dispatch 要求 admission.request_identity 存在且与 packet 一致
        # (非 exact 路径只需 packet_id / packet_hash; 见 worker_lifecycle.py)。
        "request_identity": {
            "packet_id": packet["packet_id"],
            "packet_hash": prepared["work_packet_hash"],
            "instruction_binding": prepared["instruction_binding"],
        },
        "issued_at": now.isoformat(),
        "expires_at": (now + __import__("datetime").timedelta(hours=1)).isoformat(),
    }
    grant["proof"] = (
        __import__("hashlib")
        .sha256(json.dumps(grant, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())
        .hexdigest()
    )
    omo_dir = workspace / ".omo"
    store = WorkflowMeshStore(omo_dir)
    store.append(new_workflow_event("WorkflowRequested", run_id, trace_id=trace_id))
    store.append(
        new_workflow_event(
            "WorkflowAdmitted",
            run_id,
            trace_id=trace_id,
            payload={"admission": grant, **grant},
        )
    )
    origin_proof = new_worker_ack_origin_proof()
    record_step_dispatch(
        omo_dir,
        workflow_run_id=run_id,
        trace_id=trace_id,
        dispatch_id="dispatch-real-mesh-ack",
        worker_id="codex",
        step_run_id=step_run_id,
        admission_id=admission_id,
        policy_digest=grant["policy_digest"],
        packet_id=packet["packet_id"],
        packet_hash=prepared["work_packet_hash"],
        instruction_binding=prepared["instruction_binding"],
        ack_origin_proof=origin_proof,
    )
    run_path = workspace / ".omo/_delivery/agent-workflows/runs" / f"{run_id}.yaml"
    run_path.parent.mkdir(parents=True)
    run_path.write_text(
        yaml.safe_dump(
            {
                "run_id": run_id,
                "bet_id": "BET-REAL-MESH-ACK",
                **prepared,
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    delivery_binding = {
        "run_id": run_id,
        "packet_id": packet["packet_id"],
        "packet_hash": prepared["work_packet_hash"],
        "instruction_binding": prepared["instruction_binding"],
    }
    pending = contract.validate_worker_instruction_binding(
        workspace=workspace,
        run_id=run_id,
        packet_id=packet["packet_id"],
        packet_hash=prepared["work_packet_hash"],
        instruction_binding=prepared["instruction_binding"],
    )
    assert pending["worker_ack_state"] == "pending"
    monkeypatch.setenv("OMO_WORKER_ACK_ORIGIN_PROOF", origin_proof)
    monkeypatch.setenv(
        "OMO_WORKER_ACK_CONTEXT_JSON",
        json.dumps(
            {
                "workflow_run_id": run_id,
                "trace_id": trace_id,
                "dispatch_id": "dispatch-real-mesh-ack",
                "worker_id": "codex",
                "step_run_id": step_run_id,
                "admission_id": admission_id,
                "packet_id": packet["packet_id"],
                "packet_hash": prepared["work_packet_hash"],
                "instruction_binding": prepared["instruction_binding"],
                "lease_seconds": 1200,
                "omo_dir": ".omo",
            },
            sort_keys=True,
            separators=(",", ":"),
        ),
    )

    receipt = contract.complete_worker_origin_ack(
        workspace=workspace,
        delivery_binding=delivery_binding,
        binding_receipt=pending,
    )

    assert receipt["ack_outcome"] == "acknowledged"
    assert receipt["worker_ack_state"] == "proceed"
    worker = WorkflowMeshStore(omo_dir).worker_snapshot(run_id)
    assert worker is not None
    assert worker["ack_decision"] == "proceed"
    assert worker["packet_hash"] == prepared["work_packet_hash"]
    assert origin_proof not in (omo_dir / "_knowledge/workflow-mesh/events.jsonl").read_text(encoding="utf-8")
