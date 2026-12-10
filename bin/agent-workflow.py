#!/usr/bin/env python3
"""Executable agent workflow runner for project-level governance."""

from __future__ import annotations

_CLAIMS_AUTHORITY_ID = "omo-claims-authority-r0"
_CLAIMS_AUTHORITY_RESPONSE_SCHEMA = "claims-authority-response/v2"
_CLAIMS_AUTHORITY_STATUS_SCHEMA = "claims-authority-status/v2"
_CLAIMS_AUTHORITY_BROKER_REL = "projects/omo/src/omo/workflow/claims_authority.py"
_CLAIMS_AUTHORITY_FROZEN_VERBS = frozenset(
    {
        "observe-claim",
        "begin-claim-mutation",
        "settle-claim-mutation",
        "mark-claim-mutation-operator-required",
        "resolve-claim-mutation-unknown",
        "activate-shadow",
        "issue-legacy-fence",
        "enter-legacy-publishing",
        "settle-legacy-publication",
        "mark-legacy-operator-required",
        "resolve-legacy-unknown",
        "evaluate-graduation",
        "status",
    }
)


def _claims_authority_canonical_json(value: object) -> str:
    import json

    return json.dumps(
        value,
        ensure_ascii=True,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _claims_authority_emit(response: dict) -> None:
    import sys

    sys.stdout.write(_claims_authority_canonical_json(response) + "\n")


def _claims_authority_error(code: str, *, sequence: int = 0) -> dict:
    return {
        "ok": False,
        "schema": _CLAIMS_AUTHORITY_RESPONSE_SCHEMA,
        "authority_id": _CLAIMS_AUTHORITY_ID,
        "sequence": sequence,
        "result": None,
        "error": {"code": code},
    }


def _claims_authority_ok(result: dict, *, sequence: int = 0) -> dict:
    return {
        "ok": True,
        "schema": _CLAIMS_AUTHORITY_RESPONSE_SCHEMA,
        "authority_id": _CLAIMS_AUTHORITY_ID,
        "sequence": sequence,
        "result": result,
        "error": None,
    }


def _claims_authority_integration_root():
    """Production integration root is passwd-derived Workspace only."""
    import os
    import pwd
    from pathlib import Path

    account_home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    return account_home / "Workspace"


def _claims_authority_broker_path(integration_root=None):
    from pathlib import Path

    root = Path(integration_root) if integration_root is not None else _claims_authority_integration_root()
    return (root / _CLAIMS_AUTHORITY_BROKER_REL).resolve()


def _claims_authority_load_broker(broker_path):
    import importlib.util
    import sys
    from pathlib import Path

    path = Path(broker_path)
    if not path.is_file():
        raise FileNotFoundError(str(path))
    # Load from exact committed paths without importing the public ``omo``
    # package or consulting caller-supplied sys.path entries.  The broker uses
    # ``from ..event_ledger.schema`` so a top-level file module cannot preserve
    # its package-relative import contract.  Private namespace packages keep
    # that contract while avoiding package ``__init__`` side effects.
    package_name = "_omo_claims_authority_broker_stdio"
    workflow_dir = path.parent
    omo_dir = workflow_dir.parent
    event_ledger_dir = omo_dir / "event_ledger"
    if not event_ledger_dir.is_dir():
        raise FileNotFoundError(str(event_ledger_dir))

    def purge_namespace():
        for loaded_name in tuple(sys.modules):
            if loaded_name == package_name or loaded_name.startswith(package_name + "."):
                sys.modules.pop(loaded_name, None)

    # One request owns one process in production, but tests may load more than
    # once.  Remove only this private namespace so stale private modules cannot
    # redirect a later exact-path load.  Never touch public ``omo`` modules.
    purge_namespace()

    def install_namespace(name, directory):
        namespace_spec = importlib.util.spec_from_loader(name, loader=None, is_package=True)
        if namespace_spec is None:
            raise ImportError(f"cannot create private namespace {name}")
        namespace_spec.submodule_search_locations = [str(directory)]
        namespace = importlib.util.module_from_spec(namespace_spec)
        namespace.__path__ = [str(directory)]
        sys.modules[name] = namespace

    try:
        install_namespace(package_name, omo_dir)
        install_namespace(f"{package_name}.workflow", workflow_dir)
        install_namespace(f"{package_name}.event_ledger", event_ledger_dir)

        module_name = f"{package_name}.workflow.claims_authority"
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load claims authority broker from {path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)

        module_file = getattr(module, "__file__", None)
        if not isinstance(module_file, str) or Path(module_file).resolve() != path.resolve():
            raise ImportError("claims authority broker path mismatch")
        schema_name = f"{package_name}.event_ledger.schema"
        loaded_schema = sys.modules.get(schema_name)
        if loaded_schema is not None:
            schema_file = getattr(loaded_schema, "__file__", None)
            expected_schema = (event_ledger_dir / "schema.py").resolve()
            if not isinstance(schema_file, str) or Path(schema_file).resolve() != expected_schema:
                raise ImportError("claims authority schema path mismatch")
        return module
    except BaseException:
        purge_namespace()
        raise


def _claims_authority_unactivated_status() -> dict:
    return {
        "schema": _CLAIMS_AUTHORITY_STATUS_SCHEMA,
        "authority_id": _CLAIMS_AUTHORITY_ID,
        "security_level": "R0_COOPERATIVE",
        "activation_state": "unactivated",
        "authority_epoch": 0,
        "descriptor_digest": None,
        "sequence": 0,
        "last_receipt_digest": None,
        "observed_at": None,
        "fresh": False,
        "effective_claim_authority": "v1",
        "instruction_capable": False,
        "code": "not_activated",
    }


def _claims_authority_parse_argv(argv: list[str]) -> tuple[str, object | None]:
    import json
    import sys

    if argv == ["status", "--json"]:
        return "status", None
    if len(argv) == 3 and argv[1:] == ["--request-json", "-"]:
        verb = argv[0]
        if verb not in _CLAIMS_AUTHORITY_FROZEN_VERBS or verb == "status":
            raise ValueError("REQUEST_SCHEMA_INVALID")
        raw = sys.stdin.read().strip()
        try:
            decoded = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError("REQUEST_SCHEMA_INVALID") from exc
        if not isinstance(decoded, dict) or _claims_authority_canonical_json(decoded) != raw:
            raise ValueError("REQUEST_SCHEMA_INVALID")
        return verb, decoded
    raise ValueError("REQUEST_SCHEMA_INVALID")


def _claims_authority_verify_descriptor_closure(integration_root, broker_path) -> str | None:
    """Best-effort closure check before broker dispatch. Returns error code or None."""
    import os
    from pathlib import Path

    root = Path(integration_root)
    broker = Path(broker_path)
    # Two independent path resolutions must agree; env/cwd must not redirect.
    first = (root / _CLAIMS_AUTHORITY_BROKER_REL).resolve()
    second = Path(os.path.join(str(root), *_CLAIMS_AUTHORITY_BROKER_REL.split("/"))).resolve()
    if first != second or first != broker.resolve():
        return "AUTHORITY_DESCRIPTOR_MISMATCH"
    # Caller environment overrides are ignored for path selection (never consulted).
    return None


def _claims_authority_early_main(argv: list[str] | None = None) -> int:
    """Stdio claims-authority entry before any repository import."""
    import sys

    args = list(sys.argv[2:] if argv is None else argv)
    try:
        verb, request = _claims_authority_parse_argv(args)
    except ValueError:
        _claims_authority_emit(_claims_authority_error("REQUEST_SCHEMA_INVALID"))
        return 2

    integration_root = _claims_authority_integration_root()
    broker_path = _claims_authority_broker_path(integration_root)
    mismatch = _claims_authority_verify_descriptor_closure(integration_root, broker_path)
    if mismatch is not None:
        _claims_authority_emit(_claims_authority_error(mismatch))
        return 2

    try:
        broker = _claims_authority_load_broker(broker_path)
    except (FileNotFoundError, ImportError, OSError, SyntaxError, TypeError, AttributeError):
        # Lazy: missing Wave A child code is typed and non-blocking before activation.
        if verb == "status":
            status = _claims_authority_unactivated_status()
            _claims_authority_emit(_claims_authority_ok(status, sequence=0))
            return 0
        _claims_authority_emit(_claims_authority_error("AUTHORITY_UNAVAILABLE"))
        return 2

    dispatch = getattr(broker, "dispatch_request", None)
    if not callable(dispatch):
        _claims_authority_emit(_claims_authority_error("AUTHORITY_UNAVAILABLE"))
        return 2

    try:
        response = dispatch(verb, request)
    except Exception as exc:  # noqa: BLE001 - map broker typed errors to envelope
        code = getattr(exc, "code", None)
        if not isinstance(code, str) or not code:
            code = "AUTHORITY_UNAVAILABLE"
        _claims_authority_emit(_claims_authority_error(code))
        return 2

    if not isinstance(response, dict) or response.get("schema") != _CLAIMS_AUTHORITY_RESPONSE_SCHEMA:
        _claims_authority_emit(_claims_authority_error("AUTHORITY_UNAVAILABLE"))
        return 2
    _claims_authority_emit(response)
    return 0 if response.get("ok") is True else 2


# Claims-authority must run before sys.path mutation or omo/ecos imports.
if __name__ == "__main__":
    import sys as _sys_for_claims_authority

    if len(_sys_for_claims_authority.argv) > 1 and _sys_for_claims_authority.argv[1] == "claims-authority":
        raise SystemExit(_claims_authority_early_main(_sys_for_claims_authority.argv[2:]))

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import ModuleType
from typing import Any

# Resolve workspace and add omo src to PYTHONPATH dynamically
WORKSPACE = Path(__file__).resolve().parents[1]

# 前置缺席的退出码 = `bin/gac/gac-local-gate.py::CHECK_SKIP_EXIT_CODE`。
# 门禁里 8 个 `agent-workflow-*` check 都跑本脚本; 子模块未检出是**输入没备齐**,
# 不是检查失败。用 78 让门禁记 `[SKIP]` (显形、不翻转 gate), 而不是 `[FAIL]`。
# 旧码 2 与「真回归」同形, 代价是 sgf-policy 不得不把这 5 条标成 `broken: true`
# —— 而它们在标准 `gac-worktree.sh claim` (会 init 子模块) 的 worktree 里
# 实跑全部 rc=0, 于是 5 项自检在最该起作用的环境里从不运行 (2026-12-05 实测)。
PREREQ_ABSENT_EXIT = 78


def _require_pkg_src(rel: str, package: str, missing: str) -> Path:
    """挂上**必需**的子模块 src；未检出（或只检出到空目录）时给可读诊断而非裸 traceback。

    旧行为：缺 `projects/omo` / `projects/ecos`（干净检出、claim 快速路径，或
    只对齐了 gitlink 的空目录）时, 下面那几行模块级 `from omo.workflow import ...`
    直接抛 ModuleNotFoundError —— 门禁里 8 个 `agent-workflow-*` check 于是输出
    **空 stdout + traceback**, 既不可读也不可归类（`tests/test_agent_workflow.py`
    两处守卫的 docstring 记的就是这个现象：「与真回归同形」）。
    判据取**包目录**而不是 `src/` 本身：半初始化的子模块（有目录、无内容）同样
    要报，否则等于漏掉最常见的形态。

    退出码取 `PREREQ_ABSENT_EXIT` (78) 而非 2: 见该常量上方的说明。
    """
    path = WORKSPACE / rel
    if not (path / package).is_dir():
        sys.stderr.write(
            f"bin/agent-workflow.py: {rel} 未检出（{missing}）—— "
            f"先 `git submodule update --init {rel.rsplit('/src', 1)[0]}`\n"
        )
        raise SystemExit(PREREQ_ABSENT_EXIT)
    return path


def _optional_pkg_src(rel: str, package: str) -> Path | None:
    """**可选**子模块 src：缺席就不挂路径, 保持旧行为（不在这里报）。

    `projects/ecos` 不是模块级 import 的前提 —— CI 的 interface-check 树正是
    「有 omo、无 ecos」，一视同仁会让 `status` 这类命令无故 exit 2（实测把
    tests/test_agent_workflow.py::test_worktree_status_and_closeout_read_through_canonical_anchor
    弄红）。
    """
    path = WORKSPACE / rel
    return path if (path / package).is_dir() else None


sys.path.insert(0, str(_require_pkg_src("projects/omo/src", "omo", "缺 omo 内核包")))
_ecos_src = _optional_pkg_src("projects/ecos/src", "ecos")
if _ecos_src is not None:
    sys.path.insert(0, str(_ecos_src))

from omo.workflow import (
    WORKSPACE,  # noqa: F811
    WorkflowError,
    load_registry,
    main,
)
from omo.workflow import cli as _wf_cli
from omo.workflow import diagnostics as _wf_diag
from omo.workflow import info as _wf_info
from omo.workflow import lifecycle as _wf_life

_PLAN_DIR = WORKSPACE / "bin" / "plan"
if str(_PLAN_DIR) not in sys.path:
    sys.path.insert(0, str(_PLAN_DIR))
import chain_bind

_ORIG_BOOTSTRAP = _wf_info.bootstrap_report
_ORIG_PRINT_BOOTSTRAP = _wf_info.print_bootstrap_report
_ORIG_STATUS = _wf_diag.build_status_report
_ORIG_PRINT_STATUS = _wf_diag.print_status_report
_ORIG_MAIN = main

_BET_LEDGER_MODULE: ModuleType | None = None
_PROJECTION_MODULE: ModuleType | None = None
_CAPABILITY_SYNC_MODULE: ModuleType | None = None


def _load_bet_ledger_module() -> ModuleType:
    """Load the existing ledger contract without creating another authority."""
    global _BET_LEDGER_MODULE
    if _BET_LEDGER_MODULE is not None:
        return _BET_LEDGER_MODULE
    path = WORKSPACE / "bin/plan/bet-ledger.py"
    spec = importlib.util.spec_from_file_location("_agent_workflow_bet_ledger", path)
    if spec is None or spec.loader is None:
        raise WorkflowError(f"SPEC_BINDING_UNAVAILABLE: cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    _BET_LEDGER_MODULE = module
    return module


def _load_projection_module() -> ModuleType:
    """Load the optional projection writer only for its explicit CLI commands."""
    global _PROJECTION_MODULE
    if _PROJECTION_MODULE is not None:
        return _PROJECTION_MODULE
    path = WORKSPACE / "lib/agent_workflow_projection.py"
    spec = importlib.util.spec_from_file_location("_agent_workflow_projection", path)
    if spec is None or spec.loader is None:
        raise WorkflowError(f"WORKFLOW_PROJECTION_UNAVAILABLE: cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    _PROJECTION_MODULE = module
    return module


def _load_capability_sync_module() -> ModuleType:
    """Load the existing read-only capability resolver/inspector boundary."""
    global _CAPABILITY_SYNC_MODULE
    if _CAPABILITY_SYNC_MODULE is not None:
        return _CAPABILITY_SYNC_MODULE
    path = WORKSPACE / "bin/capability-sync.py"
    spec = importlib.util.spec_from_file_location("_agent_workflow_capability_sync", path)
    if spec is None or spec.loader is None:
        raise WorkflowError("CAPABILITY_PREFLIGHT_INSPECTOR_UNAVAILABLE")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as exc:  # noqa: BLE001 - a missing mandatory inspector fails closed.
        sys.modules.pop(spec.name, None)
        raise WorkflowError("CAPABILITY_PREFLIGHT_INSPECTOR_UNAVAILABLE") from exc
    _CAPABILITY_SYNC_MODULE = module
    return module


def _prepare_bet_execution(
    bet_id: str,
    *,
    workspace: Path = WORKSPACE,
    require_startable: bool = True,
) -> dict[str, Any]:
    ledger_contract = _load_bet_ledger_module()
    try:
        return ledger_contract.prepare_bet_execution(
            bet_id,
            workspace=workspace,
            require_startable=require_startable,
        )
    except ledger_contract.SpecBindingContractError as exc:
        raise WorkflowError(str(exc)) from exc


def _validate_packet_run(
    payload: dict[str, Any],
    claimed_paths: list[str],
    *,
    claimed_surfaces: list[str] | None = None,
    workspace: Path = WORKSPACE,
) -> None:
    ledger_contract = _load_bet_ledger_module()
    try:
        ledger_contract.validate_work_packet_run(
            payload,
            claimed_paths,
            claimed_surfaces=claimed_surfaces,
            workspace=workspace,
        )
    except ledger_contract.SpecBindingContractError as exc:
        raise WorkflowError(str(exc)) from exc


def _delivery_claims_root() -> Path:
    """T10-139: 共享认领根锚点 (与 bet-ledger.py 同源逻辑).

    `.omo/` gitignored → worktree 本地互相不可见 → 广播必须落共享物理位置.
    git-common-dir 恒指向主仓 .git; 其父目录即主 checkout. 任何一侧解析
    失败时回退各自 WS (宽容, 不因防御层故障阻断主流程).
    """
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=WORKSPACE,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        common = Path(out)
        if not common.is_absolute():
            common = WORKSPACE / common
        root = common.resolve().parent
        # 主 checkout 判定: 恒存在 .git 目录 (worktree 的 .git 是文件不是目录)
        if (root / ".git").is_dir():
            return root
        return WORKSPACE
    except (OSError, subprocess.CalledProcessError):
        return WORKSPACE


def _claim_interlock_guard(bet_id: str, argv: list[str]) -> str | None:
    """T10-139: 双认领拦截 — 他人持有 claim 广播时 fail closed.

    返回 None = 放行; str = 拒绝原因. actor 解析: --actor → $USER →
    governance-agent. 无广播 = 放行 (不强制先 claim, 兼容存量);
    持有者本人放行; 损坏文件宽容放行 (写入侧 fail closed, 读取侧宽容).
    """
    actor = _claim_interlock_actor(argv)
    claim_path = (
        _delivery_claims_root() / ".omo/_delivery/bet-claims" / f"{bet_id}.json"
    )
    if not claim_path.is_file():
        return None
    try:
        claim = json.loads(claim_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    holder = claim.get("actor")
    if not holder or holder == actor:
        return None
    return (
        f"BET_CLAIM_HELD: {bet_id} 已被 {holder} 认领 "
        f"(claimed_at {claim.get('claimed_at', '?')}) — 同号竞速防护 (T10-139)"
    )


def _claim_interlock_actor(argv: list[str]) -> str:
    """T10-139: start 拦截用的 actor 解析 (--actor → $USER → governance-agent)."""
    return _flag(argv, "--actor") or os.environ.get("USER") or "governance-agent"


def _clone_identity_for_preflight(workspace: Path) -> dict[str, str]:
    git_entry = workspace / ".git"
    if git_entry.is_file():
        try:
            content = git_entry.read_text(encoding="utf-8").strip()
            if content.startswith("gitdir:"):
                git_dir = Path(content[7:].strip())
                if not git_dir.is_absolute():
                    git_dir = (workspace / git_dir).resolve()
            else:
                git_dir = git_entry
        except OSError:
            git_dir = git_entry
    else:
        git_dir = git_entry
    identity_path = git_dir / "agent-clone-identity.json"
    try:
        identity = json.loads(identity_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WorkflowError("CAPABILITY_PREFLIGHT_CLONE_IDENTITY_REQUIRED") from exc
    actor_id = identity.get("actor_id") if isinstance(identity, dict) else None
    delivery_attempt_id = identity.get("delivery_attempt_id") if isinstance(identity, dict) else None
    valid_id = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
    expected_branch = (
        f"agent/{actor_id}--{delivery_attempt_id}"
        if isinstance(actor_id, str) and isinstance(delivery_attempt_id, str)
        else ""
    )
    try:
        live_head = (identity_path.parent / "HEAD").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        live_head = ""
    if (
        not isinstance(identity, dict)
        or identity.get("schema") != "agent-clone-identity/v2"
        or identity.get("ready") is not True
        or not isinstance(actor_id, str)
        or valid_id.fullmatch(actor_id) is None
        or identity.get("agent_id") != actor_id
        or not isinstance(delivery_attempt_id, str)
        or valid_id.fullmatch(delivery_attempt_id) is None
        or identity.get("canonical_root") != str(workspace.resolve())
        or identity.get("working_branch") != expected_branch
        or live_head != f"ref: refs/heads/{expected_branch}"
    ):
        raise WorkflowError("CAPABILITY_PREFLIGHT_CLONE_IDENTITY_INVALID")
    return {
        "actor_id": actor_id,
        "delivery_attempt_id": delivery_attempt_id,
    }


def _capability_preflight(
    delivery_identity: dict[str, Any],
    run_id: str,
    *,
    workspace: Path = WORKSPACE,
    expected_preflight: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve and statically inspect each exact requirement without execution."""
    packet = delivery_identity.get("work_packet")
    requirements = packet.get("capability_requirements") if isinstance(packet, dict) else None
    digest = delivery_identity.get("capability_requirements_digest")
    if not isinstance(packet, dict) or not isinstance(requirements, list) or not isinstance(digest, str):
        raise WorkflowError("CAPABILITY_PREFLIGHT_REQUIREMENTS_INVALID")
    expected_digest = _load_bet_ledger_module().capability_requirements_digest(requirements)
    if digest != expected_digest:
        raise WorkflowError("CAPABILITY_PREFLIGHT_REQUIREMENTS_DIGEST_MISMATCH")

    clone = _clone_identity_for_preflight(workspace)
    binding = {
        "correlation_id": run_id,
        "workflow_run_id": run_id,
        "packet_id": packet.get("packet_id"),
        "packet_hash": delivery_identity.get("work_packet_hash"),
        "assignment_id": f"preflight:{run_id}:assignment",
        "dispatch_id": f"preflight:{run_id}:dispatch",
        "actor_id": clone["actor_id"],
        "delivery_attempt_id": clone["delivery_attempt_id"],
    }
    registry_path = workspace / "docs/generated/capability-registry.yaml"
    registry: dict[str, Any] | None = None
    registry_content: bytes | None = None

    def inspect_with_binding(inspection_binding: dict[str, Any]) -> list[dict[str, str]]:
        nonlocal registry, registry_content
        if not requirements:
            return []
        capability_sync = _load_capability_sync_module()
        inspected_rows: list[dict[str, str]] = []
        for requirement in requirements:
            if not isinstance(requirement, dict):
                raise WorkflowError("CAPABILITY_PREFLIGHT_REQUIREMENTS_INVALID")
            capability_id = requirement.get("capability_id")
            if not isinstance(capability_id, str) or ":" not in capability_id:
                raise WorkflowError("CAPABILITY_PREFLIGHT_REQUIREMENTS_INVALID")
            prefix = capability_id.split(":", 1)[0]
            try:
                if prefix in {"skill", "workflow"}:
                    receipt = capability_sync.inspect_native_capability(
                        root=workspace,
                        capability_id=capability_id,
                        registry={},
                        registry_content=b"",
                        binding=inspection_binding,
                    )
                else:
                    if registry is None or registry_content is None:
                        before = registry_path.stat()
                        registry_content = registry_path.read_bytes()
                        registry = capability_sync.load_registry(registry_path)
                        after = registry_path.stat()
                        if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
                            after.st_dev,
                            after.st_ino,
                            after.st_size,
                            after.st_mtime_ns,
                        ) or len(registry_content) != before.st_size:
                            raise WorkflowError("CAPABILITY_PREFLIGHT_SOURCE_REJECTED")
                    resolution = capability_sync.resolve_capability(registry, capability_id=capability_id)
                    if resolution.status != "resolved":
                        raise WorkflowError("CAPABILITY_PREFLIGHT_SOURCE_MISSING")
                    resolution_receipt = capability_sync.build_resolution_receipt(
                        resolution,
                        registry_content,
                        {"capability_id": capability_id},
                        binding=inspection_binding,
                        projection_metadata=registry,
                    )
                    receipt = capability_sync.inspect_native_capability(
                        root=workspace,
                        capability_id=capability_id,
                        registry=registry,
                        registry_content=registry_content,
                        resolution_receipt=resolution_receipt,
                    )
            except WorkflowError:
                raise
            except Exception as exc:  # noqa: BLE001 - source proof must fail closed.
                raise WorkflowError("CAPABILITY_PREFLIGHT_SOURCE_REJECTED") from exc
            if not isinstance(receipt, dict) or receipt.get("status") != "inspected":
                raise WorkflowError("CAPABILITY_PREFLIGHT_SOURCE_REJECTED")
            source_digest = receipt.get("source_digest")
            receipt_digest = receipt.get("receipt_digest")
            if (
                not isinstance(source_digest, str)
                or not source_digest.startswith("sha256:")
                or not isinstance(receipt_digest, str)
                or not receipt_digest.startswith("sha256:")
            ):
                raise WorkflowError("CAPABILITY_PREFLIGHT_SOURCE_REJECTED")
            inspected_rows.append(
                {
                    "capability_id": capability_id,
                    "source_digest": source_digest,
                    "receipt_digest": receipt_digest,
                }
            )
        return inspected_rows

    if expected_preflight is not None:
        if expected_preflight.get("requirements_digest") != digest:
            raise WorkflowError("CAPABILITY_PREFLIGHT_SOURCE_DRIFT")
        previous_binding = expected_preflight.get("binding")
        if not isinstance(previous_binding, dict) or any(
            previous_binding.get(field) != binding[field]
            for field in binding
            if field != "packet_hash"
        ):
            raise WorkflowError("CAPABILITY_PREFLIGHT_SOURCE_DRIFT")
        comparable = inspect_with_binding(previous_binding)
        previous = expected_preflight.get("receipts")
        if not isinstance(previous, list) or previous != comparable:
            raise WorkflowError("CAPABILITY_PREFLIGHT_SOURCE_DRIFT")
        inspected = comparable if previous_binding == binding else inspect_with_binding(binding)
    else:
        inspected = inspect_with_binding(binding)

    return {
        "requirements_digest": digest,
        "binding": binding,
        "receipts": inspected,
        "invoked": False,
        "value_indicator_policy": False,
    }


def _flag(argv: list[str], name: str) -> str:
    prefix = name + "="
    for index, item in enumerate(argv):
        if item == name and index + 1 < len(argv) and not argv[index + 1].startswith("-"):
            return argv[index + 1]
        if item.startswith(prefix):
            return item[len(prefix) :]
    return ""


def _find_command(argv: list[str]) -> tuple[str, int]:
    known = {
        "bootstrap",
        "context",
        "status",
        "start",
        "closeout",
        "close",
        "claim",
        "verify",
        "spawn",
        "handoff",
        "resume",
        "show-run",
        "observe",
        "compliance",
        "doctor",
        "suggest",
        "show",
        "run",
        "list",
        "agents",
        "integrations",
        "adapters",
        "trace",
        "lint",
        "refresh-packet",
        "projection-sync",
        "projection-check",
        "preflight-recovery",
        "recover-unclaimed-run",
    }
    index = 0
    while index < len(argv):
        token = argv[index]
        if token in known:
            return token, index
        if token.startswith("--") and index + 1 < len(argv) and not argv[index + 1].startswith("-"):
            index += 2
            continue
        index += 1
    return "", -1


def _positional_after(argv: list[str], cmd_index: int) -> str:
    index = cmd_index + 1
    while index < len(argv):
        token = argv[index]
        if token.startswith("--"):
            if index + 1 < len(argv) and not argv[index + 1].startswith("-"):
                index += 2
                continue
            index += 1
            continue
        return token
    return ""


def _claimed_scope(payload: dict[str, Any]) -> tuple[list[str], list[str]]:
    paths: list[str] = []
    surfaces: list[str] = []
    claims = payload.get("claims") or []
    if not isinstance(claims, list):
        raise WorkflowError("WORK_PACKET_REFRESH_CLAIMS_INVALID: claims must be a list")
    for claim in claims:
        if not isinstance(claim, dict):
            raise WorkflowError("WORK_PACKET_REFRESH_CLAIMS_INVALID: claim must be an object")
        for field, target in (("paths", paths), ("surfaces", surfaces)):
            values = claim.get(field) or []
            if not isinstance(values, list) or any(
                not isinstance(item, str) or not item.strip() for item in values
            ):
                raise WorkflowError(
                    f"WORK_PACKET_REFRESH_CLAIMS_INVALID: claim {field} must be a list of paths"
                )
            target.extend(values)
    return sorted(set(paths)), sorted(set(surfaces))


def _repo_ref_path(ref: str, *, label: str) -> str:
    if not ref.startswith("repo://"):
        raise WorkflowError(f"WORK_PACKET_REFRESH_SOURCE_INVALID: {label} must use repo://")
    path = ref.removeprefix("repo://").split("#", 1)[0].strip("/")
    if not path or path.startswith("../") or "/../" in path:
        raise WorkflowError(f"WORK_PACKET_REFRESH_SOURCE_INVALID: unsafe {label} path")
    return path


def _assert_packet_sources_at_ref(
    workspace: Path,
    prepared: dict[str, Any],
    *,
    authoritative_ref: str,
) -> None:
    source_paths = {
        "ledger": "docs/plans/3y-bet-ledger.yaml",
        "spec": _repo_ref_path(prepared["spec_binding"]["spec_ref"], label="spec_ref"),
        "instruction": _repo_ref_path(
            prepared["instruction_binding"]["instruction_ref"],
            label="instruction_ref",
        ),
    }
    for label, relative in source_paths.items():
        candidate = workspace / relative
        try:
            working_bytes = candidate.read_bytes()
        except OSError as exc:
            raise WorkflowError(f"WORK_PACKET_REFRESH_SOURCE_UNREADABLE: {label}: {exc}") from exc
        try:
            probe = subprocess.run(
                ["git", "-C", str(workspace), "show", f"{authoritative_ref}:{relative}"],
                capture_output=True,
                check=False,
            )
        except OSError as exc:
            raise WorkflowError(f"WORK_PACKET_REFRESH_SOURCE_UNPROVABLE: {label}: {exc}") from exc
        if probe.returncode != 0:
            raise WorkflowError(
                f"WORK_PACKET_REFRESH_SOURCE_UNPROVABLE: {label} is unavailable at {authoritative_ref}"
            )
        if probe.stdout != working_bytes:
            raise WorkflowError(
                f"WORK_PACKET_REFRESH_SOURCE_UNMERGED: {label} differs from {authoritative_ref}"
            )


def _resolve_authoritative_revision(workspace: Path, ref: str) -> str:
    try:
        probe = subprocess.run(
            ["git", "-C", str(workspace), "rev-parse", "--verify", f"{ref}^{{commit}}"],
            capture_output=True,
            check=False,
            text=True,
        )
    except OSError as exc:
        raise WorkflowError(f"WORK_PACKET_REFRESH_SOURCE_UNPROVABLE: ref {ref}: {exc}") from exc
    revision = probe.stdout.strip()
    if probe.returncode != 0 or len(revision) not in {40, 64} or any(
        character not in "0123456789abcdefABCDEF" for character in revision
    ):
        raise WorkflowError(f"WORK_PACKET_REFRESH_SOURCE_UNPROVABLE: ref {ref}")
    return revision.lower()


def _restore_run_bytes(path: Path, original: bytes) -> None:
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=path.parent,
            prefix=f".{path.name}.refresh-rollback-",
            delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            handle.write(original)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
        temporary_path = None
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def _refresh_packet_run(
    registry: dict[str, Any],
    run_id: str,
    *,
    workspace: Path = WORKSPACE,
    authoritative_ref: str | None = "origin/main",
) -> dict[str, Any]:
    """Refresh only the WorkPacket projection of an active, identity-stable run."""
    if not run_id:
        raise WorkflowError("WORK_PACKET_REFRESH_RUN_REQUIRED: missing run_id")
    authoritative_revision = (
        _resolve_authoritative_revision(workspace, authoritative_ref)
        if authoritative_ref is not None
        else None
    )
    with _wf_life.run_update_lock(registry, run_id):
        path, payload = _wf_life.read_run(registry, run_id)
        original_bytes = path.read_bytes()
        if payload.get("status") != "active":
            raise WorkflowError(f"WORK_PACKET_REFRESH_INACTIVE: {run_id}")
        bet_id = str(payload.get("bet_id") or "")
        if not bet_id:
            raise WorkflowError("WORK_PACKET_REFRESH_UNBOUND: run has no bet_id")

        prepared = _prepare_bet_execution(
            bet_id,
            workspace=workspace,
            require_startable=False,
        )
        if authoritative_revision is not None:
            _assert_packet_sources_at_ref(
                workspace,
                prepared,
                authoritative_ref=authoritative_revision,
            )
        if payload.get("spec_binding") != prepared["spec_binding"]:
            raise WorkflowError("WORK_PACKET_REFRESH_SPEC_DRIFT: accepted Spec binding changed")
        if payload.get("instruction_binding") != prepared["instruction_binding"]:
            raise WorkflowError("WORK_PACKET_REFRESH_INSTRUCTION_DRIFT: instruction binding changed")

        candidate = dict(payload)
        candidate["work_packet"] = prepared["work_packet"]
        candidate["work_packet_hash"] = prepared["work_packet_hash"]
        payload_has_capabilities = "capability_requirements_digest" in payload
        prepared_has_capabilities = "capability_requirements_digest" in prepared
        if payload_has_capabilities != prepared_has_capabilities:
            raise WorkflowError("CAPABILITY_PREFLIGHT_SOURCE_DRIFT")
        refreshed_preflight = None
        if prepared_has_capabilities:
            refreshed_preflight = _capability_preflight(
                prepared,
                run_id,
                workspace=workspace,
                expected_preflight=payload.get("capability_preflight"),
            )
            candidate["capability_requirements_digest"] = prepared["capability_requirements_digest"]
            candidate["capability_preflight"] = refreshed_preflight
        claimed_paths, claimed_surfaces = _claimed_scope(payload)
        _validate_packet_run(
            candidate,
            claimed_paths,
            claimed_surfaces=claimed_surfaces,
            workspace=workspace,
        )

        # Rebuild once more before mutation so a concurrent ledger/spec edit
        # cannot silently bind a mixed-source packet.
        confirmed = _prepare_bet_execution(
            bet_id,
            workspace=workspace,
            require_startable=False,
        )
        if confirmed != prepared:
            raise WorkflowError("WORK_PACKET_REFRESH_SOURCE_RACED: packet sources changed during refresh")
        if authoritative_revision is not None:
            _assert_packet_sources_at_ref(
                workspace,
                confirmed,
                authoritative_ref=authoritative_revision,
            )
        if prepared_has_capabilities:
            confirmed_preflight = _capability_preflight(
                confirmed,
                run_id,
                workspace=workspace,
                expected_preflight=payload.get("capability_preflight"),
            )
            if confirmed_preflight != refreshed_preflight:
                raise WorkflowError("WORK_PACKET_REFRESH_SOURCE_RACED: capability source changed during refresh")

        old_hash = str(payload.get("work_packet_hash") or "")
        payload["work_packet"] = prepared["work_packet"]
        payload["work_packet_hash"] = prepared["work_packet_hash"]
        if prepared_has_capabilities:
            payload["capability_requirements_digest"] = prepared["capability_requirements_digest"]
            payload["capability_preflight"] = refreshed_preflight
        _wf_life.write_run(path, payload)
        try:
            _wf_life.append_ledger_event(
                registry,
                {
                    "event": "agent_workflow_packet_refreshed",
                    "run_id": run_id,
                    "bet_id": bet_id,
                    "old_work_packet_hash": old_hash,
                    "work_packet_hash": prepared["work_packet_hash"],
                    "authoritative_revision": authoritative_revision,
                },
            )
        except OSError as exc:
            try:
                _restore_run_bytes(path, original_bytes)
            except OSError as rollback_exc:
                raise WorkflowError(
                    "WORK_PACKET_REFRESH_AUDIT_AND_ROLLBACK_FAILED: "
                    f"audit={exc}; rollback={rollback_exc}"
                ) from rollback_exc
            raise WorkflowError(f"WORK_PACKET_REFRESH_AUDIT_FAILED: {exc}") from exc

        return {
            "ok": True,
            "reason": "work_packet_refreshed",
            "run_id": run_id,
            "bet_id": bet_id,
            "old_work_packet_hash": old_hash,
            "work_packet_hash": prepared["work_packet_hash"],
            "authoritative_revision": authoritative_revision,
            "claimed_paths": claimed_paths,
            "claimed_surfaces": claimed_surfaces,
        }


def _bootstrap_with_chain(registry, include_health, include_agcp_drift=True):
    report = _ORIG_BOOTSTRAP(registry, include_health, include_agcp_drift)
    return chain_bind.inject_perception(report, WORKSPACE)


def _print_bootstrap_with_chain(report, as_json):
    if not as_json:
        chain = report.get("chain") or chain_bind.perception_fields(WORKSPACE)
        chain_bind.print_perception(chain)
    return _ORIG_PRINT_BOOTSTRAP(report, as_json)


def _status_with_chain(registry, include_health, include_agcp_drift=True):
    report = _ORIG_STATUS(registry, include_health, include_agcp_drift)
    return chain_bind.inject_perception(report, WORKSPACE)


def _print_status_with_chain(report, as_json):
    if not as_json:
        chain = report.get("chain") or chain_bind.perception_fields(WORKSPACE)
        chain_bind.print_perception(chain)
    return _ORIG_PRINT_STATUS(report, as_json)


def _install_patches() -> None:
    _wf_info.bootstrap_report = _bootstrap_with_chain
    _wf_cli.bootstrap_report = _bootstrap_with_chain
    _wf_info.print_bootstrap_report = _print_bootstrap_with_chain
    _wf_cli.print_bootstrap_report = _print_bootstrap_with_chain
    _wf_diag.build_status_report = _status_with_chain
    _wf_cli.build_status_report = _status_with_chain
    _wf_diag.print_status_report = _print_status_with_chain
    _wf_cli.print_status_report = _print_status_with_chain


def wrapped_main(argv: list[str] | None = None) -> int:
    """Root wrapper: require --bet, persist bet_id, halt unbound ok-closeout."""
    argv = list(sys.argv[1:] if argv is None else argv)
    _install_patches()
    command, cmd_at = _find_command(argv)
    if command in {"preflight-recovery", "recover-unclaimed-run"}:
        if "--help" in argv or "-h" in argv:
            if command == "preflight-recovery":
                print("usage: agent-workflow.py preflight-recovery RUN_ID [--registry PATH] [--json]")
            else:
                print(
                    "usage: agent-workflow.py recover-unclaimed-run RUN_ID"
                    " --preflight-digest sha256:... --confirm-by-principal DECISION_ID"
                    " [--registry PATH] [--json]"
                )
            return 0
        run_id = _positional_after(argv, cmd_at)
        registry_arg = _flag(argv, "--registry")
        try:
            registry = load_registry(Path(registry_arg)) if registry_arg else load_registry()
            if command == "preflight-recovery":
                result = _wf_life.preflight_recovery(registry, run_id)
            else:
                result = _wf_life.recover_unclaimed_run(
                    registry,
                    run_id,
                    preflight_digest=_flag(argv, "--preflight-digest") or "",
                    confirm_by_principal=_flag(argv, "--confirm-by-principal") or "",
                )
        except WorkflowError as exc:
            print(f"agent-workflow: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    start_preflight = None
    if command in {"projection-sync", "projection-check"}:
        if "--help" in argv or "-h" in argv:
            print(
                f"usage: agent-workflow.py {command} "
                "[--registry DIRECTORY] [--projection FILE] [--json]"
            )
            return 0
        registry_arg = _flag(argv, "--registry")
        projection_arg = _flag(argv, "--projection")
        registry_path = Path(registry_arg) if registry_arg else WORKSPACE / ".omo/_truth/registry/agent-workflows"
        projection_path = (
            Path(projection_arg)
            if projection_arg
            else WORKSPACE / ".omo/_truth/registry/agent-workflows.yaml"
        )
        try:
            projection_module = _load_projection_module()
        except WorkflowError as exc:
            print(f"agent-workflow: {exc}", file=sys.stderr)
            return 1
        try:
            registry, registry_digest = projection_module.load_registry_snapshot(
                load_registry,
                registry_path,
            )
            operation = (
                projection_module.sync_projection
                if command == "projection-sync"
                else projection_module.check_projection
            )
            result = operation(
                registry,
                registry_path,
                projection_path,
                source_digest_bound=registry_digest,
            )
        except (projection_module.ProjectionError, WorkflowError) as exc:
            print(f"agent-workflow: {exc}", file=sys.stderr)
            return 1
        if "--json" in argv:
            print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        else:
            print(f"{result['reason']}: {result['source_digest']}")
        return 0
    if command == "refresh-packet":
        if "--help" in argv or "-h" in argv:
            print("usage: agent-workflow.py refresh-packet RUN_ID [--registry PATH] [--json]")
            return 0
        run_id = _positional_after(argv, cmd_at)
        registry_arg = _flag(argv, "--registry")
        try:
            registry = load_registry(Path(registry_arg)) if registry_arg else load_registry()
            result = _refresh_packet_run(
                registry,
                run_id,
                workspace=_wf_life.registry_workspace_root(registry),
            )
        except WorkflowError as exc:
            print(f"agent-workflow: {exc}", file=sys.stderr)
            return 1
        if "--json" in argv:
            print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        else:
            print(
                f"refreshed {run_id}: {result['old_work_packet_hash']} -> "
                f"{result['work_packet_hash']}"
            )
        return 0
    if command == "start":
        workflow_id = _positional_after(argv, cmd_at)
        bet_id = _flag(argv, "--bet")
        parent_run_id = _flag(argv, "--parent-run")
        if parent_run_id:
            try:
                registry_arg = _flag(argv, "--registry")
                registry = load_registry(Path(registry_arg)) if registry_arg else load_registry()
                bet_id, _identity, _parent_agent = _wf_life.resolve_parent_delivery_identity(
                    registry,
                    parent_run_id,
                    bet_id,
                )
            except WorkflowError as exc:
                print(f"agent-workflow: {exc}", file=sys.stderr)
                return 1
        if "--help" in argv or "-h" in argv:
            pass  # help 请求优先于 BET 门控 — 门控先拦会让用户无法发现 start 参数契约 (2026-09-24 链路E卡点)
        else:
            verdict = chain_bind.start_requires_bet(workflow_id, bet_id)
            if not verdict.ok:
                print(
                    f"agent-workflow: requirement-iteration start requires --bet <BET-ID> ({', '.join(verdict.reasons)})",
                    file=sys.stderr,
                )
                print(
                    f"  exempt: observer-audit, governance-evolve workflows (when the ledger carries a governance bet),"
                    f" or {chain_bind.GATE_ENV}=0 recorded waiver",
                    file=sys.stderr,
                )
                return 1
        if bet_id:
            # T10-139 双认领拦截: 他人持有 claim 广播 → 拒绝 start (fail closed)
            try:
                _guard_msg = _claim_interlock_guard(bet_id, argv)
                if _guard_msg is not None:
                    print(f"agent-workflow: {_guard_msg}", file=sys.stderr)
                    print(
                        "  协调: bet-ledger.py claim-bet <BET-ID> --force (显式接管) "
                        "或等 claim-gc TTL (7d) 过期",
                        file=sys.stderr,
                    )
                    return 1
            except Exception as _gexc:  # noqa: BLE001 — guard 故障不应阻断 start
                print(f"agent-workflow: [claim-guard] 跳过 ({_gexc})", file=sys.stderr)
            try:
                prepared = _prepare_bet_execution(bet_id)
                if not parent_run_id and "capability_requirements_digest" in prepared:
                    def root_start_preflight(run_id: str, _identity: dict[str, Any]) -> dict[str, Any]:
                        return _capability_preflight(prepared, run_id, workspace=WORKSPACE)

                    start_preflight = root_start_preflight
            except WorkflowError as exc:
                print(f"agent-workflow: {exc}", file=sys.stderr)
                return 1

        # Optimization 4: Edge-First Triage via AetherForge
        objective = _flag(argv, "--objective")
        # 守卫是承重的: `cwd` 是 projects/omlxc, 而该子模块的依赖树含 torch>=2.5 +
        # sentence-transformers + flagembedding (数 GB)。CI 递归检出后 `uv run omlxc`
        # 会**就地 sync 这棵树** —— 实测把 tests/test_agent_workflow.py 的 start 用例
        # 拖到 pytest 的 300s 上限 (栈停在 subprocess.communicate), 整条 interface-check
        # 红。本机常是该子模块的空目录, 于是 `uv run omlxc` 直接失败降级, 本地复现不出。
        # 判据取「本机是否装了 omlxc 引擎」: 没装就没有可分诊的引擎, 跳过; 装了才尝试,
        # 并给有界 timeout 兜底 (超时走下面的 except 降级, 成功路径不变)。
        if objective and shutil.which("omlxc"):
            print("\n[Edge-First] 🧠 正在通过本地 AetherForge (omlxc) 评估意图复杂度与预热上下文...", file=sys.stderr)
            try:
                triage_res = subprocess.run(
                    ["uv", "run", "omlxc", "fabric", "triage", objective],
                    cwd=str(WORKSPACE / "projects" / "omlxc"),
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
                if triage_res.returncode == 0:
                    print(triage_res.stdout, file=sys.stderr)
                else:
                    print(f"  [WARN] 本地分诊引擎未就绪，降级到标准流程。({triage_res.stderr.strip()})", file=sys.stderr)
            except Exception as e:
                print(f"  [WARN] Triage skipped: {e}", file=sys.stderr)

    elif command == "closeout":
        run_id = _positional_after(argv, cmd_at)
        status = _flag(argv, "--status") or "ok"
        if run_id and status == "ok":
            try:
                _path, payload = _wf_life.read_run(load_registry(), run_id)
            except Exception:
                payload = None
            if isinstance(payload, dict):
                verdict = chain_bind.evaluate_closeout(payload, WORKSPACE, status=status)
                if not verdict.ok:
                    print(
                        f"agent-workflow: closeout blocked by vision→retro chain ({', '.join(verdict.reasons)})",
                        file=sys.stderr,
                    )
                    print(
                        "  bind: start --bet, Plan north-star pointer, retro file",
                        file=sys.stderr,
                    )
                    return 1
    try:
        previous = sys.argv
        sys.argv = [sys.argv[0], *argv]
        rc = int(_ORIG_MAIN(start_preflight=start_preflight) or 0)
        # BET-Y2Q4-SH-5: bridge closeout → scene-outcome-recorder for north-star pipeline.
        # Only fires when (a) closeout succeeded, (b) run_id resolvable, (c) --status ok.
        if rc == 0 and command == "closeout" and status == "ok" and run_id:
            try:
                _bridge_closeout_to_scene(run_id)
            except Exception as exc:  # noqa: BLE001 — bridge is best-effort.
                print(f"  [WARN] SH-5 episode bridge skipped: {exc}", file=sys.stderr)
        return rc
    finally:
        sys.argv = previous


def _scene_card_from_map(scene_map: object, workflow_id: str) -> tuple[str, str]:
    """Resolve ``workflow_id`` to a scene card path per workflow-scene-map/v1.

    Returns ``(path, notice)``; an empty path means unresolved.  ``notice``
    accompanies every unresolved case and every fallback hit so neither can go
    silent.

    The bridge used to read ``map:`` only, which dropped the declared rule-3
    fallback and lost an episode for every workflow absent from the map
    (BET-Y2Q4-SH-5.3).  The fallback is deliberately no looser than the direct
    lookup — a missing card it resolves to is still unresolved.
    """
    mapping: object = {}
    default_card = ""
    fallback = ""
    if isinstance(scene_map, dict):
        mapping = scene_map.get("map")
        default_card = str(scene_map.get("default") or "").strip()
        fallback = str(scene_map.get("fallback_resolution") or "").strip()
    direct = str(mapping.get(workflow_id) or "").strip() if isinstance(mapping, dict) else ""
    if direct:
        return direct, ""
    if fallback == "default" and default_card:
        return default_card, (
            f"workflow_id '{workflow_id}' is not in scene map 'map:' section; "
            f"resolved through 'fallback_resolution: default'"
        )
    return "", (
        f"workflow_id '{workflow_id}' is not in scene map 'map:' section and no usable "
        f"'fallback_resolution: default' (default: {'empty' if not default_card else default_card})"
    )


def _bridge_closeout_to_scene(run_id: str) -> None:
    """Bridge agent-workflow closeout → scene-outcome-recorder (BET-Y2Q4-SH-5).

    Resolves the workflow id from the run payload, looks up the matching
    scene card via ``bin/ssot/workflow-scene-map.yaml``, and invokes the
    recorder in a subprocess so ledger write failures never block closeout.

    Every bail-out names its reason on stderr (BET-Y2Q4-SH-5.2) — a run that
    produced no episode must stay distinguishable from one whose episode
    landed, which is how SH-5 could read healthy while emitting nothing.
    """
    import json as _json
    import shutil as _shutil
    import subprocess as _subprocess

    def _bail(reason: str) -> None:
        print(f"  [WARN] SH-5 bridge emitted no episode: {reason} (run={run_id})",
              file=sys.stderr)

    try:
        from omo.workflow import lifecycle as _lifecycle
        from omo.workflow import load_registry as _load_registry
    except Exception as exc:
        _bail(f"import failed: {exc}")
        return

    workspace_root = WORKSPACE
    try:
        _path, payload = _lifecycle.read_run(_load_registry(), run_id)
    except Exception as exc:
        _bail(f"run record unreadable: {exc}")
        return
    if not isinstance(payload, dict):
        _bail("run payload is not a mapping")
        return
    workflow_id = str(payload.get("workflow_id") or "").strip()
    if not workflow_id:
        _bail("run payload has no workflow_id")
        return
    map_path = workspace_root / "bin" / "ssot" / "workflow-scene-map.yaml"
    if not map_path.is_file():
        _bail(f"scene map missing: {map_path}")
        return
    try:
        import yaml as _yaml

        scene_map = _yaml.safe_load(map_path.read_text(encoding="utf-8")) or {}
    except Exception as exc:
        # A multi-document YAML stream lands here: safe_load raises ComposerError.
        _bail(f"scene map unparseable: {type(exc).__name__}: {exc}")
        return
    scene_card_rel, notice = _scene_card_from_map(scene_map, workflow_id)
    if not scene_card_rel:
        _bail(notice)
        return
    if notice:
        print(f"  [INFO] SH-5 bridge: {notice} (run={run_id})", file=sys.stderr)
    scene_card = workspace_root / scene_card_rel
    if not scene_card.is_file():
        _bail(f"scene card resolved but absent: {scene_card}")
        return
    notes = _json.dumps({
        "source": "agent-workflow closeout bridge",
        "workflow_id": workflow_id,
        "objective": str(payload.get("objective") or "")[:280],
        "bet_id": str(payload.get("context", {}).get("bet_id") or ""),
    }, ensure_ascii=False)
    cmd = [
        _shutil.which(sys.executable) or sys.executable,
        str(workspace_root / "bin" / "ssot" / "scene-outcome-recorder.py"),
        "record",
        "--scene-card", str(scene_card),
        "--run-id", run_id,
        "--adjudication", "accepted",
        "--actor", "closeout-bridge",
        "--notes", notes,
    ]
    try:
        result = _subprocess.run(cmd, cwd=str(workspace_root), capture_output=True, text=True, timeout=15)
        if result.returncode != 0:
            print(f"  [WARN] SH-5 bridge non-zero exit: rc={result.returncode}", file=sys.stderr)
    except (_subprocess.TimeoutExpired, OSError) as exc:
        print(f"  [WARN] SH-5 bridge subprocess error: {exc}", file=sys.stderr)



def _post_closeout_pitfall_hint():
    """BET-Y1Q3-T10-09 后续: closeout 后如果有 blockers 提示记录 pitfalls."""
    import sys as _sys
    argv_str = " ".join(_sys.argv)
    if "closeout" not in argv_str:
        return
    # 检查是否有 blockers 相关输出
    # 简化实现: 打印提示让 agent 自行决定是否记录
    print("\n💡 [error-knowledge] 如果本次 closeout 有 blockers/discovered 项，"
          "建议记录到知识库:\n"
          "  python3 bin/gac/error-knowledge.py record \\\n"
          "    --category <submodule|cron|gate|scoring|coordination|environment|measurement> \\\n"
          "    --title \"...\" --symptom \"...\" --solution \"...\"\n",
          file=_sys.stderr)

if __name__ == "__main__":
    _post_closeout_pitfall_hint()
    sys.exit(wrapped_main())
