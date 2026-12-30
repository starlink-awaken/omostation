#!/usr/bin/env python3
"""agent-clone.py - independent agent clone topology (BET-Y1Q1-T1-05 D1 pilot).

Python 3 stdlib-only CLI for the first production slice of the
independent-agent-clone topology.  Subcommands:

  create     --agent-id ID --source URL_OR_PATH --destination PATH
             [--revision REF] [--no-submodules]
  source-bundle --profile governance|governance-aetherforge (--pins JSON | --release-lock) --destination PATH
             (source-only; not a clone identity or worker readiness)
  manifest   --clone PATH --output PATH
  verify     --clone PATH --manifest PATH
  changeset  --clone PATH --baseline PATH --output PATH
  verify-changeset --clone PATH --baseline PATH --changeset PATH --agent-id ID
  guard      --workspace PATH [--integration-root PATH]

Exit contract: 0 = success, 1 = policy/verification failure,
2 = usage/tool/environment error.

This tool never mutates source repositories, never runs destructive git
commands (rm / reset --hard / clean / stash / force push), and never
emits objects/info/alternates.
"""

from __future__ import annotations

import argparse
import ctypes
import errno
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import warnings
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlsplit, urlunsplit

try:  # MEDIUM: pwd is POSIX-only; Windows/embedded runtimes lack it.
    import pwd
except ImportError:  # pragma: no cover - platform boundary
    pwd = None  # type: ignore[assignment]

try:  # MEDIUM: tomllib is 3.11+; older runtimes use the text-scan fallback.
    import tomllib
except ImportError:  # pragma: no cover - interpreter boundary
    tomllib = None  # type: ignore[assignment]

SCHEMA_MANIFEST = "agent-clone-manifest/v1"
SCHEMA_MANIFEST_ATTEMPT = "agent-clone-manifest/v2"
SCHEMA_CHANGESET = "cross-repo-changeset/v1"
SCHEMA_CHANGESET_CLAIMS = "cross-repo-changeset/v2"
SCHEMA_CHANGESET_ATTEMPT = "cross-repo-changeset/v3"
SCHEMA_CLAIM_SNAPSHOT = "agent-workflow-claim-snapshot/v1"
SCHEMA_IDENTITY = "agent-clone-identity/v1"
SCHEMA_IDENTITY_ATTEMPT = "agent-clone-identity/v2"
SCHEMA_READINESS = "clone-readiness/v1"
SCHEMA_READINESS_ATTEMPT = "clone-readiness/v2"
SCHEMA_SUBMODULE_PROFILE = "clone-submodule-profile/v1"
SCHEMA_PROVENANCE = "clone-provenance/v1"
SCHEMA_PROVENANCE_ATTEMPT = "clone-provenance/v2"
SCHEMA_TRANSFER = "clone-transfer/v1"
SCHEMA_GITLINK_TRANSFER_PROOF = "gitlink-transfer-proof/v1"
SCHEMA_TRANSPORT = "clone-transport/v1"
IDENTITY_FILENAME = "agent-clone-identity.json"
READINESS_FILENAME = "agent-clone-readiness.json"
PROVENANCE_FILENAME = "agent-clone-provenance.json"
CLAIMS_AUTHORITY_POLICY = ".omo/_truth/registry/swarm-coordination.yaml"


def _env_timeout_seconds(name: str, default: float) -> float:
    """Read a timeout override from the environment without ever raising."""
    try:
        value = float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


# HIGH-1: every subprocess git invocation carries an explicit timeout so a
# hung network endpoint (ls-remote/clone/fetch) or a wedged local git cannot
# block an agent worker forever.  Both budgets are parameterizable via env
# without changing call sites.
GIT_TIMEOUT_LOCAL_SECONDS = _env_timeout_seconds("AGENT_CLONE_GIT_LOCAL_TIMEOUT", 30.0)
GIT_TIMEOUT_NETWORK_SECONDS = _env_timeout_seconds("AGENT_CLONE_GIT_NETWORK_TIMEOUT", 60.0)
# 2026-09-30: 整仓克隆此前复用 GIT_TIMEOUT_NETWORK_SECONDS(60s), 而该常量的语义是
# 「一次网络操作」(ls-remote / 单 revision fetch) —— 对整仓 `git clone --no-local`
# 而言结构性不足。实测该命令 26.73s / 118MB .git / 10054 文件检出 (负载 ~120);
# 负载 250-400 时同样的命令超过 60s, 导致 onboard 在真正开工前就失败
# (2026-09-30 连续三次)。注意其中大头是 **checkout 10054 个文件** 而非对象传输,
# 因此负载敏感。300s 约为实测值的 11 倍, 且与逐子模块克隆后的单次预算同量级。
GIT_CLONE_ROOT_TIMEOUT_SECONDS = _env_timeout_seconds(
    "AGENT_CLONE_GIT_CLONE_ROOT_TIMEOUT", 300.0
)
# 2026-09-30: 逐子模块克隆(PR #4572 把整批拆成单路径以精确归因)此前仍复用
# GIT_TIMEOUT_NETWORK_SECONDS(60s), 但那不是「一次网络操作」—— 实测在**空闲**机器
# (负载 ~30) 上单个子模块就要几十秒, 因为 module 目录本身是 96-108MB 的完整历史:
#     projects/l4-kernel  96M   52.52s  <- 吃掉 60s 预算的 87.5%
#     projects/ecos      103M  47.34s
#     projects/agora     108M  25.97s
#     projects/omo             14.90s
#     projects/cockpit   6.1M  14.17s
# 最差的一个在空闲时就只剩 7.5s 余量, 负载 250+ 时必然超时 —— 2026-09-30 在负载
# 200-400 区间连续三次复现。300s 约为实测最差值的 5.7 倍, 与整仓预算同量级。
GIT_SUBMODULE_TIMEOUT_SECONDS = _env_timeout_seconds(
    "AGENT_CLONE_GIT_SUBMODULE_TIMEOUT", 300.0
)
# MEDIUM: best-effort uv reinstall per package; a stale local path wheel must
# not stall clone publication longer than this per package.
UV_REINSTALL_TIMEOUT_SECONDS = _env_timeout_seconds("AGENT_CLONE_UV_TIMEOUT", 120.0)
# 2026-09-30 实测: 该检查在 6+ 并发 agent 的机器上耗时 5.1s(clone) ~ 18.5s(主工作区) ——
# 因为 managed-python 每次都要做一次 uv 解析, 不是 <1s 的廉价探针。原 30s 预算在并发
# 负载下只是勉强够用, 因此默认值提到 60s (与 GIT_TIMEOUT_NETWORK_SECONDS 一致);
# 且即使仍然超时, 也只记 unverified 不阻断 (见 workflow_entrypoint_check)。
ENTRYPOINT_TIMEOUT_SECONDS = _env_timeout_seconds("AGENT_CLONE_ENTRYPOINT_TIMEOUT", 60.0)
MANAGED_PYTHON_TIMEOUT_SECONDS = _env_timeout_seconds("AGENT_CLONE_MANAGED_PYTHON_TIMEOUT", 30.0)


_account_home_cache: str | None = None


def account_home() -> str:
    """OS-account home directory, resolved once and cached.

    MEDIUM: pwd.getpwuid runs only on first use (never at import), and any
    POSIX lookup failure (KeyError/OSError) or missing pwd module falls back
    to Path.home() so Windows/container runtimes keep working.
    """
    global _account_home_cache
    if _account_home_cache is not None:
        return _account_home_cache
    try:
        if pwd is not None:
            _account_home_cache = pwd.getpwuid(os.getuid()).pw_dir
            return _account_home_cache
    except (KeyError, OSError):
        pass
    _account_home_cache = str(Path.home())
    return _account_home_cache


_account_workspace_root_cache: Path | None = None


def account_workspace_root() -> Path:
    """OS-account integration workspace root (~/Workspace), resolved lazily."""
    global _account_workspace_root_cache
    if _account_workspace_root_cache is None:
        _account_workspace_root_cache = Path(account_home()) / "Workspace"
    return _account_workspace_root_cache


# Backwards-compatible eager constant: guarded so import never raises when
# the passwd entry is missing; prefer account_workspace_root() at runtime.
try:
    ACCOUNT_WORKSPACE_ROOT = account_workspace_root()
except OSError:
    ACCOUNT_WORKSPACE_ROOT = Path.home() / "Workspace"
AGENT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
GOVERNANCE_SUBMODULES = (
    "projects/agora",
    "projects/cockpit",
    "projects/ecos",
    "projects/omo",
)
GOVERNANCE_AETHERFORGE_PROFILE = "governance-aetherforge"
GOVERNANCE_AETHERFORGE_SUBMODULES = tuple(sorted((*GOVERNANCE_SUBMODULES, "projects/aetherforge")))
SUBMODULE_PROFILES = ("root-only", "governance", "full", GOVERNANCE_AETHERFORGE_PROFILE)
READINESS_PROFILES = (*SUBMODULE_PROFILES, "custom")
GITHUB_COMPONENT_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
AUTHOR_OVERRIDE_ENV = (
    "GIT_AUTHOR_NAME",
    "GIT_AUTHOR_EMAIL",
    "GIT_COMMITTER_NAME",
    "GIT_COMMITTER_EMAIL",
)
GIT_REPOSITORY_SCOPE_ENV = (
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_COMMON_DIR",
    "GIT_CONFIG",
    "GIT_CONFIG_COUNT",
    "GIT_CONFIG_PARAMETERS",
    "GIT_DIR",
    "GIT_GRAFT_FILE",
    "GIT_IMPLICIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_NO_REPLACE_OBJECTS",
    "GIT_OBJECT_DIRECTORY",
    "GIT_PREFIX",
    "GIT_REPLACE_REF_BASE",
    "GIT_SHALLOW_FILE",
    "GIT_WORK_TREE",
)

EXIT_OK = 0
EXIT_POLICY = 1
EXIT_USAGE = 2


class ToolError(Exception):
    """A structured failure with a stable reason and exit code."""

    def __init__(
        self,
        reason: str,
        message: str,
        exit_code: int = EXIT_POLICY,
        details: dict | None = None,
    ) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message
        self.exit_code = exit_code
        self.details = details or {}


# 2026-10-04 (ADR-0461 第 5 步): changeset 阶段观察远端 delivery ref, 得出
# `expected_remote_oid` —— 即「推之前这个 ref 应处于什么状态」。
#
# 关键: 它**不是**「分支当前在哪」的快照, 而是**推送前置条件**。integrate 首次推送
# delivery 分支时, 远端该 ref 尚不存在, 正常取值就是哨兵 `_ABSENT_REMOTE_OID`
# ("0"*40) —— 故本函数对「不存在」返回哨兵而非报错, 也不把它当作陈旧值。
# 语义与 fence 侧的 `build_remote_observation_pair` 对齐 (clone-lifecycle.py:1266)。
ABSENT_REMOTE_OID = "0" * 40
_REMOTE_OID_RE = re.compile(r"^[0-9a-f]{40}$")


def observe_remote_ref(clone: str, remote_ref: str) -> str:
    """读一次远端 ref 的 OID; 不存在则返回 `_ABSENT_REMOTE_OID` 哨兵。

    只读。**不把超时/不可达伪装成「不存在」** —— 那正是本轮反复修的
    「不可判定 ≠ 不可用」同一族缺陷: 网络抖动被当成「ref 缺失」会让
    fence 的前置条件失去意义。故 rc!=0 且 stderr 非「ref 不存在」时直接抛错。
    """
    probe = git(clone, "ls-remote", "--exit-code", "origin", remote_ref,
                timeout=GIT_TIMEOUT_NETWORK_SECONDS)
    # ls-remote --exit-code: ref 存在 rc=0 且输出一行; 不存在 rc=2 且无输出。
    if probe.returncode == 2 and not probe.stdout.strip():
        return ABSENT_REMOTE_OID
    if probe.returncode != 0:
        raise ToolError(
            "remote_ref_observation_unavailable",
            f"cannot observe {remote_ref} (exit {probe.returncode}): "
            f"{(probe.stderr or probe.stdout).strip()[:200]}",
            EXIT_USAGE,
        )
    rows = [line.split() for line in probe.stdout.splitlines() if line.strip()]
    if len(rows) != 1 or not _REMOTE_OID_RE.match(rows[0][0] or ""):
        raise ToolError(
            "remote_ref_observation_malformed",
            f"unexpected ls-remote output for {remote_ref}: {probe.stdout.strip()[:200]}",
            EXIT_USAGE,
        )
    return str(rows[0][0])


# ---------------------------------------------------------------------------
# git helpers
# ---------------------------------------------------------------------------


def _git_timeout_error(cmd: list[str], timeout: float) -> ToolError:
    """Map a hung git invocation to a stable, non-retry-masked failure."""
    return ToolError(
        "git_timeout",
        f"git invocation timed out after {timeout:g}s: {' '.join(cmd)}",
        EXIT_USAGE,
        {"argv": cmd, "timeout_seconds": timeout},
    )


def git(
    cwd: str | None,
    *args: str,
    timeout: float | None = None,
) -> subprocess.CompletedProcess:
    """Run git with an argv list (never a shell string).

    HIGH-1: always bounded by timeout= (default: local budget).  Pass
    GIT_TIMEOUT_NETWORK_SECONDS explicitly for network-touching invocations
    (ls-remote/clone/fetch/submodule-update).  A timeout surfaces as
    ToolError("git_timeout"), never an uncaught TimeoutExpired.
    """
    cmd = ["git"]
    if cwd is not None:
        cmd += ["-C", cwd]
    cmd += list(args)
    budget = GIT_TIMEOUT_LOCAL_SECONDS if timeout is None else timeout
    try:
        return subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=budget)
    except subprocess.TimeoutExpired as exc:
        raise _git_timeout_error(cmd, budget) from exc
    except OSError as exc:
        raise ToolError("git_unavailable", f"cannot execute git: {exc}", EXIT_USAGE) from exc


def git_isolated(
    cwd: str,
    *args: str,
    timeout: float | None = None,
) -> subprocess.CompletedProcess:
    """Run an on-disk repository probe without caller repository scope.

    Git hooks export values such as a relative ``GIT_INDEX_FILE`` for the
    superproject.  Letting those values leak into ``git -C <submodule>`` makes
    Git resolve the superproject's scope inside the child repository.  Config
    and index command-line overrides can similarly spoof provenance probes.
    Preserve ordinary process policy (for example global/system config
    selection and author variables), but remove only repository-scoped state.

    HIGH-1: bounded by timeout= exactly like git().
    """
    env = os.environ.copy()
    for key in GIT_REPOSITORY_SCOPE_ENV:
        env.pop(key, None)
    for key in list(env):
        if re.fullmatch(r"GIT_CONFIG_(?:KEY|VALUE)_\d+", key):
            env.pop(key, None)
    cmd = ["git", "-C", cwd, *args]
    budget = GIT_TIMEOUT_LOCAL_SECONDS if timeout is None else timeout
    try:
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            env=env,
            timeout=budget,
        )
    except subprocess.TimeoutExpired as exc:
        raise _git_timeout_error(cmd, budget) from exc
    except OSError as exc:
        raise ToolError("git_unavailable", f"cannot execute git: {exc}", EXIT_USAGE) from exc


def canonical(path: str) -> str:
    """Absolute, symlink-resolved canonical path."""
    return os.path.realpath(path)


def git_common_dir(repo_root: str) -> str:
    """Absolute path of the clone's Git common dir."""
    proc = git(repo_root, "rev-parse", "--git-common-dir")
    if proc.returncode != 0:
        raise ToolError(
            "not_a_repository",
            f"{repo_root} is not inside a git repository: {proc.stderr.strip()}",
            EXIT_POLICY,
        )
    out = proc.stdout.strip()
    if not os.path.isabs(out):
        out = os.path.join(repo_root, out)
    return canonical(out)


def root_head(repo_root: str) -> str:
    """Current HEAD SHA of a repository."""
    proc = git(repo_root, "rev-parse", "HEAD")
    if proc.returncode != 0:
        raise ToolError(
            "not_a_repository",
            f"{repo_root} is not a git repository: {proc.stderr.strip()}",
            EXIT_POLICY,
        )
    return proc.stdout.strip()


def branch_state(repo_root: str) -> tuple[str | None, bool]:
    """Return (branch_name, detached)."""
    proc = git(repo_root, "symbolic-ref", "--short", "-q", "HEAD")
    if proc.returncode == 0 and proc.stdout.strip():
        return proc.stdout.strip(), False
    return None, True


def gitlinks(repo_root: str) -> dict[str, str]:
    """Map of gitlink path -> pinned SHA from the root index."""
    proc = git(repo_root, "ls-files", "--stage")
    if proc.returncode != 0:
        raise ToolError("git_failed", proc.stderr.strip(), EXIT_USAGE)
    links: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        if "\t" not in line:
            continue
        meta, path = line.split("\t", 1)
        parts = meta.split()
        if len(parts) == 3 and parts[0] == "160000":
            links[path] = parts[1]
    return links


def submodule_state(repo_root: str, rel_path: str) -> tuple[bool, str | None, str | None, bool]:
    """Return (initialized, child_head, child_origin, clean) for a submodule."""
    sub = os.path.join(repo_root, rel_path)
    # git clone leaves an empty placeholder dir for uninitialized submodules;
    # an initialized one always carries its own .git marker at the root.
    if not os.path.exists(os.path.join(sub, ".git")):
        return False, None, None, True
    probe = git_isolated(sub, "rev-parse", "--show-toplevel")
    if probe.returncode != 0 or canonical(probe.stdout.strip()) != canonical(sub):
        return False, None, None, True
    head_proc = git_isolated(sub, "rev-parse", "HEAD")
    head = head_proc.stdout.strip() if head_proc.returncode == 0 else None
    origin_proc = git_isolated(sub, "config", "--get", "remote.origin.url")
    origin = origin_proc.stdout.strip() if origin_proc.returncode == 0 else None
    status_proc = git_isolated(sub, "status", "--porcelain")
    clean = status_proc.returncode == 0 and status_proc.stdout.strip() == ""
    return True, head, origin, clean


def resolve_submodule_profile(profile: str, links: dict[str, str]) -> list[str]:
    """Resolve a named profile to an exact set of root gitlinks."""
    if profile == "root-only":
        return []
    if profile == "full":
        return sorted(links)
    if profile not in {"governance", GOVERNANCE_AETHERFORGE_PROFILE}:
        raise ToolError(
            "profile_unknown",
            f"unknown clone submodule profile {profile!r}",
            EXIT_USAGE,
        )
    required = (
        GOVERNANCE_AETHERFORGE_SUBMODULES
        if profile == GOVERNANCE_AETHERFORGE_PROFILE
        else GOVERNANCE_SUBMODULES
    )
    missing = sorted(set(required) - set(links))
    if missing:
        raise ToolError(
            "profile_gitlink_missing",
            f"{profile} profile requires missing root gitlinks: {missing}",
            EXIT_POLICY,
            {"profile": profile, "missing_gitlinks": missing},
        )
    return list(required)


def expected_submodule_origins(repo_root: str) -> dict[str, str]:
    """Read path-to-origin bindings from the tracked .gitmodules file."""
    proc = git_isolated(
        repo_root,
        "config",
        "--file",
        ".gitmodules",
        "--get-regexp",
        r"^submodule\..*\.(path|url)$",
    )
    if proc.returncode != 0:
        return {}
    sections: dict[str, dict[str, str]] = {}
    for line in proc.stdout.splitlines():
        key, separator, value = line.partition(" ")
        if not separator or not key.startswith("submodule."):
            continue
        section, field = key[len("submodule.") :].rsplit(".", 1)
        sections.setdefault(section, {})[field] = value.strip()
    origins: dict[str, str] = {}
    for section, fields in sections.items():
        if not fields.get("path") or not fields.get("url"):
            continue
        # `git submodule init/update` resolves relative .gitmodules URLs using
        # the superproject remote and stores the result in local config.  Use
        # Git's resolved value rather than reimplementing those URL semantics.
        configured = git_isolated(repo_root, "config", "--get", f"submodule.{section}.url")
        origins[fields["path"]] = (
            configured.stdout.strip()
            if configured.returncode == 0 and configured.stdout.strip()
            else fields["url"]
        )
    return origins


def redact_remote(remote: str | None) -> str | None:
    """Remove embedded URL credentials before a remote enters a portable receipt."""
    if remote is None:
        return None
    parsed = urlsplit(remote)
    if parsed.scheme and parsed.hostname:
        host = parsed.hostname
        if parsed.port is not None:
            host = f"{host}:{parsed.port}"
        return urlunsplit((parsed.scheme, host, parsed.path, "", ""))
    if "@" in remote and ":" in remote.split("@", 1)[1]:
        return remote.split("@", 1)[1]
    return remote


def canonical_repository_name(repository: str) -> str:
    """Normalize one explicit GitHub owner/repository authority."""
    value = repository.strip().removeprefix("github.com/").rstrip("/")
    if value.endswith(".git"):
        value = value[:-4]
    parts = value.split("/")
    if len(parts) != 2 or not all(GITHUB_COMPONENT_RE.fullmatch(part) for part in parts):
        raise ToolError(
            "repository_provenance_invalid",
            "expected repository must be an exact GitHub owner/repository name",
            EXIT_POLICY,
        )
    return f"github.com/{parts[0].lower()}/{parts[1].lower()}"


def canonical_remote_descriptor(remote: str) -> dict[str, str]:
    """Return a credential-free, transport-aware GitHub remote identity."""
    value = remote.strip()
    transport: str
    owner: str
    repository: str
    scp = re.fullmatch(
        r"git@github\.com:([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?",
        value,
        flags=re.IGNORECASE,
    )
    if scp:
        transport = "ssh"
        owner, repository = scp.groups()
    else:
        try:
            parsed = urlsplit(value)
            port = parsed.port
        except ValueError as exc:
            raise ToolError(
                "repository_provenance_invalid",
                "remote URL contains an invalid port",
                EXIT_POLICY,
            ) from exc
        if parsed.query or parsed.fragment or "%" in parsed.path:
            raise ToolError(
                "repository_provenance_invalid",
                "remote URL query, fragment, and encoded path forms are not admitted",
                EXIT_POLICY,
            )
        if parsed.hostname is None or parsed.hostname.lower() != "github.com":
            raise ToolError(
                "repository_provenance_invalid",
                "root repository must use an exact github.com remote",
                EXIT_POLICY,
            )
        if parsed.scheme == "https":
            if parsed.username is not None or parsed.password is not None or port is not None:
                raise ToolError(
                    "repository_provenance_invalid",
                    "HTTPS root remotes cannot embed credentials or an explicit port",
                    EXIT_POLICY,
                )
            transport = "https"
        elif parsed.scheme == "ssh":
            if parsed.username != "git" or parsed.password is not None or port not in (None, 22):
                raise ToolError(
                    "repository_provenance_invalid",
                    "SSH root remotes must use git@github.com and the standard port",
                    EXIT_POLICY,
                )
            transport = "ssh"
        else:
            raise ToolError(
                "repository_provenance_invalid",
                "root repository remote must use HTTPS or SSH",
                EXIT_POLICY,
            )
        path = parsed.path.strip("/")
        if path.endswith(".git"):
            path = path[:-4]
        parts = path.split("/")
        if len(parts) != 2 or not all(GITHUB_COMPONENT_RE.fullmatch(part) for part in parts):
            raise ToolError(
                "repository_provenance_invalid",
                "root repository remote must contain one owner and repository",
                EXIT_POLICY,
            )
        owner, repository = parts
    descriptor = {
        "canonical_repository": f"github.com/{owner.lower()}/{repository.lower()}",
        "transport": transport,
    }
    descriptor["remote_digest"] = hashlib.sha256(
        json.dumps(descriptor, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return descriptor


def remote_urls(repo_root: str, *, push: bool) -> list[str]:
    args = ["remote", "get-url"]
    if push:
        args.append("--push")
    args.extend(["--all", "origin"])
    proc = git_isolated(repo_root, *args)
    values = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    if proc.returncode != 0 or len(values) != 1:
        direction = "push" if push else "fetch"
        raise ToolError(
            "repository_provenance_invalid",
            f"origin must expose exactly one {direction} URL",
            EXIT_POLICY,
        )
    return values


def repository_provenance(repo_root: str, expected_repository: str) -> dict[str, str]:
    """Bind fetch and push transports to one explicit canonical repository."""
    expected = canonical_repository_name(expected_repository)
    fetch = canonical_remote_descriptor(remote_urls(repo_root, push=False)[0])
    push = canonical_remote_descriptor(remote_urls(repo_root, push=True)[0])
    if (
        fetch["canonical_repository"] != expected
        or push["canonical_repository"] != expected
    ):
        raise ToolError(
            "repository_provenance_mismatch",
            "origin fetch/push repositories do not match the expected canonical root",
            EXIT_POLICY,
        )
    return {
        "canonical_repository": expected,
        "fetch_transport": fetch["transport"],
        "push_transport": push["transport"],
        "fetch_url_digest": fetch["remote_digest"],
        "push_url_digest": push["remote_digest"],
    }


def author_identity_digest(name: str, email: str) -> str:
    payload = {"email": email, "name": name}
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def parse_git_ident(value: str) -> tuple[str, str]:
    match = re.fullmatch(r"(.+) <([^<>]+)> [0-9]+ [+-][0-9]{4}", value.strip())
    if not match:
        raise ToolError(
            "author_identity_invalid",
            "Git did not expose a parseable author or committer identity",
            EXIT_POLICY,
        )
    return match.group(1), match.group(2)


def git_local_value(repo_root: str, key: str) -> str | None:
    proc = git(repo_root, "config", "--local", "--get", key)
    return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else None


def bind_author_identity(repo_root: str) -> dict[str, str | bool]:
    """Pin the current effective Git identity into clone-local config."""
    overrides = sorted(key for key in AUTHOR_OVERRIDE_ENV if key in os.environ)
    if overrides:
        raise ToolError(
            "author_identity_override",
            "author provenance cannot be bound while Git author/committer overrides are present",
            EXIT_POLICY,
            {"override_keys": overrides},
        )
    values: dict[str, str] = {}
    for key in ("user.name", "user.email"):
        proc = git(repo_root, "config", "--get", key)
        if proc.returncode != 0 or not proc.stdout.strip():
            raise ToolError(
                "author_identity_missing",
                f"Git {key} must be configured before provenance binding",
                EXIT_POLICY,
            )
        values[key] = proc.stdout.strip()
        configured = git(repo_root, "config", "--local", key, values[key])
        if configured.returncode != 0:
            raise ToolError("author_identity_write_failed", configured.stderr.strip(), EXIT_POLICY)
    configured = git(repo_root, "config", "--local", "user.useConfigOnly", "true")
    if configured.returncode != 0:
        raise ToolError("author_identity_write_failed", configured.stderr.strip(), EXIT_POLICY)
    return live_author_identity(repo_root)


def live_author_identity(repo_root: str) -> dict[str, str | bool]:
    """Read clone-local and effective author/committer identity without exposing PII."""
    name = git_local_value(repo_root, "user.name")
    email = git_local_value(repo_root, "user.email")
    use_config_only = git_local_value(repo_root, "user.useConfigOnly")
    if not name or not email or (use_config_only or "").lower() != "true":
        raise ToolError(
            "author_identity_missing",
            "clone-local user.name, user.email, and user.useConfigOnly=true are required",
            EXIT_POLICY,
        )
    author_proc = git(repo_root, "var", "GIT_AUTHOR_IDENT")
    committer_proc = git(repo_root, "var", "GIT_COMMITTER_IDENT")
    if author_proc.returncode != 0 or committer_proc.returncode != 0:
        raise ToolError("author_identity_invalid", "Git identity probe failed", EXIT_POLICY)
    author = parse_git_ident(author_proc.stdout)
    committer = parse_git_ident(committer_proc.stdout)
    if author != (name, email) or committer != (name, email):
        raise ToolError(
            "author_identity_mismatch",
            "effective Git author/committer differs from clone-local identity",
            EXIT_POLICY,
        )
    return {
        "identity_digest": author_identity_digest(name, email),
        "name_digest": hashlib.sha256(name.encode("utf-8")).hexdigest(),
        "email_digest": hashlib.sha256(email.encode("utf-8")).hexdigest(),
        "source": "clone-local",
        "use_config_only": True,
    }


def _scan_uv_path_dependencies_fallback(content: str) -> list[str]:
    """Legacy text scan for [tool.uv.sources]; used when tomllib is missing/invalid."""
    # Simple text parsing: find [tool.uv.sources] section and extract package names
    # Format: package_name = { path = "../xxx", editable = true }
    in_uv_section = False
    packages: list[str] = []

    for line in content.splitlines():
        stripped = line.strip()
        if stripped == "[tool.uv.sources]":
            in_uv_section = True
            continue
        if in_uv_section:
            # Exit section when we hit another section header
            if stripped.startswith("[") and stripped != "[tool.uv.sources]":
                break
            # Extract package name: format is "name = { path = ... }"
            match = re.match(r"^([A-Za-z0-9_-]+)\s*=\s*\{", line)
            if match:
                packages.append(match.group(1))

    return packages


def extract_uv_path_dependencies(repo_root: str) -> list[str]:
    """Extract local path dependencies from [tool.uv.sources].

    Returns a list of package names that have path dependencies (e.g., ['ecos', 'agora']).
    Returns empty list if pyproject.toml doesn't exist or has no [tool.uv.sources].

    MEDIUM: parsed with stdlib tomllib so quoted names, compact inline
    tables, and trailing sections are handled exactly; only entries whose
    value is a table containing a ``path`` key are returned.  Unparseable
    TOML (or a pre-3.11 runtime without tomllib) falls back to the legacy
    text scan, which keeps the previous over-approximate behaviour.
    """
    pyproject = os.path.join(repo_root, "pyproject.toml")
    if not os.path.isfile(pyproject):
        return []

    try:
        with open(pyproject, "rb") as fh:
            raw = fh.read()
    except OSError:
        return []

    if tomllib is not None:
        try:
            document = tomllib.loads(raw.decode("utf-8"))
        except (tomllib.TOMLDecodeError, ValueError, UnicodeDecodeError):
            document = None
        if isinstance(document, dict):
            try:
                sources = document["tool"]["uv"]["sources"]
            except (KeyError, TypeError):
                return []
            if isinstance(sources, dict):
                return [
                    name
                    for name, spec in sources.items()
                    if isinstance(spec, dict) and "path" in spec
                ]
            return []
    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError:
        return []
    return _scan_uv_path_dependencies_fallback(content)


def reinstall_path_dependencies(
    clone_root: str,
    timeout: float | None = None,
) -> tuple[bool, str]:
    """Reinstall all uv path dependencies to avoid cache staleness (E8 fix).

    E8: 子仓版本号未动但文件变了时 uv 不重装 (2026-08-15 实证),
    clone 后强制 reinstall 每个 path 依赖.

    Returns (success, message). Never raises -- this is best-effort.
    MEDIUM: each package reinstall is bounded by timeout=
    (default UV_REINSTALL_TIMEOUT_SECONDS); a hung or failed package is
    recorded and the loop continues with the remaining packages, so one bad
    path dependency cannot wedge clone creation.
    """
    packages = extract_uv_path_dependencies(clone_root)
    if not packages:
        return True, "no uv path dependencies found"
    budget = UV_REINSTALL_TIMEOUT_SECONDS if timeout is None else timeout

    # 检查 uv 是否可用
    try:
        proc = subprocess.run(
            ["uv", "--version"],
            capture_output=True,
            text=True,
            check=False,
            cwd=clone_root,
            timeout=budget,
        )
        if proc.returncode != 0:
            return False, f"uv not available (exit {proc.returncode})"
    except FileNotFoundError:
        return False, "uv command not found"
    except subprocess.TimeoutExpired as exc:
        # 2026-09-30 系统性审计: 这里**刻意不**套用「超时即不可判定 -> 不阻断」。
        # 与上面两处探针不同, 本函数的失败后果有真实安全内容: 跳过 reinstall 就
        # 可能带着陈旧 wheel 发布 clone, 正是 E8 (2026-08-15 实证) 的失效模式。
        # 所以此处拆分异常只为让诊断信息不谎称「uv 探针失败」, 而门禁语义
        # 保持 required 不变 —— 见 tests/unit/test_clone_indeterminate_gate.py。
        return False, f"uv availability probe timed out after {budget:g}s (cannot confirm uv): {exc}"
    except OSError as exc:
        return False, f"uv probe failed: {exc}"

    # 逐个 reinstall
    failed = []
    for pkg in packages:
        try:
            proc = subprocess.run(
                ["uv", "sync", "--reinstall-package", pkg],
                capture_output=True,
                text=True,
                check=False,
                cwd=clone_root,
                timeout=budget,
            )
        except subprocess.TimeoutExpired:
            failed.append((pkg, f"timed out after {budget:g}s"))
            continue
        except OSError as exc:
            failed.append((pkg, str(exc)[:100]))
            continue
        if proc.returncode != 0:
            failed.append((pkg, proc.stderr.strip() or proc.stdout.strip()))

    if failed:
        msg = f"uv sync --reinstall-package failed for: {[p for p, _ in failed]}"
        for pkg, err in failed:
            msg += f"\n  {pkg}: {err[:100]}"
        return False, msg

    return (
        True,
        f"reinstalled {len(packages)} uv path dependencies: {', '.join(packages)}",
    )


# ---------------------------------------------------------------------------
# identity
# ---------------------------------------------------------------------------


def identity_path(repo_root: str) -> str:
    return os.path.join(git_common_dir(repo_root), IDENTITY_FILENAME)


def readiness_path(repo_root: str) -> str:
    return os.path.join(git_common_dir(repo_root), READINESS_FILENAME)


def provenance_path(repo_root: str) -> str:
    return os.path.join(git_common_dir(repo_root), PROVENANCE_FILENAME)


def validate_clone_identity(data: dict) -> dict:
    """Validate legacy or attempt-qualified identity payload fields."""
    if data.get("schema") not in {SCHEMA_IDENTITY, SCHEMA_IDENTITY_ATTEMPT}:
        raise ToolError(
            "identity_invalid",
            f"unexpected identity schema {data.get('schema')!r}",
            EXIT_POLICY,
        )
    if data.get("schema") == SCHEMA_IDENTITY_ATTEMPT:
        actor_id = data.get("actor_id")
        attempt_id = data.get("delivery_attempt_id")
        expected_branch = f"agent/{actor_id}--{attempt_id}"
        if (
            not isinstance(actor_id, str)
            or not AGENT_ID_RE.fullmatch(actor_id)
            or data.get("agent_id") != actor_id
            or not isinstance(attempt_id, str)
            or not AGENT_ID_RE.fullmatch(attempt_id)
            or data.get("working_branch") != expected_branch
        ):
            raise ToolError(
                "identity_invalid",
                "attempt-qualified clone identity fields are missing or inconsistent",
                EXIT_POLICY,
            )
    transport = data.get("transport")
    if transport is not None:
        if (
            not isinstance(transport, dict)
            or transport.get("schema") != SCHEMA_TRANSPORT
            or transport.get("non_authoritative") is not True
            or transport.get("transport_digest")
            != canonical_digest(transport, exclude_field="transport_digest")
        ):
            raise ToolError(
                "identity_invalid",
                "clone transport attribution is missing or its digest is invalid",
                EXIT_POLICY,
            )
    return data


def read_identity(repo_root: str, required: bool = True) -> dict | None:
    path = identity_path(repo_root)
    if not os.path.isfile(path):
        if required:
            raise ToolError(
                "identity_missing",
                f"clone identity not found at {path}",
                EXIT_POLICY,
            )
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise ToolError("identity_invalid", f"cannot read clone identity {path}: {exc}", EXIT_POLICY) from exc
    return validate_clone_identity(data)


def attempt_binding(identity: dict) -> dict[str, str]:
    """Return digest-bound actor/attempt fields for a v2 clone identity."""
    if identity.get("schema") != SCHEMA_IDENTITY_ATTEMPT:
        return {}
    return {
        "actor_id": identity["actor_id"],
        "delivery_attempt_id": identity["delivery_attempt_id"],
    }


def expected_artifact_schema(identity: dict, legacy: str, attempt: str) -> str:
    return attempt if identity.get("schema") == SCHEMA_IDENTITY_ATTEMPT else legacy


def write_identity(repo_root: str, identity: dict) -> str:
    path = identity_path(repo_root)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(identity, fh, indent=2, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, path)
    return path


def write_json_replace(path: str, payload: dict) -> None:
    """Atomically replace one clone-internal JSON projection."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, sort_keys=True)
        fh.write("\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# canonical JSON / digests
# ---------------------------------------------------------------------------


def canonical_json(obj: dict) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def canonical_digest(obj: dict, exclude_field: str | None = None) -> str:
    if exclude_field is not None:
        obj = {k: v for k, v in obj.items() if k != exclude_field}
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# create
# ---------------------------------------------------------------------------


def normalize_source(source: str) -> str:
    """Canonicalized source descriptor: realpath for local paths, else as-is."""
    if os.path.isdir(source):
        return canonical(source)
    return source


def normalize_local_upstream(source_root: str, upstream: str) -> str:
    """Resolve local relative remotes in the source repository's namespace."""
    if "://" in upstream or re.match(r"^(?:[^/@:]+@)?[^/:]+:.+", upstream):
        return upstream
    expanded = os.path.expanduser(upstream)
    if os.path.isabs(expanded):
        return canonical(expanded)
    return canonical(os.path.join(source_root, expanded))


def canonical_upstream(source_root: str, upstream: str) -> str:
    """Follow local working-clone origins to their final upstream endpoint."""
    current = normalize_local_upstream(source_root, upstream)
    visited = {canonical(source_root)}
    while os.path.isdir(current):
        repo_root = canonical(current)
        if repo_root in visited:
            raise ToolError(
                "origin_cycle",
                f"local origin chain cycles at {repo_root}",
                EXIT_POLICY,
            )
        visited.add(repo_root)
        probe = git(repo_root, "rev-parse", "--git-dir")
        if probe.returncode != 0:
            break
        next_origin = git(repo_root, "remote", "get-url", "origin")
        if next_origin.returncode != 0 or not next_origin.stdout.strip():
            break
        current = normalize_local_upstream(repo_root, next_origin.stdout.strip())
    return current


def origin_branch_name(revision: str) -> str | None:
    """Return the branch portion of an origin remote-tracking ref."""
    prefixes = ("origin/", "refs/remotes/origin/")
    for prefix in prefixes:
        if not revision.startswith(prefix):
            continue
        branch = revision[len(prefix) :]
        check = git(None, "check-ref-format", f"refs/heads/{branch}")
        return branch if branch and check.returncode == 0 else None
    return None


def resolve_upstream_branch(source_url: str, branch: str) -> tuple[str, str]:
    """Resolve one canonical upstream branch without mutating the source clone."""
    ref = f"refs/heads/{branch}"
    resolved = git(None, "ls-remote", "--exit-code", source_url, ref, timeout=GIT_TIMEOUT_NETWORK_SECONDS)
    if resolved.returncode != 0:
        raise ToolError(
            "revision_checkout_failed",
            f"cannot resolve {ref} from canonical upstream: {resolved.stderr.strip()}",
            EXIT_POLICY,
        )
    matches = []
    for line in resolved.stdout.splitlines():
        parts = line.split("\t", 1)
        if len(parts) == 2 and parts[1] == ref and re.fullmatch(r"[0-9a-fA-F]{40,64}", parts[0]):
            matches.append(parts[0].lower())
    if len(matches) != 1:
        raise ToolError(
            "revision_checkout_failed",
            f"canonical upstream returned {len(matches)} exact matches for {ref}",
            EXIT_POLICY,
        )
    return matches[0], ref


def git_authority(*args: str, timeout: float | None = None) -> subprocess.CompletedProcess:
    """Probe an authority endpoint outside any repository while retaining credentials.

    HIGH-1: defaults to the network budget because most authority probes are
    ls-remote; pass GIT_TIMEOUT_LOCAL_SECONDS explicitly for local-only
    probes such as ``ls-remote --get-url`` (no network I/O).
    """
    env = os.environ.copy()
    for key in GIT_REPOSITORY_SCOPE_ENV:
        env.pop(key, None)
    for key in list(env):
        if re.fullmatch(r"GIT_CONFIG_(?:KEY|VALUE)_\d+", key):
            env.pop(key, None)
    cmd = ["git", *args]
    budget = GIT_TIMEOUT_NETWORK_SECONDS if timeout is None else timeout
    try:
        return subprocess.run(
            cmd, capture_output=True, text=True, check=False, env=env, cwd=os.path.sep,
            timeout=budget,
        )
    except subprocess.TimeoutExpired as exc:
        raise _git_timeout_error(cmd, budget) from exc
    except OSError as exc:
        raise ToolError("git_unavailable", f"cannot execute git: {exc}", EXIT_USAGE) from exc


def _authority_endpoint(value: str) -> str:
    """Stable endpoint comparator for local paths and GitHub URL spellings."""
    expanded = os.path.expanduser(value)
    if os.path.isdir(expanded):
        return f"local:{canonical(expanded)}"
    parsed = urlsplit(value)
    if parsed.scheme == "file" and parsed.path:
        return f"local:{canonical(parsed.path)}"
    try:
        return f"github:{canonical_remote_descriptor(value)['canonical_repository']}"
    except ToolError:
        return value.rstrip("/")


def authority_equivalent(left: str, right: str) -> bool:
    return _authority_endpoint(left) == _authority_endpoint(right)


def reject_authority_rewrite(authority: str) -> None:
    """Refuse global/environment URL rewrite before contacting an authority."""
    if any(
        key in os.environ
        for key in ("GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS")
    ) or any(re.fullmatch(r"GIT_CONFIG_(?:KEY|VALUE)_\d+", key) for key in os.environ):
        raise ToolError(
            "authority_rewrite_detected",
            "environment Git config injection is not allowed for accelerated transport",
            EXIT_POLICY,
        )
    # Git's own ``ls-remote --get-url`` is the authority for URL rewrite
    # semantics.  It exercises global policy/credential configuration but
    # performs no network operation; any changed endpoint is rejected.
    proc = git_authority("ls-remote", "--get-url", authority, timeout=GIT_TIMEOUT_LOCAL_SECONDS)
    if proc.returncode != 0:
        raise ToolError("authority_rewrite_lookup_failed", proc.stderr.strip(), EXIT_POLICY)
    effective = proc.stdout.strip()
    if effective.rstrip("/") != authority.rstrip("/"):
        raise ToolError(
            "authority_rewrite_detected",
            "Git url rewrite changes the declared authority endpoint",
            EXIT_POLICY,
        )


def authority_ref(authority: str, ref: str) -> str:
    """Resolve exactly one immutable authority ref without URL rewrite."""
    reject_authority_rewrite(authority)
    proc = git_authority("ls-remote", "--exit-code", authority, ref)
    if proc.returncode != 0:
        raise ToolError(
            "authority_ref_lookup_failed",
            f"cannot resolve authority ref {ref}: {proc.stderr.strip()}",
            EXIT_POLICY,
        )
    matches = [
        fields[0].lower()
        for line in proc.stdout.splitlines()
        if len(fields := line.split("\t", 1)) == 2
        and fields[1] == ref
        and re.fullmatch(r"[0-9a-fA-F]{40,64}", fields[0])
    ]
    if len(matches) != 1:
        raise ToolError(
            "authority_ref_lookup_failed",
            f"authority returned {len(matches)} exact matches for {ref}",
            EXIT_POLICY,
        )
    return matches[0]


def resolve_transport_revision(authority: str, revision: str | None) -> tuple[str, str]:
    """Choose an immutable root commit from the declared authority, never local HEAD."""
    if revision is None:
        return authority_ref(authority, "refs/heads/main"), "refs/heads/main"
    branch = origin_branch_name(revision)
    if branch is not None:
        ref = f"refs/heads/{branch}"
        return authority_ref(authority, ref), ref
    if revision.startswith("refs/"):
        return authority_ref(authority, revision), revision
    # A raw SHA is admitted only when the authority advertises it from a ref.
    reject_authority_rewrite(authority)
    proc = git_authority("ls-remote", authority)
    matches = [
        line.split("\t", 1)[0].lower()
        for line in proc.stdout.splitlines()
        if "\t" in line and line.split("\t", 1)[0].lower() == revision.lower()
    ]
    if proc.returncode != 0 or not matches:
        raise ToolError(
            "authority_ref_lookup_failed",
            f"revision {revision!r} is not advertised by the declared authority",
            EXIT_POLICY,
        )
    return revision.lower(), revision


def parse_submodule_sources(values: list[str]) -> dict[str, str]:
    """Parse strict root-gitlink-to-local-source mappings."""
    mappings: dict[str, str] = {}
    for value in values:
        path, sep, source = value.partition("=")
        pure = PurePosixPath(path)
        if (
            not sep
            or not path
            or not source
            or pure.is_absolute()
            or ".." in pure.parts
            or str(pure) != path
            or path in mappings
        ):
            raise ToolError(
                "submodule_source_invalid",
                f"submodule source must be one unique root gitlink mapping path=local-repository: {value!r}",
                EXIT_USAGE,
            )
        mappings[path] = source
    return mappings


def _repo_transport_health(repo_root: str, label: str) -> None:
    rewrite = git_isolated(repo_root, "config", "--local", "--get-regexp", r"^url\..*\.insteadOf$")
    if rewrite.returncode not in {0, 1}:
        raise ToolError(
            "transport_health_unprovable",
            f"cannot inspect clone-local URL rewrites for {label}",
            EXIT_POLICY,
        )
    if rewrite.returncode == 0 and rewrite.stdout.strip():
        raise ToolError(
            "transport_url_rewrite_present",
            f"{label} has a clone-local Git URL rewrite",
            EXIT_POLICY,
        )
    shallow = git_isolated(repo_root, "rev-parse", "--is-shallow-repository")
    if shallow.returncode != 0 or shallow.stdout.strip().lower() != "false":
        raise ToolError("transport_source_not_self_contained", f"{label} is shallow", EXIT_POLICY)
    alternates = os.path.join(git_common_dir(repo_root), "objects", "info", "alternates")
    if os.path.exists(alternates) and os.path.getsize(alternates) > 0:
        raise ToolError("transport_source_not_self_contained", f"{label} has Git alternates", EXIT_POLICY)
    for key in ("extensions.partialClone", "remote.origin.promisor", "remote.origin.partialclonefilter"):
        if git_isolated(repo_root, "config", "--get", key).returncode == 0:
            raise ToolError("transport_source_not_self_contained", f"{label} is partial/promisor", EXIT_POLICY)


def verify_local_transport_source(
    source: str,
    authority: str,
    pinned_sha: str,
    remote_main_sha: str,
    label: str,
) -> str:
    """Require a local source to prove it can independently serve the pin."""
    if not os.path.isdir(source):
        raise ToolError("transport_source_invalid", f"{label} is not a local repository", EXIT_POLICY)
    root = canonical(source)
    _repo_transport_health(root, label)
    origin = git_isolated(root, "remote", "get-url", "origin")
    if origin.returncode != 0 or not origin.stdout.strip():
        raise ToolError("transport_source_upstream_missing", f"{label} has no origin", EXIT_POLICY)
    if not authority_equivalent(canonical_upstream(root, origin.stdout.strip()), authority):
        raise ToolError("transport_source_upstream_mismatch", f"{label} origin is not the declared authority", EXIT_POLICY)
    pin = git_isolated(root, "cat-file", "-e", f"{pinned_sha}^{{commit}}")
    local_main = git_isolated(root, "rev-parse", "refs/remotes/origin/main")
    if pin.returncode != 0 or local_main.returncode != 0:
        raise ToolError("transport_source_pin_missing", f"{label} lacks pin or origin/main", EXIT_POLICY)
    if local_main.stdout.strip() != remote_main_sha:
        raise ToolError("transport_source_main_mismatch", f"{label} origin/main differs from authority", EXIT_POLICY)
    ancestor = git_isolated(root, "merge-base", "--is-ancestor", pinned_sha, remote_main_sha)
    if ancestor.returncode != 0:
        raise ToolError("transport_source_pin_unreachable", f"{label} pin is not an origin/main ancestor", EXIT_POLICY)
    return root


def build_transport_block(
    authority: str,
    root_source: str,
    root_sha: str,
    root_main_sha: str,
    children: list[dict[str, str]],
) -> dict:
    """Create deterministic, non-authoritative local transport attribution."""
    block = {
        "schema": SCHEMA_TRANSPORT,
        "non_authoritative": True,
        "mode": "local_file",
        "self_contained": True,
        "root": {
            "authority_digest": hashlib.sha256(_authority_endpoint(authority).encode()).hexdigest(),
            "source_path_digest": hashlib.sha256(canonical(root_source).encode()).hexdigest(),
            "pinned_sha": root_sha,
            "remote_main_sha": root_main_sha,
        },
        "children": sorted(children, key=lambda item: item["path"]),
    }
    block["transport_digest"] = canonical_digest(block, exclude_field="transport_digest")
    return block


def verify_accelerated_clone(
    repo_root: str,
    authority: str,
    frozen_sha: str,
    child_authorities: dict[str, str],
    gitlink_pins: dict[str, str],
) -> None:
    """Verify no local transport state survived into the published clone."""
    _repo_transport_health(repo_root, "published root")
    if root_head(repo_root) != frozen_sha or git_isolated(repo_root, "status", "--porcelain").stdout.strip():
        raise ToolError("transport_final_validation_failed", "published root is not clean at the frozen SHA", EXIT_POLICY)
    if remote_urls(repo_root, push=False)[0] != authority or remote_urls(repo_root, push=True)[0] != authority:
        raise ToolError("transport_final_validation_failed", "root origin no longer equals declared authority", EXIT_POLICY)
    fsck = git_isolated(repo_root, "fsck", "--connectivity-only", "--no-dangling")
    if fsck.returncode != 0:
        raise ToolError("transport_final_validation_failed", f"root connectivity check failed: {fsck.stderr.strip()}", EXIT_POLICY)
    for path, child_authority in child_authorities.items():
        initialized, head, origin, clean = submodule_state(repo_root, path)
        if not initialized or head != gitlink_pins[path] or not clean or origin != child_authority:
            raise ToolError("transport_final_validation_failed", f"child {path} lost pin/origin/clean state", EXIT_POLICY)
        child_root = os.path.join(repo_root, path)
        _repo_transport_health(child_root, f"published child {path}")
        if remote_urls(child_root, push=False)[0] != child_authority or remote_urls(child_root, push=True)[0] != child_authority:
            raise ToolError("transport_final_validation_failed", f"child {path} origin is not tracked authority", EXIT_POLICY)
        fsck = git_isolated(child_root, "fsck", "--connectivity-only", "--no-dangling")
        if fsck.returncode != 0:
            raise ToolError("transport_final_validation_failed", f"child {path} connectivity check failed", EXIT_POLICY)


def atomic_publish_no_replace(source: str, destination: str) -> None:
    """Atomically publish a directory without replacing a concurrent path.

    Uses renamex_np(RENAME_EXCL) on macOS and renameat2(RENAME_NOREPLACE) on
    Linux, so a concurrent publisher racing to the same destination loses
    with destination_collision instead of silently replacing it.

    HIGH-2 platform boundary: Windows is explicitly unsupported -- Win32
    exposes no atomic no-replace directory rename through this ctypes path,
    so win32 (and any POSIX without renamex_np/renameat2 symbols) raises
    ToolError("atomic_publish_unsupported").  Windows clones must use a
    different publication strategy; do not emulate with check-then-rename.
    """
    libc = ctypes.CDLL(None, use_errno=True)
    source_bytes = os.fsencode(source)
    destination_bytes = os.fsencode(destination)
    if sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        rename_exclusive = 0x00000004
        rename = libc.renamex_np
        rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        rename.restype = ctypes.c_int
        result = rename(source_bytes, destination_bytes, rename_exclusive)
    elif sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        at_fdcwd = -100
        rename_no_replace = 1
        rename = libc.renameat2
        rename.argtypes = [
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_uint,
        ]
        rename.restype = ctypes.c_int
        result = rename(
            at_fdcwd,
            source_bytes,
            at_fdcwd,
            destination_bytes,
            rename_no_replace,
        )
    else:
        raise ToolError(
            "atomic_publish_unsupported",
            "this platform does not expose an atomic no-replace directory rename",
            EXIT_POLICY,
        )
    if result == 0:
        return
    error_number = ctypes.get_errno()
    if error_number in {errno.EEXIST, errno.ENOTEMPTY}:
        raise ToolError(
            "destination_collision",
            f"destination {destination} appeared during clone; refusing publication",
            EXIT_POLICY,
        )
    raise ToolError(
        "atomic_publish_failed",
        f"cannot atomically publish clone: {os.strerror(error_number)}",
        EXIT_POLICY,
    )


def write_json_exclusive(
    output_path: str,
    payload: dict,
    failure_reason: str,
    *,
    canonical: bool = False,
) -> None:
    """Publish one JSON artifact without overwriting a racing writer."""
    fd: int | None = None
    created = False
    try:
        fd = os.open(output_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        created = True
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fd = None
            if canonical:
                fh.write(canonical_json(payload))
            else:
                json.dump(payload, fh, indent=2, sort_keys=True)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
    except FileExistsError as exc:
        raise ToolError(
            "output_collision",
            f"output {output_path} already exists; refusing overwrite",
            EXIT_POLICY,
        ) from exc
    except OSError as exc:
        if fd is not None:
            os.close(fd)
        if created:
            try:
                os.unlink(output_path)
            except OSError:
                pass
        raise ToolError(
            failure_reason,
            f"cannot write {output_path}: {exc}",
            EXIT_USAGE,
        ) from exc


def write_json_exclusive_or_match(output_path: str, payload: dict, failure_reason: str) -> None:
    """Publish once, or accept an identical artifact left by an interrupted retry."""
    try:
        write_json_exclusive(output_path, payload, failure_reason)
        return
    except ToolError as exc:
        if exc.reason != "output_collision":
            raise
    try:
        with open(output_path, encoding="utf-8") as fh:
            existing = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise ToolError(
            "output_collision",
            f"output {output_path} exists but is not a matching resumable receipt: {exc}",
            EXIT_POLICY,
        ) from exc
    if existing != payload:
        raise ToolError(
            "output_collision",
            f"output {output_path} exists with different content; refusing overwrite",
            EXIT_POLICY,
        )


def _mainline_refs(repo_root: str, identity: dict) -> list[str]:
    """Resolve the remote-tracking refs that bound "this clone's own commits" (ADR-0460).

    Returns ref names that MUST all resolve; raises ToolError (fail closed) otherwise.
    Returns an empty list when the clone has no remote-tracking ref at all — the
    caller then treats it as undecidable rather than unreachable.

    2026-09-30: 原实现把 ``identity.requested_revision`` (通常 refs/heads/main) 也列为
    **必需**。这是错的: 独立 clone 可能根本没有本地 main 分支 (常处于 detached HEAD
    或特性分支), 而本地分支是否存在与 gitlink 对主线的可达性毫无关系。把一个合法状态
    判成 fail-closed, 会让 integrate 100% 阻塞。修正为: 可达性只以远端跟踪 ref
    (refs/remotes/*) 为准 —— 那才是主线的真实载体。
    """
    refs: list[str] = []
    # 排除本 clone 自己的工作分支对应的远端引用: 它承载的正是待校验的提交本身,
    # 若计入则 own-commit 集恒为空, 身份校验退化为空转 (2026-09-30 端到端验收抓到)。
    working = str(identity.get("working_branch") or "")
    working_leaf = working.rsplit("/", 1)[-1] if working else ""
    for name in git(repo_root, "remote").stdout.split():
        listed = git(
            repo_root, "for-each-ref", "--format=%(refname)", f"refs/remotes/{name}/"
        ).stdout.splitlines()
        for line in listed:
            ref = line.strip()
            if not ref or ref.endswith("/HEAD"):
                continue
            if working_leaf and ref.rsplit("/", 1)[-1] == working_leaf:
                continue
            refs.append(ref)
    if not refs:
        return []
    for ref in refs:
        probe = git(repo_root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
        if probe.returncode != 0 or not re.fullmatch(r"[0-9a-f]{40}", probe.stdout.strip()):
            raise ToolError(
                "clone_mainline_ref_unavailable",
                f"required mainline ref does not resolve: {ref}",
                EXIT_POLICY,
            )
    return refs


def own_commit_shas(
    repo_root: str,
    head_sha: str,
    mainline_refs: list[str],
    *,
    exclude_shas: list[str] | None = None,
) -> list[str]:
    """Commits reachable from head but not from any mainline ref (ADR-0460).

    Replaces the former `<base>..<head>` window, which silently included every
    commit other agents merged into main after the clone was created — and thus
    made the identity check fail in any concurrently active repository.

    ## 2026-10-02 修正: mainline 收窄丢了 `identity_base` 下界

    收窄只按 mainline refs 划窗, 于是**平台在 agent 开工前自己推进 base 时产生的
    提交会落进「自身提交」集合** —— 它们不是 clone 的提交, 作者也不是 clone 身份,
    于是 `commit_identities_match` 判 False, 报 `clone_provenance_mismatch`。

    这是 #4556(ADR-0460 收窄) 引入的回归, 由
    `test_platform_provenance_accepts_exact_github_merge_wrapper` 等三项用例持续报出。
    原实现里 `base_sha`(`platform_base_sha` 或 `frozen_sha`)正是这个下界, 收窄时被丢掉。

    `exclude_shas` 把该下界重新纳入 `--not`, 语义是**收窄**而非放宽: 被排除的
    提交在 agent 开工前就存在, 不可能是 clone 加的, 本就不该按 clone 身份校验。
    平台路径下 `platform_base_sha` 已被 `frozen→base` 与 `base→head` 两处祖先校验
    约束在 frozen..head 之内, 故排除它不构成绕过。
    """
    # `--not` 在 git rev-list 里是**切换**而非标志: `A --not B C --not D` 等于
    # 包含 A、排除 B/C、**再切回包含 D**。故排除项必须共用同一个 `--not`。
    args = ["rev-list", head_sha, "--not", *mainline_refs, *(exclude_shas or [])]
    listed = git(repo_root, *args)
    if listed.returncode != 0:
        raise ToolError(
            "clone_own_commit_enumeration_failed",
            "could not enumerate the clone's own commits",
            EXIT_POLICY,
        )
    return [line.strip() for line in listed.stdout.splitlines() if line.strip()]


def commit_identities_match(
    repo_root: str,
    base_sha: str,
    expected_digest: str,
    head_sha: str = "HEAD",
    *,
    mainline_refs: list[str] | None = None,
) -> bool:
    if mainline_refs is not None:
        try:
            # base_sha 是「自身提交」的下界, 收窄后必须显式带回, 否则平台在 agent
            # 开工前推进 base 产生的提交会被误算成 clone 自己的提交。
            commit_shas = own_commit_shas(
                repo_root, head_sha, mainline_refs, exclude_shas=[base_sha]
            )
        except ToolError:
            return False
    else:
        commits = git(repo_root, "rev-list", f"{base_sha}..{head_sha}")
        if commits.returncode != 0:
            return False
        commit_shas = [line.strip() for line in commits.stdout.splitlines() if line.strip()]
    for commit_sha in commit_shas:
        ident = git(
            repo_root,
            "show",
            "-s",
            "--format=%an%x00%ae%x00%cn%x00%ce",
            commit_sha,
        )
        if ident.returncode != 0:
            return False
        fields = ident.stdout.rstrip("\n").split("\x00")
        if len(fields) != 4:
            return False
        author_digest = author_identity_digest(fields[0], fields[1])
        committer_digest = author_identity_digest(fields[2], fields[3])
        if author_digest != expected_digest or committer_digest != expected_digest:
            return False
    return True


def verify_clone_provenance(
    repo_root: str,
    identity: dict,
    *,
    platform_base_sha: str | None = None,
    platform_head_sha: str | None = None,
) -> dict:
    """Live-revalidate a bound root repository and Git author identity."""
    if (platform_base_sha is None) != (platform_head_sha is None):
        raise ToolError(
            "clone_provenance_mismatch",
            "platform provenance requires both base and head commits",
            EXIT_POLICY,
        )
    try:
        with open(provenance_path(repo_root), encoding="utf-8") as fh:
            receipt = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise ToolError(
            "clone_provenance_missing",
            "clone provenance receipt is missing or unreadable",
            EXIT_POLICY,
        ) from exc
    digest = canonical_digest(receipt, exclude_field="receipt_digest")
    repository = receipt.get("repository") or {}
    author = receipt.get("author") or {}
    expected_schema = expected_artifact_schema(
        identity,
        SCHEMA_PROVENANCE,
        SCHEMA_PROVENANCE_ATTEMPT,
    )
    binding = attempt_binding(identity)
    if (
        receipt.get("schema") != expected_schema
        or receipt.get("receipt_digest") != digest
        or identity.get("provenance_receipt_digest") != digest
        or identity.get("provenance_status") != "ready"
        or receipt.get("status") != "ready"
        or receipt.get("agent_id") != identity.get("agent_id")
        or receipt.get("clone_root") != canonical(repo_root)
        or receipt.get("working_branch") != identity.get("working_branch")
        or receipt.get("frozen_root_sha") != identity.get("frozen_root_sha")
        or any(receipt.get(key) != value for key, value in binding.items())
        or not repository.get("canonical_repository")
        or not author.get("identity_digest")
    ):
        raise ToolError(
            "clone_provenance_mismatch",
            "clone provenance receipt does not match the clone identity",
            EXIT_POLICY,
        )
    try:
        live_repository = repository_provenance(
            repo_root,
            repository["canonical_repository"],
        )
        live_author = live_author_identity(repo_root)
    except ToolError as exc:
        raise ToolError(
            "clone_provenance_mismatch",
            "live repository or author provenance no longer matches",
            EXIT_POLICY,
            {"cause": exc.reason},
        ) from exc
    frozen_sha = identity["frozen_root_sha"]
    ancestor = git(
        repo_root,
        "merge-base",
        "--is-ancestor",
        frozen_sha,
        "HEAD",
    )
    identity_base = frozen_sha
    identity_head = "HEAD"
    platform_binding_ok = True
    mainline_refs: list[str] | None = None
    try:
        mainline_refs = _mainline_refs(repo_root, identity)
    except ToolError:
        # fail closed: 无法界定自身提交区间时不得放行 (ADR-0460)
        mainline_refs = None
        mainline_ok = False
    else:
        mainline_ok = True
    if platform_base_sha is not None and platform_head_sha is not None:
        frozen_to_base = git(
            repo_root,
            "merge-base",
            "--is-ancestor",
            frozen_sha,
            platform_base_sha,
        )
        base_to_head = git(
            repo_root,
            "merge-base",
            "--is-ancestor",
            platform_base_sha,
            platform_head_sha,
        )
        platform_binding_ok = (
            bool(re.fullmatch(r"[0-9a-f]{40}", platform_base_sha))
            and bool(re.fullmatch(r"[0-9a-f]{40}", platform_head_sha))
            and frozen_to_base.returncode == 0
            and base_to_head.returncode == 0
        )
        identity_base = platform_base_sha
        identity_head = platform_head_sha
        parents = git(
            repo_root,
            "show",
            "-s",
            "--format=%P",
            platform_head_sha,
        )
        parent_shas = parents.stdout.strip().split() if parents.returncode == 0 else []
        if len(parent_shas) == 2 and parent_shas[1] == platform_base_sha:
            # Each GitHub update-branch merges the then-current main into the
            # PR branch. Repeated updates therefore form a first-parent chain
            # of GitHub-authored wrappers. Exclude only a bounded exact chain:
            # every side parent must be a mainline ancestor of the final base,
            # and the chain must end at the untouched local source HEAD.
            local_source_head = root_head(repo_root)
            source_head = parent_shas[0]
            wrapper_depth = 1
            while source_head != local_source_head and wrapper_depth < 16:
                nested = git(
                    repo_root,
                    "show",
                    "-s",
                    "--format=%P",
                    source_head,
                )
                nested_parents = (
                    nested.stdout.strip().split() if nested.returncode == 0 else []
                )
                if len(nested_parents) != 2:
                    platform_binding_ok = False
                    break
                side_to_final_base = git(
                    repo_root,
                    "merge-base",
                    "--is-ancestor",
                    nested_parents[1],
                    platform_base_sha,
                )
                frozen_to_side = git(
                    repo_root,
                    "merge-base",
                    "--is-ancestor",
                    frozen_sha,
                    nested_parents[1],
                )
                if side_to_final_base.returncode != 0 or frozen_to_side.returncode != 0:
                    platform_binding_ok = False
                    break
                source_head = nested_parents[0]
                wrapper_depth += 1
            frozen_to_source = git(
                repo_root,
                "merge-base",
                "--is-ancestor",
                frozen_sha,
                source_head,
            )
            platform_binding_ok = (
                platform_binding_ok
                and local_source_head == source_head
                and frozen_to_source.returncode == 0
            )
            identity_head = source_head
    if (
        live_repository != repository
        or live_author != author
        or ancestor.returncode != 0
        or not platform_binding_ok
        or not mainline_ok
        or not commit_identities_match(
            repo_root,
            identity_base,
            author["identity_digest"],
            identity_head,
            mainline_refs=mainline_refs,
        )
    ):
        raise ToolError(
            "clone_provenance_mismatch",
            "live repository, author, or commit provenance no longer matches",
            EXIT_POLICY,
        )
    return receipt


def cmd_provenance(args: argparse.Namespace) -> dict:
    """Bind one untouched clone to an explicit repository and author identity."""
    identity = read_identity(args.clone)
    if root_head(args.clone) != identity.get("frozen_root_sha"):
        raise ToolError(
            "provenance_late_binding",
            "provenance must be bound before the clone creates new commits",
            EXIT_POLICY,
        )
    branch, detached = branch_state(args.clone)
    if detached or branch != identity.get("working_branch"):
        raise ToolError(
            "provenance_branch_mismatch",
            "provenance must be bound on the clone identity branch",
            EXIT_POLICY,
        )
    repository = repository_provenance(args.clone, args.expected_repository)
    author = bind_author_identity(args.clone)
    receipt = {
        "schema": expected_artifact_schema(
            identity,
            SCHEMA_PROVENANCE,
            SCHEMA_PROVENANCE_ATTEMPT,
        ),
        "agent_id": identity["agent_id"],
        "clone_root": canonical(args.clone),
        "repository": repository,
        "author": author,
        "frozen_root_sha": identity["frozen_root_sha"],
        "working_branch": identity["working_branch"],
        "status": "ready",
        "generated_at": identity.get("created_at"),
    }
    receipt.update(attempt_binding(identity))
    receipt["receipt_digest"] = canonical_digest(receipt, exclude_field="receipt_digest")
    write_json_exclusive_or_match(args.output, receipt, "provenance_write_failed")
    write_json_replace(provenance_path(args.clone), receipt)
    identity["source_url"] = remote_urls(args.clone, push=False)[0]
    identity["provenance_required"] = True
    identity["provenance_status"] = "ready"
    identity["provenance_receipt_digest"] = receipt["receipt_digest"]
    write_identity(args.clone, identity)
    return {
        "ok": True,
        "reason": "provenance_bound",
        "clone_root": canonical(args.clone),
        "canonical_repository": repository["canonical_repository"],
        "status": "ready",
        "provenance_path": args.output,
        "receipt_digest": receipt["receipt_digest"],
    }


def cmd_create(args: argparse.Namespace) -> dict:
    agent_id = args.agent_id
    if not agent_id or not AGENT_ID_RE.match(agent_id):
        raise ToolError(
            "agent_id_invalid",
            f"agent id {agent_id!r} must match {AGENT_ID_RE.pattern}",
            EXIT_USAGE,
        )
    delivery_attempt_id = getattr(args, "delivery_attempt_id", None)
    if not delivery_attempt_id:
        raise ToolError(
            "delivery_attempt_id_required",
            "new clones require a delivery attempt; v1 identities are compatibility-only",
            EXIT_USAGE,
        )
    if not AGENT_ID_RE.fullmatch(delivery_attempt_id):
        raise ToolError(
            "delivery_attempt_id_invalid",
            f"delivery attempt id {delivery_attempt_id!r} must match {AGENT_ID_RE.pattern}",
            EXIT_USAGE,
        )
    working_branch = f"agent/{agent_id}--{delivery_attempt_id}"
    branch_check = git(None, "check-ref-format", "--branch", working_branch)
    if branch_check.returncode != 0:
        raise ToolError(
            "agent_id_invalid",
            f"agent id {agent_id!r} does not form a valid Git branch",
            EXIT_USAGE,
        )

    dest = args.destination
    if os.path.lexists(dest):
        raise ToolError(
            "destination_collision",
            f"destination {dest} already exists; refusing every pre-existing path",
            EXIT_POLICY,
        )

    source = args.source
    transport_source = getattr(args, "transport_source", None)
    transport_mappings = parse_submodule_sources(
        list(getattr(args, "submodule_source", None) or [])
    )
    accelerated = transport_source is not None or bool(transport_mappings)
    if accelerated and not transport_source:
        raise ToolError(
            "transport_source_missing",
            "--submodule-source requires --transport-source",
            EXIT_USAGE,
        )
    if accelerated and os.path.isdir(source):
        raise ToolError(
            "transport_authority_local",
            "accelerated transport requires --source to be a non-directory explicit authority endpoint",
            EXIT_POLICY,
        )
    source_url = normalize_source(source)
    revision = args.revision
    source_revision_ref = revision
    revision_fetch_url = source
    transport_root_main_sha: str | None = None
    if accelerated:
        revision, source_revision_ref = resolve_transport_revision(source, revision)
        transport_root_main_sha = authority_ref(source, "refs/heads/main")
        transport_source = verify_local_transport_source(
            transport_source,
            source,
            revision,
            transport_root_main_sha,
            "root transport source",
        )
        revision_fetch_url = source
    elif os.path.isdir(source):
        upstream = git(source, "remote", "get-url", "origin")
        if upstream.returncode == 0 and upstream.stdout.strip():
            source_url = canonical_upstream(source, upstream.stdout.strip())
        if revision:
            remote_branch = origin_branch_name(revision)
            if remote_branch is not None:
                revision, source_revision_ref = resolve_upstream_branch(source_url, remote_branch)
                revision_fetch_url = source_url
            else:
                resolved = git(source, "rev-parse", "--verify", f"{revision}^{{commit}}")
                if resolved.returncode != 0:
                    raise ToolError(
                        "revision_checkout_failed",
                        f"cannot resolve revision {revision} in source: {resolved.stderr.strip()}",
                        EXIT_POLICY,
                    )
                revision = resolved.stdout.strip()
                symbolic = git(source, "rev-parse", "--symbolic-full-name", source_revision_ref)
                if symbolic.returncode == 0 and symbolic.stdout.strip():
                    source_revision_ref = symbolic.stdout.strip()

    remote_ref = f"refs/heads/{working_branch}"
    if accelerated:
        reject_authority_rewrite(source)
        attempt_probe = git_authority(
            "ls-remote", "--exit-code", "--heads", source, remote_ref
        )
    else:
        attempt_probe = git(
            None,
            "ls-remote",
            "--exit-code",
            "--heads",
            source_url,
            remote_ref,
            timeout=GIT_TIMEOUT_NETWORK_SECONDS,
        )
    if attempt_probe.returncode == 0:
        raise ToolError(
            "delivery_attempt_reused",
            f"delivery attempt branch already exists: {remote_ref}",
            EXIT_POLICY,
        )
    if attempt_probe.returncode != 2:
        raise ToolError(
            "delivery_attempt_lookup_failed",
            f"cannot prove delivery attempt uniqueness: {attempt_probe.stderr.strip()}",
            EXIT_POLICY,
        )

    destination_parent = os.path.dirname(os.path.abspath(dest)) or os.curdir
    if not os.path.isdir(destination_parent):
        raise ToolError(
            "destination_parent_missing",
            f"destination parent does not exist: {destination_parent}",
            EXIT_POLICY,
        )
    staging_root = tempfile.mkdtemp(prefix=f".{os.path.basename(dest)}.agent-clone-", dir=destination_parent)
    staging_clone = os.path.join(staging_root, "workspace")
    published = False

    clone_args = ["clone"]
    clone_source = transport_source if accelerated else source
    if os.path.isdir(clone_source):
        # Force a full copy: no hardlinks, no alternates, no dependence on the
        # human Workspace as a persistent Git alternate.
        clone_args.append("--no-local")
    clone_args += [clone_source, staging_clone]
    failure = None
    cleanup_failure = None
    try:
        # 整仓克隆有独立预算(见 GIT_CLONE_ROOT_TIMEOUT_SECONDS); 同一常量族里其余
        # 两处 60s 是 ls-remote 探针与单 revision fetch, 语义不同, 保持不变。
        proc = git(None, *clone_args, timeout=GIT_CLONE_ROOT_TIMEOUT_SECONDS)
        if proc.returncode != 0:
            raise ToolError(
                "clone_failed",
                f"git clone failed (exit {proc.returncode}): {proc.stderr.strip()}",
                EXIT_POLICY,
            )

        # Fail closed if a clone still emitted an alternates pointer.
        alt = os.path.join(git_common_dir(staging_clone), "objects", "info", "alternates")
        if os.path.exists(alt) and os.path.getsize(alt) > 0:
            raise ToolError(
                "alternates_emitted",
                f"clone emitted persistent alternates at {alt}",
                EXIT_POLICY,
            )

        if revision:
            object_probe = git(staging_clone, "cat-file", "-e", f"{revision}^{{commit}}")
            if object_probe.returncode != 0 and os.path.isdir(clone_source):
                fetch = git(
                    staging_clone,
                    "fetch",
                    "--no-tags",
                    revision_fetch_url,
                    source_revision_ref,
                    timeout=GIT_TIMEOUT_NETWORK_SECONDS,
                )
                if fetch.returncode != 0:
                    raise ToolError(
                        "revision_checkout_failed",
                        f"cannot fetch source revision {source_revision_ref}: {fetch.stderr.strip()}",
                        EXIT_POLICY,
                    )
            proc = git(staging_clone, "checkout", revision)
            if proc.returncode != 0:
                raise ToolError(
                    "revision_checkout_failed",
                    f"cannot checkout revision {revision}: {proc.stderr.strip()}",
                    EXIT_POLICY,
                )

        proc = git(staging_clone, "switch", "-c", working_branch)
        if proc.returncode != 0:
            raise ToolError(
                "agent_branch_failed",
                f"cannot create private branch {working_branch}: {proc.stderr.strip()}",
                EXIT_POLICY,
            )

        if accelerated or source_url != normalize_source(source):
            proc = git(staging_clone, "remote", "set-url", "origin", source_url)
            if proc.returncode != 0:
                raise ToolError(
                    "origin_rebind_failed",
                    f"cannot bind clone origin to source upstream: {proc.stderr.strip()}",
                    EXIT_POLICY,
                )
            if accelerated:
                proc = git(staging_clone, "remote", "set-url", "--push", "origin", source_url)
                if proc.returncode != 0:
                    raise ToolError(
                        "origin_rebind_failed",
                        f"cannot bind clone push origin to authority: {proc.stderr.strip()}",
                        EXIT_POLICY,
                    )

        requested_submodules = sorted(set(getattr(args, "submodule", None) or []))
        requested_profile = getattr(args, "profile", None)
        identity_profile = requested_profile or ("custom" if requested_submodules else None)
        all_gitlinks = gitlinks(staging_clone)
        unknown_submodules = sorted(set(requested_submodules) - set(all_gitlinks))
        if unknown_submodules:
            raise ToolError(
                "submodule_unknown",
                f"requested paths are not root gitlinks: {unknown_submodules}",
                EXIT_POLICY,
            )
        if requested_profile:
            initialize_paths = resolve_submodule_profile(requested_profile, all_gitlinks)
        elif requested_submodules:
            initialize_paths = requested_submodules
        elif args.no_submodules:
            initialize_paths = []
        else:
            initialize_paths = sorted(all_gitlinks)

        transport_children: list[dict[str, str]] = []
        child_authorities: dict[str, str] = {}
        if accelerated:
            if set(transport_mappings) != set(initialize_paths):
                raise ToolError(
                    "submodule_source_set_mismatch",
                    "accelerated transport mappings must exactly match selected root gitlinks",
                    EXIT_POLICY,
                    {
                        "expected": sorted(initialize_paths),
                        "provided": sorted(transport_mappings),
                    },
                )
            configured_origins = expected_submodule_origins(staging_clone)
            for path in initialize_paths:
                authority = configured_origins.get(path)
                if authority is None:
                    raise ToolError(
                        "submodule_authority_missing",
                        f"tracked .gitmodules lacks authority for {path}",
                        EXIT_POLICY,
                    )
                reject_authority_rewrite(authority)
                remote_main_sha = authority_ref(authority, "refs/heads/main")
                local_source = verify_local_transport_source(
                    transport_mappings[path],
                    authority,
                    all_gitlinks[path],
                    remote_main_sha,
                    f"submodule transport source {path}",
                )
                child_authorities[path] = authority
                transport_children.append(
                    {
                        "path": path,
                        "authority_digest": hashlib.sha256(_authority_endpoint(authority).encode()).hexdigest(),
                        "source_path_digest": hashlib.sha256(local_source.encode()).hexdigest(),
                        "pinned_sha": all_gitlinks[path],
                        "remote_main_sha": remote_main_sha,
                    }
                )

        if initialize_paths:
            # Initialize only the selected root gitlinks. Do not recurse
            # into nested workspace mirrors: a submodule may itself contain the
            # entire project graph, causing scripts/scripts/... expansion.
            if accelerated:
                for path in initialize_paths:
                    local_uri = Path(transport_mappings[path]).resolve().as_uri()
                    proc = git(
                        staging_clone,
                        "-c",
                        "protocol.file.allow=always",
                        "-c",
                        f"url.{local_uri}.insteadOf={child_authorities[path]}",
                        "submodule",
                        "update",
                        "--init",
                        "--",
                        path,
                        timeout=GIT_SUBMODULE_TIMEOUT_SECONDS,
                    )
                    if proc.returncode != 0:
                        raise ToolError(
                            "submodule_init_failed",
                            f"submodule init failed for mapped {path}: {proc.stderr.strip()}",
                            EXIT_POLICY,
                        )
            else:
                # 2026-09-30: 原先把全部 initialize_paths 塞进**一条** submodule update,
                # 却只给 GIT_TIMEOUT_NETWORK_SECONDS (默认 60s) 的预算 —— 而该常量原本是
                # 给单次网络操作 (ls-remote / 单个 clone) 用的。governance 剖面一次要克隆
                # agora+cockpit+ecos+omo 共约 834MB / 2755 commits, 单机 60s 必然超时,
                # 实测导致 onboard 间歇性失败 (2026-09-28 两次、09-29 两次)。
                # 改为逐个子模块克隆: 每个都有独立预算, 且失败时能精确归因到具体路径 ——
                # 与上方 transport 映射分支的既有范式一致。
                for path in initialize_paths:
                    proc = git(
                        staging_clone,
                        "-c",
                        "protocol.file.allow=always",
                        "submodule",
                        "update",
                        "--init",
                        "--",
                        path,
                        timeout=GIT_SUBMODULE_TIMEOUT_SECONDS,
                    )
                    if proc.returncode != 0:
                        raise ToolError(
                            "submodule_init_failed",
                            f"submodule init failed for {path}: {proc.stderr.strip()}",
                            EXIT_POLICY,
                        )
            for path in initialize_paths:
                pinned_sha = all_gitlinks[path]
                initialized, child_head, child_origin, clean = submodule_state(staging_clone, path)
                if (
                    not initialized
                    or child_head != pinned_sha
                    or not clean
                    or (accelerated and child_origin != child_authorities[path])
                ):
                    raise ToolError(
                        "submodule_init_incomplete",
                        f"submodule {path} did not reach a clean pinned checkout",
                        EXIT_POLICY,
                    )
        for path in sorted(set(all_gitlinks) - set(initialize_paths)):
            initialized, _child_head, _origin, _clean = submodule_state(staging_clone, path)
            if initialized:
                raise ToolError(
                    "submodule_init_unrequested",
                    f"submodule {path} initialized outside the requested set",
                    EXIT_POLICY,
                )
        submodules_initialized = len(initialize_paths) == len(all_gitlinks)

        # Clone-local hook activation must succeed before the clone is declared ready.
        if os.path.isfile(os.path.join(staging_clone, ".githooks", "pre-commit")):
            proc = git(staging_clone, "config", "core.hooksPath", ".githooks")
            if proc.returncode != 0:
                raise ToolError(
                    "hook_activation_failed",
                    f"cannot set core.hooksPath: {proc.stderr.strip()}",
                    EXIT_POLICY,
                )

        frozen_sha = root_head(staging_clone)
        transport_block = None
        if accelerated:
            verify_accelerated_clone(
                staging_clone,
                source_url,
                revision,
                child_authorities,
                all_gitlinks,
            )
            transport_block = build_transport_block(
                source_url,
                transport_source,
                revision,
                transport_root_main_sha,
                transport_children,
            )
        reinstall_ok, reinstall_msg = reinstall_path_dependencies(staging_clone)
        if not reinstall_ok:
            # MEDIUM decision (recorded, tested in
            # tests/test_agent_clone_hardening.py::TestDegradedReinstallDecision):
            # a degraded uv path-dependency reinstall is best-effort and does
            # NOT block ready:True.  Rationale: the clone's git bindings (pins,
            # origins, cleanliness) are already verified above; a stale local
            # wheel affects only the runtime venv, which the worker can repair
            # with an explicit uv sync.  Failing closed here would turn every
            # transient uv/network hiccup into a lost delivery attempt.
            warnings.warn(f"uv sync --reinstall-package warning: {reinstall_msg}")
        identity = {
            "schema": SCHEMA_IDENTITY_ATTEMPT if delivery_attempt_id else SCHEMA_IDENTITY,
            "agent_id": agent_id,
            "canonical_root": canonical(dest),
            "source_url": source_url,
            "frozen_root_sha": frozen_sha,
            "working_branch": working_branch,
            "ready": True,
            "requested_revision": source_revision_ref,
            "dependency_reinstall_status": "pass" if reinstall_ok else "degraded",
            "dependency_reinstall_message": reinstall_msg,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        if delivery_attempt_id is not None:
            identity["actor_id"] = agent_id
            identity["delivery_attempt_id"] = delivery_attempt_id
        if identity_profile:
            identity["profile"] = identity_profile
            identity["required_submodules"] = initialize_paths
        if identity_profile in {"governance", "full", GOVERNANCE_AETHERFORGE_PROFILE}:
            identity["provenance_required"] = True
            identity["provenance_status"] = "unbound"
        if transport_block is not None:
            identity["transport"] = transport_block
        write_identity(staging_clone, identity)
        atomic_publish_no_replace(staging_clone, dest)
        published = True
    except ToolError as exc:
        failure = exc
    except Exception as exc:
        failure = ToolError(
            "internal_error",
            f"{type(exc).__name__}: {exc}",
            EXIT_USAGE,
        )
    finally:
        try:
            shutil.rmtree(staging_root)
        except OSError as exc:
            cleanup_failure = exc

    if failure is not None:
        if cleanup_failure is not None:
            failure.details.update(
                {
                    "cleanup_reason": type(cleanup_failure).__name__,
                    "residual_resources": [canonical(staging_root)],
                }
            )
        raise failure
    if cleanup_failure is not None:
        raise ToolError(
            "staging_cleanup_failed",
            f"clone was published but staging cleanup failed: {cleanup_failure}",
            EXIT_POLICY,
            {
                "cleanup_reason": type(cleanup_failure).__name__,
                "publication_state": "published_cleanup_unconfirmed",
                "published_resource": canonical(dest),
                "residual_resources": [canonical(staging_root)],
            },
        )

    if not published:
        raise ToolError("clone_failed", "clone was not published", EXIT_POLICY)
    identity_file = identity_path(dest)

    result = {
        "ok": True,
        "reason": "clone_created",
        "agent_id": agent_id,
        "clone_root": canonical(dest),
        "source_url": identity["source_url"],
        "frozen_root_sha": frozen_sha,
        "working_branch": working_branch,
        "profile": identity_profile,
        "submodules_initialized": submodules_initialized,
        "initialized_submodules": initialize_paths,
        "identity_file": identity_file,
        "reinstall_status": "ok" if reinstall_ok else "warning",
        "reinstall_message": reinstall_msg,
    }
    if transport_block is not None:
        result["transport"] = transport_block
    if delivery_attempt_id is not None:
        result["actor_id"] = agent_id
        result["delivery_attempt_id"] = delivery_attempt_id
    return result


def managed_python_probe(repo_root: str, profile: str) -> tuple[dict, dict | None]:
    """Run the tracked managed-Python probe and return a receipt-safe check."""
    runner = os.path.join(repo_root, "bin", "gac", "managed-python")
    if not os.path.isfile(runner) or not os.access(runner, os.X_OK):
        return (
            {
                "status": "degraded",
                "required": True,
                "detail": "tracked managed-python runner is missing or not executable",
            },
            None,
        )
    try:
        proc = subprocess.run(
            [runner, "probe", "--profile", profile, "--json"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
            timeout=MANAGED_PYTHON_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        # 2026-09-30 系统性审计 (第 5 例): 与 workflow_entrypoint_check **同一个错误**,
        # 且就在其上方 40 行 —— TimeoutExpired 与 OSError 被合并成 required:True。
        # 超时同样是「机器忙」而非「运行时坏了」; 它写入
        # checks["managed_python_stdlib"|"_pyyaml"] (required:True), 于是同一条路径复现
        # 同一个后果: readiness=degraded -> claim 校验拒绝 (clone_identity_required)
        # -> integrate 阻塞。
        return (
            {
                "status": "unverified",
                "required": False,
                "detail": (
                    f"managed-python probe timed out after {MANAGED_PYTHON_TIMEOUT_SECONDS}s "
                    f"(indeterminate, not a failure): {str(exc)[:160]}"
                ),
            },
            None,
        )
    except OSError as exc:
        # 进程根本起不来 —— 运行时真的缺失, 保留 required
        return ({"status": "degraded", "required": True, "detail": str(exc)[:240]}, None)
    if proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}"
        return ({"status": "degraded", "required": True, "detail": detail[:240]}, None)
    try:
        receipt = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return (
            {
                "status": "degraded",
                "required": True,
                "detail": "managed-python emitted invalid JSON",
            },
            None,
        )
    if receipt.get("schema") != "managed-python-runtime-receipt/v1":
        return (
            {
                "status": "degraded",
                "required": True,
                "detail": "managed-python receipt schema mismatch",
            },
            None,
        )
    return ({"status": "pass", "required": True}, receipt)


def workflow_entrypoint_check(repo_root: str) -> dict:
    """Execute the workflow status seam without mutating workflow state."""
    runner = os.path.join(repo_root, "bin", "gac", "managed-python")
    entrypoint = os.path.join(repo_root, "bin", "agent-workflow.py")
    try:
        proc = subprocess.run(
            [runner, "run", "--profile", "pyyaml", "--", entrypoint, "status", "--json"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
            timeout=ENTRYPOINT_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        # 2026-09-30 系统性审计 (第 4 例): **超时是「不可判定」, 不是「坏了」**。
        # 该检查实测 5.1s(clone) ~ 18.5s(主工作区, 6+ 并发 agent), 负载更高时会超过预算,
        # 于是被记为 degraded -> identity.ready=False -> claim 校验拒绝
        # (clone_identity_required) -> integrate 阻塞。即「机器忙」被当成了「clone 坏」。
        # 与 submodule-reachability-gate 的 _fetch_verdict 同一哲学: 不可判定不得阻断。
        # 预算同时改为可调 (AGENT_CLONE_ENTRYPOINT_TIMEOUT), 与本文件其他超时一致。
        return {
            "status": "unverified",
            "required": False,
            "detail": (
                f"entrypoint check timed out after {ENTRYPOINT_TIMEOUT_SECONDS}s "
                f"(indeterminate, not a failure): {str(exc)[:160]}"
            ),
        }
    except OSError as exc:
        # 连进程都起不来 —— 这是真的坏了, 保留 required
        return {"status": "degraded", "required": True, "detail": str(exc)[:240]}
    if proc.returncode == 0:
        try:
            payload = json.loads(proc.stdout)
        except json.JSONDecodeError:
            payload = {}
        if payload.get("ok") is True:
            return {"status": "pass", "required": True}
        return {
            "status": "degraded",
            "required": True,
            "detail": "workflow status did not emit an ok JSON receipt",
        }
    detail = proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}"
    return {"status": "degraded", "required": True, "detail": detail[:240]}


def verify_aetherforge_profile(repo_root: str, identity: dict, entries: list[dict]) -> None:
    """Revalidate fixed-five writers against their frozen Git graph and receipt.

    This opt-in profile cannot inherit the legacy guard's advisory treatment
    of extra initialized children or accept matching index/child drift. Root
    commits may advance normally while the selected child identities stay bound.
    """
    required = list(GOVERNANCE_AETHERFORGE_SUBMODULES)
    live_links = gitlinks(repo_root)
    initialized = sorted(path for path in live_links if submodule_state(repo_root, path)[0])
    if initialized != required:
        raise ToolError(
            "profile_initialization_mismatch",
            "governance-aetherforge requires exactly its five initialized root gitlinks",
            EXIT_POLICY,
        )
    status = git_isolated(repo_root, "status", "--porcelain", "--untracked-files=all")
    if status.returncode != 0 or status.stdout.strip():
        raise ToolError("root_dirty", "fixed-five writer requires a clean root", EXIT_POLICY)
    frozen = identity.get("frozen_root_sha", "")
    tree = git_isolated(repo_root, "ls-tree", "-r", "-z", frozen)
    modules = git_isolated(repo_root, "config", "--blob", f"{frozen}:.gitmodules",
                           "--get-regexp", r"^submodule\..*\.(path|url)$")
    frozen_links = {}
    for row in tree.stdout.split("\0"):
        meta, sep, path = row.partition("\t")
        parts = meta.split()
        if sep and len(parts) == 3 and parts[0] == "160000":
            frozen_links[path] = parts[2]
    sections: dict[str, dict[str, str]] = {}
    for row in modules.stdout.splitlines():
        key, sep, value = row.partition(" ")
        if sep and key.startswith("submodule."):
            section, field = key[len("submodule."):].rsplit(".", 1)
            sections.setdefault(section, {})[field] = value.strip()
    frozen_origins = {row["path"]: row["url"] for row in sections.values()
                      if row.get("path") and row.get("url")}
    if (tree.returncode != 0 or modules.returncode != 0
            or identity.get("required_submodules") != required
            or [entry.get("path") for entry in entries] != required):
        raise ToolError("clone_readiness_mismatch", "fixed-five profile binding is invalid", EXIT_POLICY)
    configured = expected_submodule_origins(repo_root)
    for path, entry in zip(required, entries):
        expected = frozen_origins.get(path, "")
        # Fixed authority bindings must be absolute; do not resolve a relative
        # URL through mutable clone-local config as a new source of authority.
        absolute_origin = os.path.isabs(expected) or "://" in expected or expected.startswith("git@")
        initialized_child, head, origin, clean = submodule_state(repo_root, path)
        if (not absolute_origin or not initialized_child or not clean
                or not frozen_links.get(path)
                or live_links.get(path) != frozen_links[path]
                or head != frozen_links[path]
                or entry.get("pinned_sha") != frozen_links[path]
                or entry.get("child_head") != head
                or normalize_source(entry.get("origin") or "") != normalize_source(expected)
                or normalize_source(configured.get(path, "")) != normalize_source(expected)
                or normalize_source(origin or "") != normalize_source(expected)
                or any(normalize_source(url) != normalize_source(expected)
                       for push in (False, True) for url in remote_urls(os.path.join(repo_root, path), push=push))):
            raise ToolError(
                "clone_readiness_mismatch",
                f"fixed-five submodule {path} differs from its frozen identity",
                EXIT_POLICY,
            )


def verify_aetherforge_guard_profile_binding(repo_root: str, identity: dict) -> None:
    """Reject AF5 selector removal before considering the legacy guard path."""
    try:
        with open(readiness_path(repo_root), encoding="utf-8") as fh:
            receipt = json.load(fh)
        receipt_profile = receipt.get("profile") if isinstance(receipt, dict) else None
    except (OSError, json.JSONDecodeError):
        # Legacy identities do not require a readiness receipt. Any AF5 marker
        # below still makes an absent or unreadable receipt fail closed.
        receipt_profile = None
    bindings = (identity.get("profile"), identity.get("readiness_profile"), receipt_profile)
    if GOVERNANCE_AETHERFORGE_PROFILE in bindings and bindings != (
        GOVERNANCE_AETHERFORGE_PROFILE,
        GOVERNANCE_AETHERFORGE_PROFILE,
        GOVERNANCE_AETHERFORGE_PROFILE,
    ):
        raise ToolError(
            "clone_readiness_mismatch",
            "fixed-five profile selectors and readiness binding disagree",
            EXIT_POLICY,
        )


def profile_provenance_required(identity: dict) -> bool:
    if identity.get("profile") == GOVERNANCE_AETHERFORGE_PROFILE:
        if identity.get("provenance_required") is not True:
            raise ToolError("clone_provenance_missing", "fixed-five writer requires provenance", EXIT_POLICY)
        return True
    return identity.get("provenance_required") is True


def cmd_readiness(args: argparse.Namespace) -> dict:
    """Verify a named-profile clone and publish a canonical readiness receipt."""
    cmd_verify(argparse.Namespace(clone=args.clone, manifest=args.manifest))
    identity = read_identity(args.clone)
    profile = identity.get("profile")
    if profile not in READINESS_PROFILES:
        raise ToolError(
            "readiness_profile_missing",
            "clone identity does not bind a named submodule profile",
            EXIT_POLICY,
        )
    try:
        with open(args.manifest, encoding="utf-8") as fh:
            manifest = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise ToolError("manifest_unreadable", str(exc), EXIT_POLICY) from exc

    links = {entry["path"]: entry["pinned_sha"] for entry in manifest["repositories"]}
    if profile == "custom":
        required_paths = sorted(identity.get("required_submodules") or [])
        missing = sorted(set(required_paths) - set(links))
        if not required_paths or missing:
            raise ToolError(
                "readiness_profile_missing",
                f"custom profile has invalid required submodules: {missing or required_paths}",
                EXIT_POLICY,
            )
    else:
        required_paths = resolve_submodule_profile(profile, links)
    by_path = {entry["path"]: entry for entry in manifest["repositories"]}
    configured_origins = expected_submodule_origins(args.clone)
    required_submodules = []
    for path in required_paths:
        entry = by_path[path]
        expected_origin = configured_origins.get(path)
        if expected_origin is None or normalize_source(entry.get("origin") or "") != normalize_source(
            expected_origin
        ):
            raise ToolError(
                "profile_origin_mismatch",
                f"submodule {path} origin does not match tracked .gitmodules",
                EXIT_POLICY,
                {
                    "path": path,
                    "expected_origin": redact_remote(expected_origin),
                    "actual_origin": redact_remote(entry.get("origin")),
                },
            )
        required_submodules.append(
            {
                **entry,
                "origin": redact_remote(entry.get("origin")),
                "expected_origin": redact_remote(expected_origin),
            }
        )
    initialized_submodules = sorted(
        entry["path"] for entry in manifest["repositories"] if entry.get("initialized")
    )
    if initialized_submodules != required_paths:
        raise ToolError(
            "profile_initialization_mismatch",
            f"profile {profile} requires {required_paths}, initialized {initialized_submodules}",
            EXIT_POLICY,
        )

    provenance_receipt = None
    if profile_provenance_required(identity):
        provenance_receipt = verify_clone_provenance(args.clone, identity)

    if profile == GOVERNANCE_AETHERFORGE_PROFILE:
        verify_aetherforge_profile(args.clone, identity, required_submodules)

    checks: dict[str, dict] = {
        "root_repository": {"status": "pass", "required": True},
        "profile_submodules": {"status": "pass", "required": True},
        "manifest": {"status": "pass", "required": True},
        "hooks": {
            "status": "pass" if manifest.get("hooks_path") == ".githooks" else "degraded",
            "required": True,
        },
        "dependencies": {
            "status": identity.get("dependency_reinstall_status", "degraded"),
            "required": True,
            "detail": identity.get("dependency_reinstall_message", "dependency status missing"),
        },
    }
    if provenance_receipt is not None:
        checks["clone_provenance"] = {
            "status": "pass",
            "required": True,
            "receipt_digest": provenance_receipt["receipt_digest"],
        }
    managed_python: dict[str, dict] = {}
    stdlib_check, stdlib_receipt = managed_python_probe(args.clone, "stdlib")
    checks["managed_python_stdlib"] = stdlib_check
    if stdlib_receipt is not None:
        managed_python["stdlib"] = stdlib_receipt

    if profile in {"governance", "full", GOVERNANCE_AETHERFORGE_PROFILE}:
        pyyaml_check, pyyaml_receipt = managed_python_probe(args.clone, "pyyaml")
        checks["managed_python_pyyaml"] = pyyaml_check
        if pyyaml_receipt is not None:
            managed_python["pyyaml"] = pyyaml_receipt
        checks["workflow_entrypoint"] = workflow_entrypoint_check(args.clone)
    else:
        checks["writer_admission"] = {
            "status": "degraded",
            "required": True,
            "detail": f"{profile} profile is intentionally read-only and cannot admit a writer",
        }

    degraded = sorted(
        check_id
        for check_id, check in checks.items()
        if check.get("required") and check.get("status") != "pass"
    )
    status = "ready" if not degraded else "degraded"
    receipt = {
        "schema": expected_artifact_schema(
            identity,
            SCHEMA_READINESS,
            SCHEMA_READINESS_ATTEMPT,
        ),
        "profile_schema": SCHEMA_SUBMODULE_PROFILE,
        "profile_version": 1,
        "profile": profile,
        "agent_id": identity["agent_id"],
        "clone_root": canonical(args.clone),
        "source_url": redact_remote(identity["source_url"]),
        "requested_revision": identity.get("requested_revision"),
        "root_head_sha": manifest["root_head_sha"],
        "working_branch": identity["working_branch"],
        "required_submodules": required_submodules,
        "initialized_submodules": initialized_submodules,
        "managed_python": managed_python,
        "checks": checks,
        "degraded_checks": degraded,
        "status": status,
        "generated_at": identity["created_at"],
    }
    receipt.update(attempt_binding(identity))
    if identity.get("transport") is not None:
        receipt["transport"] = identity["transport"]
    receipt["receipt_digest"] = canonical_digest(receipt, exclude_field="receipt_digest")
    write_json_exclusive_or_match(args.output, receipt, "readiness_write_failed")
    write_json_replace(readiness_path(args.clone), receipt)
    identity["readiness_profile"] = profile
    identity["readiness_status"] = status
    identity["readiness_receipt_digest"] = receipt["receipt_digest"]
    identity["ready"] = status == "ready"
    write_identity(args.clone, identity)
    result = {
        "ok": True,
        "reason": "readiness_generated",
        "clone_root": canonical(args.clone),
        "profile": profile,
        "status": status,
        "degraded_checks": degraded,
        "readiness_path": args.output,
        "receipt_digest": receipt["receipt_digest"],
    }
    if identity.get("transport") is not None:
        result["transport"] = identity["transport"]
    return result


# ---------------------------------------------------------------------------
# manifest / verify
# ---------------------------------------------------------------------------


def build_manifest(repo_root: str) -> dict:
    identity = read_identity(repo_root)
    if identity.get("ready") is not True:
        raise ToolError(
            "identity_not_ready",
            "clone identity is not ready; refusing manifest generation",
            EXIT_POLICY,
        )
    expected_root = canonical(repo_root)
    if identity["canonical_root"] != expected_root:
        raise ToolError(
            "identity_root_mismatch",
            f"clone moved: identity root {identity['canonical_root']} != {expected_root}",
            EXIT_POLICY,
        )

    links = gitlinks(repo_root)
    entries = []
    for path in sorted(links):
        initialized, head, origin, clean = submodule_state(repo_root, path)
        if initialized and not clean:
            raise ToolError(
                "child_dirty",
                f"initialized submodule {path} is dirty",
                EXIT_POLICY,
            )
        entries.append(
            {
                "path": path,
                "pinned_sha": links[path],
                "initialized": initialized,
                "child_head": head,
                "origin": origin,
                "clean": clean,
            }
        )
    root_status = git(repo_root, "status", "--porcelain")
    if root_status.returncode != 0:
        raise ToolError("not_a_repository", root_status.stderr.strip(), EXIT_POLICY)

    # root_dirty 忽略 untracked 的孤儿仓库目录 (?? dir/, 主仓未登记 gitlink 的
    # 独立仓库如 c2g/gbrain/kairon), 但 untracked 单文件 (?? file.txt) 仍视为
    # dirty — 那是意外残留, 不是合法拓扑 (BET-Y1Q3-T1-07).
    tracked_changes = [
        line
        for line in root_status.stdout.splitlines()
        if line.strip() and not (line.startswith("?? ") and line.rstrip().endswith("/"))
    ]
    if tracked_changes:
        raise ToolError("root_dirty", "root repository has uncommitted changes", EXIT_POLICY)

    branch, detached = branch_state(repo_root)
    hooks_proc = git(repo_root, "config", "--get", "core.hooksPath")
    hooks_path = hooks_proc.stdout.strip() if hooks_proc.returncode == 0 else None
    manifest = {
        "schema": expected_artifact_schema(
            identity,
            SCHEMA_MANIFEST,
            SCHEMA_MANIFEST_ATTEMPT,
        ),
        "agent_id": identity["agent_id"],
        "canonical_root": expected_root,
        "origin_url": identity["source_url"],
        "root_head_sha": root_head(repo_root),
        "branch": branch,
        "detached": detached,
        "hooks_path": hooks_path,
        "repositories": entries,
    }
    manifest.update(attempt_binding(identity))
    manifest["manifest_digest"] = canonical_digest(manifest, exclude_field="manifest_digest")
    return manifest


def cmd_manifest(args: argparse.Namespace) -> dict:
    manifest = build_manifest(args.clone)
    write_json_exclusive(args.output, manifest, "manifest_write_failed")
    return {
        "ok": True,
        "reason": "manifest_generated",
        "clone_root": canonical(args.clone),
        "manifest_path": args.output,
        "manifest_digest": manifest["manifest_digest"],
        "root_head_sha": manifest["root_head_sha"],
    }


def cmd_verify(args: argparse.Namespace) -> dict:
    try:
        with open(args.manifest, encoding="utf-8") as fh:
            manifest = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise ToolError(
            "manifest_unreadable",
            f"cannot read manifest {args.manifest}: {exc}",
            EXIT_POLICY,
        ) from exc
    if manifest.get("schema") not in {SCHEMA_MANIFEST, SCHEMA_MANIFEST_ATTEMPT}:
        raise ToolError(
            "manifest_schema_mismatch",
            f"unexpected manifest schema {manifest.get('schema')!r}",
            EXIT_POLICY,
        )
    stored = manifest.get("manifest_digest")
    recomputed = canonical_digest(manifest, exclude_field="manifest_digest")
    if stored != recomputed:
        raise ToolError(
            "manifest_digest_mismatch",
            f"manifest digest mismatch: stored {stored} != recomputed {recomputed}",
            EXIT_POLICY,
        )

    identity = read_identity(args.clone)
    expected_manifest_schema = expected_artifact_schema(
        identity,
        SCHEMA_MANIFEST,
        SCHEMA_MANIFEST_ATTEMPT,
    )
    if identity.get("ready") is not True:
        raise ToolError("identity_mismatch", "stored identity is not marked ready", EXIT_POLICY)
    if manifest.get("schema") != expected_manifest_schema or any(
        manifest.get(key) != value for key, value in attempt_binding(identity).items()
    ):
        raise ToolError(
            "identity_mismatch",
            "manifest delivery attempt does not match clone identity",
            EXIT_POLICY,
        )
    if identity["agent_id"] != manifest.get("agent_id"):
        raise ToolError(
            "identity_mismatch",
            "identity agent_id does not match manifest",
            EXIT_POLICY,
        )
    if identity["canonical_root"] != manifest.get("canonical_root"):
        raise ToolError(
            "identity_mismatch",
            "identity canonical_root does not match manifest",
            EXIT_POLICY,
        )
    if identity["source_url"] != manifest.get("origin_url"):
        raise ToolError(
            "identity_mismatch",
            "identity source_url does not match manifest origin_url",
            EXIT_POLICY,
        )
    if identity.get("working_branch") != manifest.get("branch"):
        raise ToolError(
            "identity_mismatch",
            "identity working_branch does not match manifest branch",
            EXIT_POLICY,
        )
    origin_proc = git(args.clone, "config", "--get", "remote.origin.url")
    live_origin = origin_proc.stdout.strip() if origin_proc.returncode == 0 else None
    if live_origin is None or normalize_source(live_origin) != manifest.get("origin_url"):
        raise ToolError(
            "origin_drift",
            f"live origin {live_origin!r} != manifest {manifest.get('origin_url')!r}",
            EXIT_POLICY,
        )
    if canonical(args.clone) != manifest.get("canonical_root"):
        raise ToolError(
            "root_moved",
            f"clone root moved: {canonical(args.clone)} != {manifest.get('canonical_root')}",
            EXIT_POLICY,
        )

    head = root_head(args.clone)
    if head != manifest["root_head_sha"]:
        raise ToolError(
            "root_sha_mismatch",
            f"root HEAD {head} != manifest {manifest['root_head_sha']}",
            EXIT_POLICY,
        )

    root_status = git(args.clone, "status", "--porcelain")
    if root_status.returncode != 0:
        raise ToolError("root_dirty", "cannot check root cleanliness", EXIT_POLICY)
    # 忽略 untracked 孤儿仓库目录 (?? dir/), 文件型 untracked 仍拒绝 (BET-Y1Q3-T1-07).
    tracked_changes = [
        line
        for line in root_status.stdout.splitlines()
        if line.strip() and not (line.startswith("?? ") and line.rstrip().endswith("/"))
    ]
    if tracked_changes:
        raise ToolError("root_dirty", "root repository is dirty", EXIT_POLICY)

    hooks_proc = git(args.clone, "config", "--get", "core.hooksPath")
    live_hooks = hooks_proc.stdout.strip() if hooks_proc.returncode == 0 else None
    expected_hooks = manifest.get("hooks_path")
    if live_hooks != expected_hooks:
        raise ToolError(
            "hooks_path_drift",
            f"core.hooksPath {live_hooks} != manifest {expected_hooks}",
            EXIT_POLICY,
        )
    if expected_hooks:
        hook_file = os.path.join(args.clone, expected_hooks, "pre-commit")
        if not os.path.isfile(hook_file):
            raise ToolError(
                "hooks_path_drift",
                f"hook file {hook_file} is missing",
                EXIT_POLICY,
            )

    links = gitlinks(args.clone)
    expected = {e["path"]: e["pinned_sha"] for e in manifest.get("repositories", [])}
    if links != expected:
        raise ToolError(
            "gitlink_drift",
            f"gitlinks differ: current {links} != manifest {expected}",
            EXIT_POLICY,
        )

    checks = [
        {"check": "root_sha", "pass": True},
        {"check": "root_clean", "pass": True},
    ]
    for entry in manifest.get("repositories", []):
        path = entry["path"]
        initialized, child_head, child_origin, clean = submodule_state(args.clone, path)
        if entry.get("initialized"):
            if not initialized:
                raise ToolError(
                    "child_initialization_drift",
                    f"submodule {path} expected initialized",
                    EXIT_POLICY,
                )
            if child_head != entry.get("child_head"):
                raise ToolError(
                    "child_head_drift",
                    f"submodule {path} HEAD {child_head} != manifest {entry.get('child_head')}",
                    EXIT_POLICY,
                )
            if child_origin != entry.get("origin"):
                raise ToolError(
                    "child_origin_drift",
                    f"submodule {path} origin {child_origin!r} != manifest {entry.get('origin')!r}",
                    EXIT_POLICY,
                )
            if not clean:
                raise ToolError("child_dirty", f"submodule {path} is dirty", EXIT_POLICY)
            checks.append({"check": "child_head", "path": path, "pass": True})
        elif initialized:
            raise ToolError(
                "child_initialization_drift",
                f"submodule {path} expected uninitialized",
                EXIT_POLICY,
            )

    return {
        "ok": True,
        "reason": "verified",
        "clone_root": canonical(args.clone),
        "root_head_sha": head,
        "checks": checks,
    }


# ---------------------------------------------------------------------------
# transfer (verification only)
# ---------------------------------------------------------------------------


def transfer_git(repo_root: str, *args: str) -> subprocess.CompletedProcess:
    """Run a transfer probe with every caller-controlled repository scope removed."""
    return git_isolated(repo_root, *args)


def transfer_git_common_dir(repo_root: str) -> str:
    proc = transfer_git(repo_root, "rev-parse", "--git-common-dir")
    if proc.returncode != 0:
        raise ToolError("transfer_not_a_repository", f"{repo_root} is not a repository")
    common_dir = proc.stdout.strip()
    if not os.path.isabs(common_dir):
        common_dir = os.path.join(repo_root, common_dir)
    return canonical(common_dir)


def read_transfer_identity(repo_root: str) -> dict:
    """Read identity via an isolated common-dir lookup, never ambient Git scope."""
    path = os.path.join(transfer_git_common_dir(repo_root), IDENTITY_FILENAME)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise ToolError("identity_invalid", f"cannot read clone identity {path}: {exc}", EXIT_POLICY) from exc
    return validate_clone_identity(data)


def transfer_root_head(repo_root: str) -> str:
    proc = transfer_git(repo_root, "rev-parse", "HEAD")
    if proc.returncode != 0:
        raise ToolError("transfer_not_a_repository", f"{repo_root} is not a repository")
    return proc.stdout.strip()


def transfer_branch_state(repo_root: str) -> tuple[str | None, bool]:
    proc = transfer_git(repo_root, "symbolic-ref", "--short", "-q", "HEAD")
    if proc.returncode == 0 and proc.stdout.strip():
        return proc.stdout.strip(), False
    return None, True


def transfer_is_ancestor(repo_root: str, ancestor: str, descendant: str) -> bool:
    return transfer_git(repo_root, "merge-base", "--is-ancestor", ancestor, descendant).returncode == 0


def transfer_root_changed_paths(repo_root: str, base: str, candidate: str) -> list[str]:
    """Enumerate transfer paths with an isolated index/object/config scope."""
    proc = transfer_git(repo_root, "diff", "--name-status", "-z", "--no-renames", base, candidate, "--")
    if proc.returncode != 0:
        raise ToolError("transfer_root_diff_failed", f"cannot enumerate root changes: {proc.stderr.strip()}")
    fields = [item for item in proc.stdout.split("\0") if item]
    if len(fields) % 2 != 0:
        raise ToolError("transfer_root_diff_malformed", "root diff emitted an incomplete name-status record")
    paths: list[str] = []
    for status, path in zip(fields[::2], fields[1::2]):
        if not status or status[0] not in {"A", "C", "D", "M", "T", "U", "X", "B"}:
            raise ToolError("transfer_root_diff_malformed", f"root diff emitted unsupported status {status!r}")
        paths.append(path)
    return sorted(paths)


def transfer_live_author_identity(repo_root: str) -> dict[str, str | bool]:
    """Read author provenance with isolated repository probes."""
    def local_value(key: str) -> str | None:
        proc = transfer_git(repo_root, "config", "--local", "--get", key)
        return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else None

    name = local_value("user.name")
    email = local_value("user.email")
    use_config_only = local_value("user.useConfigOnly")
    if not name or not email or (use_config_only or "").lower() != "true":
        raise ToolError("transfer_author_identity_missing", "clone-local author identity is incomplete")
    author_proc = transfer_git(repo_root, "var", "GIT_AUTHOR_IDENT")
    committer_proc = transfer_git(repo_root, "var", "GIT_COMMITTER_IDENT")
    if author_proc.returncode != 0 or committer_proc.returncode != 0:
        raise ToolError("transfer_author_identity_invalid", "Git identity probe failed")
    author = parse_git_ident(author_proc.stdout)
    committer = parse_git_ident(committer_proc.stdout)
    if author != (name, email) or committer != (name, email):
        raise ToolError("transfer_author_identity_mismatch", "effective author differs from clone-local identity")
    return {
        "identity_digest": author_identity_digest(name, email),
        "name_digest": hashlib.sha256(name.encode("utf-8")).hexdigest(),
        "email_digest": hashlib.sha256(email.encode("utf-8")).hexdigest(),
        "source": "clone-local",
        "use_config_only": True,
    }


def transfer_commit_identities_match(
    repo_root: str,
    frozen_sha: str,
    expected_digest: str,
    *,
    mainline_refs: list[str] | None = None,
) -> bool:
    if mainline_refs is not None:
        listed = transfer_git(repo_root, "rev-list", "HEAD", "--not", *mainline_refs)
        if listed.returncode != 0:
            return False
        commit_shas = [line.strip() for line in listed.stdout.splitlines() if line.strip()]
    else:
        commits = transfer_git(repo_root, "rev-list", f"{frozen_sha}..HEAD")
        if commits.returncode != 0:
            return False
        commit_shas = [line.strip() for line in commits.stdout.splitlines() if line.strip()]
    for commit_sha in commit_shas:
        ident = transfer_git(repo_root, "show", "-s", "--format=%an%x00%ae%x00%cn%x00%ce", commit_sha)
        if ident.returncode != 0:
            return False
        fields = ident.stdout.rstrip("\n").split("\x00")
        if len(fields) != 4:
            return False
        if (
            author_identity_digest(fields[0], fields[1]) != expected_digest
            or author_identity_digest(fields[2], fields[3]) != expected_digest
        ):
            return False
    return True


def verify_transfer_provenance(repo_root: str, identity: dict) -> dict:
    """Transfer-only provenance verification using isolated Git probes throughout."""
    try:
        with open(os.path.join(transfer_git_common_dir(repo_root), PROVENANCE_FILENAME), encoding="utf-8") as fh:
            receipt = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise ToolError("transfer_provenance_missing", "clone provenance receipt is missing or unreadable") from exc
    digest = canonical_digest(receipt, exclude_field="receipt_digest")
    repository = receipt.get("repository") or {}
    author = receipt.get("author") or {}
    binding = attempt_binding(identity)
    if (
        receipt.get("schema") != SCHEMA_PROVENANCE_ATTEMPT
        or receipt.get("receipt_digest") != digest
        or identity.get("provenance_receipt_digest") != digest
        or identity.get("provenance_status") != "ready"
        or receipt.get("status") != "ready"
        or receipt.get("agent_id") != identity.get("agent_id")
        or receipt.get("clone_root") != canonical(repo_root)
        or receipt.get("working_branch") != identity.get("working_branch")
        or receipt.get("frozen_root_sha") != identity.get("frozen_root_sha")
        or any(receipt.get(key) != value for key, value in binding.items())
        or not repository.get("canonical_repository")
        or not author.get("identity_digest")
    ):
        raise ToolError("transfer_provenance_mismatch", "clone provenance receipt does not match identity")
    try:
        live_repository = repository_provenance(repo_root, repository["canonical_repository"])
        live_author = transfer_live_author_identity(repo_root)
    except ToolError as exc:
        raise ToolError("transfer_provenance_mismatch", "live repository or author provenance no longer matches") from exc
    try:
        transfer_mainline = _mainline_refs(repo_root, identity)
        transfer_mainline_ok = True
    except ToolError:
        transfer_mainline, transfer_mainline_ok = None, False
    if (
        live_repository != repository
        or live_author != author
        or not transfer_is_ancestor(repo_root, identity["frozen_root_sha"], "HEAD")
        or not transfer_mainline_ok
        or not transfer_commit_identities_match(
            repo_root,
            identity["frozen_root_sha"],
            author["identity_digest"],
            mainline_refs=transfer_mainline,
        )
    ):
        raise ToolError("transfer_provenance_mismatch", "live provenance no longer matches identity")
    return receipt


def gitlinks_at_revision(repo_root: str, revision: str) -> dict[str, str]:
    """Map root gitlinks at one committed revision without touching the index."""
    proc = transfer_git(repo_root, "ls-tree", "-r", "-z", revision)
    if proc.returncode != 0:
        raise ToolError(
            "transfer_gitlink_unavailable",
            f"cannot inspect gitlinks at {revision}: {proc.stderr.strip()}",
            EXIT_POLICY,
        )
    links: dict[str, str] = {}
    for item in (item for item in proc.stdout.split("\0") if item):
        try:
            metadata, path = item.split("\t", 1)
            mode, kind, sha = metadata.split(" ", 2)
        except ValueError as exc:
            raise ToolError("transfer_gitlink_malformed", "git ls-tree emitted malformed data") from exc
        if mode == "160000":
            if kind != "commit" or re.fullmatch(r"[0-9a-f]{40,64}", sha) is None:
                raise ToolError("transfer_gitlink_malformed", "gitlink record is invalid")
            links[path] = sha
    return links


def _transfer_clean_root(repo_root: str, role: str) -> None:
    status = transfer_git(repo_root, "status", "--porcelain", "--untracked-files=all")
    if status.returncode != 0:
        raise ToolError("transfer_candidate_not_repository", f"{role} clone is not a repository")
    if status.stdout.strip():
        raise ToolError(
            "transfer_clone_dirty",
            f"{role} clone has uncommitted changes",
            EXIT_POLICY,
            {"role": role, "status": status.stdout.splitlines()[:20]},
        )


def _load_transfer_readiness(repo_root: str, identity: dict, baseline: dict, role: str) -> dict:
    """Validate the immutable, v2 readiness binding needed for transfer proof."""
    try:
        with open(os.path.join(transfer_git_common_dir(repo_root), READINESS_FILENAME), encoding="utf-8") as fh:
            receipt = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise ToolError(
            "transfer_readiness_missing",
            f"{role} clone has no readable readiness receipt",
            EXIT_POLICY,
        ) from exc
    digest = canonical_digest(receipt, exclude_field="receipt_digest")
    binding = attempt_binding(identity)
    if (
        receipt.get("schema") != SCHEMA_READINESS_ATTEMPT
        or receipt.get("receipt_digest") != digest
        or identity.get("readiness_receipt_digest") != digest
        or identity.get("readiness_status") != "ready"
        or identity.get("ready") is not True
        or receipt.get("status") != "ready"
        or receipt.get("agent_id") != identity.get("agent_id")
        or receipt.get("clone_root") != canonical(repo_root)
        or receipt.get("profile") != identity.get("readiness_profile")
        or receipt.get("source_url") != redact_remote(identity.get("source_url"))
        or receipt.get("working_branch") != identity.get("working_branch")
        or receipt.get("root_head_sha") != baseline.get("root_head_sha")
        or any(receipt.get(key) != value for key, value in binding.items())
        or receipt.get("checks", {}).get("clone_provenance", {}).get("receipt_digest")
        != identity.get("provenance_receipt_digest")
    ):
        raise ToolError(
            "transfer_readiness_mismatch",
            f"{role} readiness receipt is not bound to its v2 identity and baseline",
            EXIT_POLICY,
        )
    return receipt


def _load_transfer_clone(role: str, clone: str, baseline_path: str) -> dict[str, Any]:
    """Read and cross-bind one side of a transfer without modifying it."""
    root = canonical(clone)
    identity = read_transfer_identity(root)
    if identity.get("schema") != SCHEMA_IDENTITY_ATTEMPT:
        raise ToolError(
            "transfer_v2_identity_required",
            f"{role} clone must use agent-clone-identity/v2",
            EXIT_POLICY,
        )
    binding = attempt_binding(identity)
    baseline = load_baseline(baseline_path)
    if (
        baseline.get("schema") != SCHEMA_MANIFEST_ATTEMPT
        or baseline.get("agent_id") != identity.get("agent_id")
        or baseline.get("canonical_root") != root
        or baseline.get("origin_url") != identity.get("source_url")
        or baseline.get("branch") != identity.get("working_branch")
        or baseline.get("detached") is not False
        or baseline.get("root_head_sha") != identity.get("frozen_root_sha")
        or any(baseline.get(key) != value for key, value in binding.items())
    ):
        raise ToolError(
            "transfer_baseline_mismatch",
            f"{role} baseline is not bound to its clone identity and frozen root",
            EXIT_POLICY,
        )
    branch, detached = transfer_branch_state(root)
    if detached or branch != identity.get("working_branch"):
        raise ToolError(
            "transfer_branch_mismatch",
            f"{role} clone is not on its attempt-qualified branch",
            EXIT_POLICY,
        )
    _transfer_clean_root(root, role)
    provenance = verify_transfer_provenance(root, identity)
    readiness = _load_transfer_readiness(root, identity, baseline, role)
    head = transfer_root_head(root)
    baseline_sha = baseline["root_head_sha"]
    if not transfer_is_ancestor(root, baseline_sha, head):
        raise ToolError(
            "transfer_baseline_not_monotonic",
            f"{role} HEAD does not descend from its frozen baseline",
            EXIT_POLICY,
        )
    return {
        "role": role,
        "clone_root": root,
        "identity": identity,
        "identity_digest": canonical_digest(identity),
        "baseline": baseline,
        "baseline_manifest_digest": baseline["manifest_digest"],
        "baseline_sha": baseline_sha,
        "head_sha": head,
        "provenance": provenance,
        "readiness": readiness,
        "repository": provenance["repository"]["canonical_repository"],
    }


def _transfer_patch(repo_root: str, base: str, head: str, paths: list[str]) -> str:
    """Return a stable root-only net patch, including binary and mode changes."""
    if not paths:
        return ""
    proc = transfer_git(
        repo_root,
        "diff",
        "--binary",
        "--full-index",
        "--no-ext-diff",
        "--no-renames",
        "--no-color",
        base,
        head,
        "--",
        *paths,
    )
    if proc.returncode != 0:
        raise ToolError(
            "transfer_patch_unavailable",
            f"cannot calculate root patch: {proc.stderr.strip()}",
            EXIT_POLICY,
        )
    # Object ids in `index` headers describe unrelated baseline objects.  The
    # net patch remains path/content/mode exact after removing only that noise.
    return "\n".join(
        line for line in proc.stdout.splitlines() if not line.startswith("index ")
    )


def _transfer_delta(side: dict[str, Any]) -> dict[str, Any]:
    root = side["clone_root"]
    base = side["baseline_sha"]
    head = side["head_sha"]
    base_links = gitlinks_at_revision(root, base)
    head_links = gitlinks_at_revision(root, head)
    changed_paths = transfer_root_changed_paths(root, base, head)
    gitlink_paths = sorted(path for path in changed_paths if path in set(base_links) | set(head_links))
    root_paths = sorted(path for path in changed_paths if path not in set(base_links) | set(head_links))
    gitlinks = [
        {
            "path": path,
            "base_sha": base_links.get(path),
            "candidate_sha": head_links.get(path),
        }
        for path in gitlink_paths
    ]
    patch = _transfer_patch(root, base, head, root_paths)
    return {
        "root_paths": root_paths,
        "root_patch": patch,
        "root_patch_digest": hashlib.sha256(patch.encode("utf-8")).hexdigest(),
        "gitlinks": gitlinks,
    }


def _tracked_gitlink_authorities(repo_root: str, revision: str) -> dict[str, str]:
    """Read path/url pairs from the candidate's committed .gitmodules blob."""
    proc = transfer_git(
        repo_root,
        "config",
        "--blob",
        f"{revision}:.gitmodules",
        "--get-regexp",
        r"^submodule\..*\.(path|url)$",
    )
    if proc.returncode != 0:
        return {}
    sections: dict[str, dict[str, str]] = {}
    for line in proc.stdout.splitlines():
        key, separator, value = line.partition(" ")
        if not separator or not key.startswith("submodule."):
            continue
        section, field = key[len("submodule.") :].rsplit(".", 1)
        if field in {"path", "url"}:
            sections.setdefault(section, {})[field] = value
    return {
        fields["path"]: fields["url"]
        for fields in sections.values()
        if fields.get("path") and fields.get("url")
    }


def _gitlink_object_present(repo_root: str, sha: str) -> bool:
    return transfer_git(repo_root, "cat-file", "-e", f"{sha}^{{commit}}").returncode == 0


def _exact_remote_main(repo_root: str, authority: str) -> str | None:
    """Resolve only the authority's current main tip; this never fetches or writes refs."""
    proc = transfer_git(repo_root, "ls-remote", "--exit-code", authority, "refs/heads/main")
    if proc.returncode != 0:
        return None
    matches = []
    for line in proc.stdout.splitlines():
        fields = line.split("\t", 1)
        if len(fields) == 2 and fields[1] == "refs/heads/main" and re.fullmatch(r"[0-9a-f]{40,64}", fields[0]):
            matches.append(fields[0])
    return matches[0] if len(matches) == 1 else None


def _authority_resolution_is_exact(repo_root: str, authority: str) -> bool:
    """Reject URL rewrite rules before the authority is contacted for proof."""
    proc = transfer_git(repo_root, "ls-remote", "--get-url", authority)
    return proc.returncode == 0 and proc.stdout.strip() == authority


def _strict_gitlink_failure(reason: str, paths: list[str], *, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "gitlink_status": "unprovable",
        "pending_strict_proof": True,
        "proofs": [],
        "reason": reason,
        "paths": paths,
        **(details or {}),
    }


def _strict_gitlink_proofs(
    source: dict[str, Any],
    target: dict[str, Any],
    source_delta: dict[str, Any],
    target_delta: dict[str, Any],
) -> dict[str, Any]:
    """Prove child history forwarding from already-present local objects only."""
    source_base_links = gitlinks_at_revision(source["clone_root"], source["baseline_sha"])
    source_head_links = gitlinks_at_revision(source["clone_root"], source["head_sha"])
    target_base_links = gitlinks_at_revision(target["clone_root"], target["baseline_sha"])
    target_head_links = gitlinks_at_revision(target["clone_root"], target["head_sha"])
    source_all_paths = sorted(source_head_links)
    target_all_paths = sorted(target_head_links)
    if source_all_paths != target_all_paths:
        return _strict_gitlink_failure(
            "gitlink_repository_path_set_mismatch",
            sorted(set(source_all_paths) | set(target_all_paths)),
            details={"source_paths": source_all_paths, "target_paths": target_all_paths},
        )
    source_paths = {entry["path"] for entry in source_delta["gitlinks"]}
    target_paths = {entry["path"] for entry in target_delta["gitlinks"]}
    proof_paths = sorted(source_paths | target_paths)
    proofs: list[dict[str, Any]] = []
    for path in proof_paths:
        if any(
            path not in links
            for links in (source_base_links, source_head_links, target_base_links, target_head_links)
        ):
            return _strict_gitlink_failure("gitlink_missing_or_added", [path])
        source_entry = {"base_sha": source_base_links[path], "candidate_sha": source_head_links[path]}
        target_entry = {"base_sha": target_base_links[path], "candidate_sha": target_head_links[path]}
        source_authorities = _tracked_gitlink_authorities(source["clone_root"], source["head_sha"])
        target_authorities = _tracked_gitlink_authorities(target["clone_root"], target["head_sha"])
        source_authority = source_authorities.get(path)
        target_authority = target_authorities.get(path)
        if not source_authority or not target_authority or source_authority != target_authority:
            return _strict_gitlink_failure("gitlink_authority_mismatch", [path])
        source_child = os.path.join(source["clone_root"], path)
        target_child = os.path.join(target["clone_root"], path)
        source_initialized, source_head, source_origin, source_clean = submodule_state(source["clone_root"], path)
        target_initialized, target_head, target_origin, target_clean = submodule_state(target["clone_root"], path)
        if not source_initialized or not target_initialized:
            return _strict_gitlink_failure("gitlink_child_uninitialized", [path])
        if not source_clean or not target_clean:
            return _strict_gitlink_failure("gitlink_child_dirty", [path])
        if source_head != source_entry["candidate_sha"] or target_head != target_entry["candidate_sha"]:
            return _strict_gitlink_failure("gitlink_child_head_mismatch", [path])
        if source_origin != source_authority or target_origin != target_authority:
            return _strict_gitlink_failure("gitlink_child_origin_mismatch", [path])
        if not _authority_resolution_is_exact(source_child, source_authority):
            return _strict_gitlink_failure("gitlink_authority_rewrite_detected", [path])
        shas = {
            source_entry.get("base_sha"),
            source_entry.get("candidate_sha"),
            target_entry.get("base_sha"),
            target_entry.get("candidate_sha"),
        }
        if not all(isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40,64}", sha) for sha in shas):
            return _strict_gitlink_failure("gitlink_sha_missing", [path])
        remote_main_first = _exact_remote_main(source_child, source_authority)
        if remote_main_first is None:
            return _strict_gitlink_failure("gitlink_remote_main_unresolved", [path])
        if not _authority_resolution_is_exact(source_child, source_authority):
            return _strict_gitlink_failure("gitlink_authority_rewrite_detected", [path])
        shas.add(remote_main_first)
        if not all(_gitlink_object_present(source_child, sha) for sha in shas) or not all(
            _gitlink_object_present(target_child, sha) for sha in shas
        ):
            return _strict_gitlink_failure("gitlink_required_object_missing", [path])
        predicates = {
            "source_base_to_source_candidate": transfer_is_ancestor(
                source_child, source_entry["base_sha"], source_entry["candidate_sha"]
            ),
            "source_base_to_target_base": transfer_is_ancestor(
                source_child, source_entry["base_sha"], target_entry["base_sha"]
            ),
            "target_base_to_target_candidate": transfer_is_ancestor(
                target_child, target_entry["base_sha"], target_entry["candidate_sha"]
            ),
            "source_candidate_to_target_candidate": transfer_is_ancestor(
                source_child, source_entry["candidate_sha"], target_entry["candidate_sha"]
            ),
            "target_candidate_to_remote_main": transfer_is_ancestor(
                target_child, target_entry["candidate_sha"], remote_main_first
            ),
        }
        remote_main_second = _exact_remote_main(source_child, source_authority)
        if not _authority_resolution_is_exact(source_child, source_authority):
            return _strict_gitlink_failure("gitlink_authority_rewrite_detected", [path])
        if remote_main_second != remote_main_first:
            return _strict_gitlink_failure("gitlink_remote_main_race", [path])
        if not all(predicates.values()):
            return _strict_gitlink_failure("gitlink_history_unprovable", [path], details={"predicates": predicates})
        authority_redacted = redact_remote(source_authority)
        proof = {
            "schema": SCHEMA_GITLINK_TRANSFER_PROOF,
            "path": path,
            "authority_digest": hashlib.sha256((authority_redacted or "").encode("utf-8")).hexdigest(),
            "source_base_sha": source_entry["base_sha"],
            "source_candidate_sha": source_entry["candidate_sha"],
            "target_base_sha": target_entry["base_sha"],
            "target_candidate_sha": target_entry["candidate_sha"],
            "remote_main_sha": remote_main_first,
            "resolution": {"ref": "refs/heads/main", "method": "ls-remote", "remote_race_free": True},
            "predicates": predicates,
        }
        proof["proof_digest"] = canonical_digest(proof)
        proofs.append(proof)
    return {
        "gitlink_status": "verified",
        "pending_strict_proof": False,
        "proofs": proofs,
        "reason": "verified",
        "paths": proof_paths,
    }


def cmd_transfer(args: argparse.Namespace) -> dict:
    """Prove a manually transferred root-only delta; this command never applies it."""
    source = _load_transfer_clone("source", args.source_clone, args.source_baseline)
    target = _load_transfer_clone("target", args.target_clone, args.target_baseline)
    if getattr(args, "output", None):
        output = canonical(args.output)
        if path_within(output, source["clone_root"]) or path_within(output, target["clone_root"]):
            raise ToolError(
                "transfer_output_clone_scope",
                "transfer receipts must be written outside source and target clone roots",
                EXIT_POLICY,
            )
    source_identity = source["identity"]
    target_identity = target["identity"]
    if source["repository"] != target["repository"]:
        raise ToolError(
            "transfer_repository_mismatch",
            "source and target are not bound to the same canonical repository",
            EXIT_POLICY,
        )
    if source_identity["actor_id"] != target_identity["actor_id"]:
        raise ToolError(
            "transfer_actor_mismatch",
            "v1 transfer is permitted only between attempts of the same actor",
            EXIT_POLICY,
        )
    if source_identity["delivery_attempt_id"] == target_identity["delivery_attempt_id"]:
        raise ToolError(
            "transfer_attempt_mismatch",
            "v1 transfer requires two distinct delivery attempts",
            EXIT_POLICY,
        )

    source_delta = _transfer_delta(source)
    target_delta = _transfer_delta(target)
    if not (
        source_delta["root_paths"]
        or target_delta["root_paths"]
        or source_delta["gitlinks"]
        or target_delta["gitlinks"]
    ):
        raise ToolError(
            "transfer_no_change",
            "v1 transfer requires an actual source or target delta",
            EXIT_POLICY,
        )
    if (
        source_delta["root_paths"] != target_delta["root_paths"]
        or source_delta["root_patch"] != target_delta["root_patch"]
    ):
        raise ToolError(
            "transfer_unprovable_non_gitlink_delta",
            "v1 cannot prove equivalence of different root-file net patches",
            EXIT_POLICY,
            {
                "verdict": "UNPROVABLE",
                "source_root_paths": source_delta["root_paths"],
                "target_root_paths": target_delta["root_paths"],
            },
        )

    transfer_key = {
        "schema": SCHEMA_TRANSFER,
        "mode": args.mode,
        "source_identity_digest": source["identity_digest"],
        "target_identity_digest": target["identity_digest"],
        "source_baseline_sha": source["baseline_sha"],
        "source_head_sha": source["head_sha"],
        "target_baseline_sha": target["baseline_sha"],
        "target_head_sha": target["head_sha"],
    }
    pending_gitlinks = bool(source_delta["gitlinks"] or target_delta["gitlinks"])
    root_content_status = "verified"
    strict = (
        _strict_gitlink_proofs(source, target, source_delta, target_delta)
        if pending_gitlinks and getattr(args, "strict_gitlinks", False)
        else {
            "gitlink_status": "pending_strict_proof" if pending_gitlinks else "not_applicable",
            "pending_strict_proof": pending_gitlinks,
            "proofs": [],
            "reason": "strict_gitlinks_not_requested" if pending_gitlinks else "no_gitlink_delta",
            "paths": sorted({entry["path"] for entry in source_delta["gitlinks"] + target_delta["gitlinks"]}),
        }
    )
    content_verified = root_content_status == "verified" and strict["gitlink_status"] in {
        "verified",
        "not_applicable",
    }
    receipt = {
        "schema": SCHEMA_TRANSFER,
        "mode": args.mode,
        "transfer_id": canonical_digest(transfer_key),
        "canonical_repository": source["repository"],
        "actor_id": source_identity["actor_id"],
        "source": {
            "clone_root": source["clone_root"],
            "delivery_attempt_id": source_identity["delivery_attempt_id"],
            "identity_digest": source["identity_digest"],
            "baseline_manifest_digest": source["baseline_manifest_digest"],
            "baseline_sha": source["baseline_sha"],
            "head_sha": source["head_sha"],
            "provenance_receipt_digest": source["provenance"]["receipt_digest"],
            "readiness_receipt_digest": source["readiness"]["receipt_digest"],
            "root_paths": source_delta["root_paths"],
            "root_patch_digest": source_delta["root_patch_digest"],
            "gitlinks": source_delta["gitlinks"],
        },
        "target": {
            "clone_root": target["clone_root"],
            "delivery_attempt_id": target_identity["delivery_attempt_id"],
            "identity_digest": target["identity_digest"],
            "baseline_manifest_digest": target["baseline_manifest_digest"],
            "baseline_sha": target["baseline_sha"],
            "head_sha": target["head_sha"],
            "provenance_receipt_digest": target["provenance"]["receipt_digest"],
            "readiness_receipt_digest": target["readiness"]["receipt_digest"],
            "root_paths": target_delta["root_paths"],
            "root_patch_digest": target_delta["root_patch_digest"],
            "gitlinks": target_delta["gitlinks"],
        },
        "claims": {
            "source_claims": "not_inherited",
            "target_claims": "independent_authority_required",
        },
        "status": "content_verified" if content_verified else "unprovable",
        "verdict": "PASS" if content_verified else "UNPROVABLE",
        "reason": strict["reason"],
        "content_verified": content_verified,
        "root_content_status": root_content_status,
        "gitlink_status": strict["gitlink_status"],
        "pending_strict_proof": strict["pending_strict_proof"],
        "gitlink_paths": strict["paths"],
        "gitlink_proofs": strict["proofs"],
        "gitlink_evidence": {key: value for key, value in strict.items() if key not in {"proofs", "reason", "paths", "gitlink_status", "pending_strict_proof"}},
        "retire_eligible": False,
        "lifecycle_verified": False,
        "workspace_scope": "committed_tracked_content_only",
        "ignored_files_out_of_scope": True,
    }
    receipt["receipt_digest"] = canonical_digest(receipt, exclude_field="receipt_digest")
    if getattr(args, "output", None):
        write_json_exclusive(args.output, receipt, "transfer_write_failed", canonical=True)
    return receipt


# ---------------------------------------------------------------------------
# changeset
# ---------------------------------------------------------------------------


def load_baseline(baseline_path: str) -> dict:
    try:
        with open(baseline_path, encoding="utf-8") as fh:
            manifest = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise ToolError(
            "baseline_unreadable",
            f"cannot read baseline manifest {baseline_path}: {exc}",
            EXIT_POLICY,
        ) from exc
    if manifest.get("schema") not in {SCHEMA_MANIFEST, SCHEMA_MANIFEST_ATTEMPT}:
        raise ToolError(
            "baseline_schema_mismatch",
            f"unexpected baseline schema {manifest.get('schema')!r}",
            EXIT_POLICY,
        )
    recomputed = canonical_digest(manifest, exclude_field="manifest_digest")
    if manifest.get("manifest_digest") != recomputed:
        raise ToolError(
            "baseline_digest_mismatch",
            "baseline manifest digest validation failed",
            EXIT_POLICY,
        )
    return manifest


def is_ancestor(repo_root: str, ancestor: str, descendant: str) -> bool:
    proc = git(repo_root, "merge-base", "--is-ancestor", ancestor, descendant)
    return proc.returncode == 0


def root_changed_paths(repo_root: str, base: str, candidate: str) -> list[str]:
    """Return ordinary root paths changed between two commits, rename-expanded."""
    proc = git(
        repo_root,
        "diff",
        "--name-status",
        "-z",
        "--no-renames",
        base,
        candidate,
        "--",
    )
    if proc.returncode != 0:
        raise ToolError(
            "root_diff_failed",
            f"cannot enumerate root changes: {proc.stderr.strip()}",
            EXIT_POLICY,
        )
    fields = [item for item in proc.stdout.split("\0") if item]
    if len(fields) % 2 != 0:
        raise ToolError(
            "root_diff_malformed",
            "root diff emitted an incomplete name-status record",
            EXIT_POLICY,
        )
    paths: list[str] = []
    for status, path in zip(fields[::2], fields[1::2]):
        if not status or status[0] not in {"A", "C", "D", "M", "T", "U", "X", "B"}:
            raise ToolError(
                "root_diff_malformed",
                f"root diff emitted unsupported status {status!r}",
                EXIT_POLICY,
            )
        paths.append(path)
    return sorted(paths)


def object_at_path(repo_root: str, revision: str, path: str) -> str | None:
    proc = git(repo_root, "rev-parse", "--verify", f"{revision}:{path}")
    return proc.stdout.strip() if proc.returncode == 0 else None


def build_claims_authority_shadow_projection(
    *,
    claim_verification: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Redacted observer projection only — never authority and never publication grant."""
    observed_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    projection: dict[str, Any] = {
        "schema": "claims-authority-projection/v2",
        "authority_id": "omo-claims-authority-r0",
        "security_level": "R0_COOPERATIVE",
        "effective_claim_authority": "v1",
        "instruction_capable": False,
        "event": "shadow_unprovable",
        "code": "not_activated",
        "descriptor_digest": None,
        "sequence": 0,
        "comparison_ref": None,
        "observed_at": observed_at,
        "fresh": False,
    }
    if os.environ.get("CLAIMS_AUTHORITY_HERMETIC_UNACTIVATED") == "1":
        # Hermetic test seam: never consult the passwd-derived real Workspace
        # broker, so fixture changesets stay host-independent (shadow_unprovable).
        if claim_verification is not None:
            projection["comparison_ref"] = {
                "all_covered": claim_verification.get("all_covered"),
                "enabled": claim_verification.get("enabled"),
            }
        return projection
    # Lazy stdio status against passwd-derived Workspace broker entry.
    runner = account_workspace_root() / "bin" / "agent-workflow.py"
    if not runner.is_file():
        # Root checkout without activated child broker remains bootstrap-safe.
        if claim_verification is not None:
            projection["comparison_ref"] = {
                "all_covered": claim_verification.get("all_covered"),
                "enabled": claim_verification.get("enabled"),
            }
        return projection
    try:
        completed = subprocess.run(
            [sys.executable, str(runner), "claims-authority", "status", "--json"],
            cwd=str(account_workspace_root()),
            capture_output=True,
            text=True,
            check=False,
            timeout=5.0,
        )
    except (OSError, subprocess.SubprocessError):
        projection["code"] = "broker_timeout"
        return projection
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    if completed.returncode != 0 or len(lines) != 1:
        projection["code"] = "broker_unavailable"
        return projection
    try:
        response = json.loads(lines[0])
    except json.JSONDecodeError:
        projection["code"] = "malformed_response"
        return projection
    if not isinstance(response, dict) or response.get("schema") != "claims-authority-response/v2":
        projection["code"] = "malformed_response"
        return projection
    result = response.get("result") if response.get("ok") is True else None
    if not isinstance(result, dict):
        error = response.get("error")
        code = error.get("code") if isinstance(error, dict) else "broker_unavailable"
        projection["code"] = str(code or "broker_unavailable")
        return projection
    activation = result.get("activation_state")
    projection["descriptor_digest"] = result.get("descriptor_digest")
    sequence = result.get("sequence", 0)
    projection["sequence"] = sequence if isinstance(sequence, int) and not isinstance(sequence, bool) else 0
    projection["observed_at"] = result.get("observed_at") or observed_at
    projection["fresh"] = bool(result.get("fresh") is True)
    if activation == "shadow-active" and result.get("instruction_capable") is not True:
        projection["event"] = "shadow_observed"
        projection["code"] = str(result.get("code") or "shadow_active")
    else:
        projection["event"] = "shadow_unprovable"
        projection["code"] = str(result.get("code") or "not_activated")
    if claim_verification is not None:
        projection["comparison_ref"] = {
            "all_covered": claim_verification.get("all_covered"),
            "enabled": claim_verification.get("enabled"),
        }
    # Projection never authorizes publication and never overwrites broker state.
    projection["instruction_capable"] = False
    return projection


def _is_hermetic_local_authority(origin_url: str) -> bool:
    """True when an authority origin is a local path or file:// remote.

    Hermetic verify-changeset positives run against temporary git repos
    with local bare remotes (no network).  Those remotes resolve through
    ``_authority_endpoint`` to a ``local:`` endpoint; anything else (SSH,
    HTTPS, GitHub SCP) remains a production authority and keeps the strict
    OS-account binding.
    """
    return _authority_endpoint(origin_url).startswith("local:")


def _policy_integration_root_fallback(policy_text: str) -> str:
    """Extract topology_migration.integration_root without PyYAML (stdlib-only).

    Prefers JSON (hermetic runs may store JSON-compatible policy text),
    then falls back to a single-line ``integration_root: <value>`` scan.
    Raises a stable ToolError when the value cannot be resolved.
    """
    stripped = policy_text.strip()
    if stripped.startswith("{"):
        try:
            document = json.loads(policy_text)
        except json.JSONDecodeError as exc:
            raise ToolError(
                "claims_authority_policy_invalid",
                f"invalid authority policy: {exc}",
            ) from exc
        topology = document.get("topology_migration") if isinstance(document, dict) else None
        configured = topology.get("integration_root") if isinstance(topology, dict) else None
        if isinstance(configured, str) and configured:
            return configured
        raise ToolError(
            "claims_authority_policy_invalid",
            "topology_migration.integration_root is required",
        )
    match = re.search(r"(?m)^[ \t]*integration_root\s*:\s*(.+?)\s*$", policy_text)
    if not match:
        raise ToolError(
            "claim_verification_unavailable",
            "PyYAML is required to parse the authority policy",
        )
    configured = match.group(1).strip().strip("\"'")
    if not configured:
        raise ToolError(
            "claims_authority_policy_invalid",
            "topology_migration.integration_root is required",
        )
    return configured


def _parse_run_documents_fallback(payload: bytes) -> list[Any]:
    """Parse one run file without PyYAML (stdlib-only).

    Hermetic positives store JSON-compatible run files under a ``*.yaml``
    name; JSON is a YAML subset so PyYAML environments parse them too.
    Non-JSON YAML requires PyYAML and degrades with a stable reason.
    """
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ToolError("claims_run_unreadable", f"cannot decode run file: {exc}") from exc
    try:
        return [json.loads(text)]
    except json.JSONDecodeError as exc:
        raise ToolError(
            "claim_verification_unavailable",
            "PyYAML is required to parse YAML claim runs",
        ) from exc


def trusted_claims_authority(
    repo_root: str,
    baseline_revision: str,
    claims_root: str,
) -> dict[str, str]:
    """Resolve authority from the OS-account integration workspace, never the writer clone."""
    try:
        import yaml  # type: ignore[import-not-found]
    except ImportError:
        yaml = None  # type: ignore[assignment]
    actual = canonical(claims_root)
    source = git(actual, "remote", "get-url", "origin")
    if source.returncode != 0 or not source.stdout.strip():
        raise ToolError(
            "claims_authority_remote_unreadable",
            "cannot resolve origin from the claims workspace",
        )
    hermetic = _is_hermetic_local_authority(source.stdout.strip())
    if not hermetic:
        expected = canonical(str(account_workspace_root()))
        if actual != expected:
            raise ToolError(
                "claims_authority_mismatch",
                f"claims root {actual} is not the OS-account integration workspace {expected}",
            )
    policy_ref = "refs/heads/main"
    remote = git(actual, "ls-remote", "--exit-code", source.stdout.strip(), policy_ref, timeout=GIT_TIMEOUT_NETWORK_SECONDS)
    rows = [line.split() for line in remote.stdout.splitlines() if line.strip()]
    if (
        remote.returncode != 0
        or len(rows) != 1
        or len(rows[0]) != 2
        or rows[0][1] != policy_ref
        or re.fullmatch(r"[0-9a-f]{40}", rows[0][0]) is None
    ):
        raise ToolError(
            "claims_authority_revision_unavailable",
            f"cannot resolve exact {policy_ref} from the integration workspace origin",
        )
    policy_revision = rows[0][0]
    present = git(repo_root, "cat-file", "-e", f"{policy_revision}^{{commit}}")
    if present.returncode != 0:
        raise ToolError(
            "claims_authority_revision_unavailable",
            f"trusted main revision {policy_revision} is not present in the writer clone; fetch before retrying",
        )
    if not is_ancestor(repo_root, baseline_revision, policy_revision):
        raise ToolError(
            "claims_authority_baseline_untrusted",
            "baseline revision is not an ancestor of the integration workspace origin/main",
        )
    policy = git(repo_root, "show", f"{policy_revision}:{CLAIMS_AUTHORITY_POLICY}")
    if policy.returncode != 0:
        raise ToolError(
            "claims_authority_policy_unreadable",
            f"cannot read {CLAIMS_AUTHORITY_POLICY} at baseline {policy_revision}",
        )
    if yaml is not None:
        try:
            documents = list(yaml.safe_load_all(policy.stdout))
        except yaml.YAMLError as exc:
            raise ToolError(
                "claims_authority_policy_invalid",
                f"invalid authority policy: {exc}",
            ) from exc
    else:
        documents = [
            {
                "topology_migration": {
                    "integration_root": _policy_integration_root_fallback(policy.stdout)
                }
            }
        ]
    data = next((doc for doc in documents if isinstance(doc, dict)), None)
    topology = data.get("topology_migration") if isinstance(data, dict) else None
    configured = topology.get("integration_root") if isinstance(topology, dict) else None
    if not isinstance(configured, str) or not configured:
        raise ToolError(
            "claims_authority_policy_invalid",
            "topology_migration.integration_root is required",
        )
    account_home_dir = account_home()
    if configured == "~":
        configured_path = account_home_dir
    elif configured.startswith("~/"):
        configured_path = os.path.join(account_home_dir, configured[2:])
    elif os.path.isabs(configured):
        configured_path = configured
    else:
        raise ToolError(
            "claims_authority_policy_invalid",
            "integration_root must be absolute or account-home-relative",
        )
    policy_root = canonical(configured_path)
    if actual != policy_root:
        raise ToolError(
            "claims_authority_mismatch",
            f"claims root {actual} is not the policy-bound integration workspace {policy_root}",
        )
    policy_blob = object_at_path(repo_root, policy_revision, CLAIMS_AUTHORITY_POLICY)
    if not policy_blob:
        raise ToolError("claims_authority_policy_unreadable", "cannot resolve authority policy blob")
    return {
        "policy_path": CLAIMS_AUTHORITY_POLICY,
        "policy_ref": policy_ref,
        "policy_source_url": source.stdout.strip(),
        "policy_revision": policy_revision,
        "policy_blob_sha": policy_blob,
        "baseline_revision": baseline_revision,
        "claims_root": actual,
    }


def _safe_claim_path(raw: Any) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise ToolError("claims_snapshot_invalid", "claim path must be a non-empty string")
    normalized = raw.replace("\\", "/")
    path = PurePosixPath(normalized)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise ToolError("claims_snapshot_invalid", f"unsafe claim path: {raw!r}")
    return path.as_posix()


def _path_covered_by_claim(claimed: list[str], changed: str) -> bool:
    changed = _safe_claim_path(changed)
    for claim in claimed:
        if claim.endswith("/**"):
            if changed.startswith(claim[:-2]):
                return True
        elif changed == claim or changed.startswith(claim.rstrip("/") + "/"):
            return True
    return False


def _build_claim_snapshot(claims_root: str, agent_id: str) -> dict[str, Any]:
    """Read the complete authoritative active-run plane into a replayable receipt."""
    try:
        import yaml  # type: ignore[import-not-found]
    except ImportError:
        yaml = None  # type: ignore[assignment]

    root = Path(canonical(claims_root))
    if not root.is_dir():
        raise ToolError("claims_root_unreadable", f"claims root is not a directory: {root}")
    source = root / ".omo" / "_delivery" / "agent-workflows" / "runs"
    if not source.is_dir():
        raise ToolError("claims_source_unreadable", f"authoritative runs directory is absent: {source}")
    source_real = source.resolve(strict=True)
    try:
        source_real.relative_to(root)
    except ValueError as exc:
        raise ToolError("claims_source_escape", "authoritative runs directory escapes claims root") from exc

    participating_runs: list[dict[str, Any]] = []
    all_claimed: list[str] = []
    for run_path in sorted(source.glob("*.yaml"), key=lambda item: item.name):
        try:
            run_real = run_path.resolve(strict=True)
            relative_path = run_real.relative_to(source_real).as_posix()
        except (OSError, ValueError) as exc:
            raise ToolError("claims_run_escape", f"run path escapes authority: {run_path}") from exc
        if "/" in relative_path:
            raise ToolError("claims_run_escape", f"unexpected nested run path: {run_path}")
        try:
            payload = run_real.read_bytes()
            if yaml is not None:
                try:
                    documents = list(yaml.safe_load_all(payload.decode("utf-8")))
                except (UnicodeDecodeError, yaml.YAMLError) as exc:
                    raise ToolError(
                        "claims_run_unreadable", f"cannot parse {run_path}: {exc}"
                    ) from exc
            else:
                documents = _parse_run_documents_fallback(payload)
        except OSError as exc:
            raise ToolError("claims_run_unreadable", f"cannot parse {run_path}: {exc}") from exc
        data = next((doc for doc in documents if isinstance(doc, dict)), None)
        if data is None:
            raise ToolError("claims_run_invalid", f"run is not a mapping: {run_path}")
        if data.get("status") != "active":
            continue
        run_id = data.get("run_id")
        if not isinstance(run_id, str) or not run_id:
            raise ToolError("claims_run_invalid", f"active run lacks run_id: {run_path}")
        updated_at = data.get("updated_at")
        if not isinstance(updated_at, str) or not updated_at:
            raise ToolError("claims_run_invalid", f"active run lacks updated_at: {run_path}")
        claims = data.get("claims", [])
        if not isinstance(claims, list):
            raise ToolError("claims_run_invalid", f"active run claims are not a list: {run_path}")
        matching_claims: list[dict[str, Any]] = []
        for claim in claims:
            if not isinstance(claim, dict):
                raise ToolError("claims_run_invalid", f"active run contains malformed claim: {run_path}")
            if claim.get("actor") != agent_id:
                continue
            paths = claim.get("paths")
            if not isinstance(paths, list):
                raise ToolError("claims_run_invalid", f"agent claim paths are not a list: {run_path}")
            claimed_at = claim.get("claimed_at")
            if not isinstance(claimed_at, str) or not claimed_at:
                raise ToolError("claims_run_invalid", f"agent claim lacks claimed_at: {run_path}")
            normalized_paths = sorted({_safe_claim_path(path) for path in paths})
            if not normalized_paths:
                continue
            matching_claims.append(
                {
                    "actor": agent_id,
                    "claimed_at": claimed_at,
                    "paths": normalized_paths,
                }
            )
            all_claimed.extend(normalized_paths)
        if matching_claims:
            matching_claims.sort(key=lambda item: canonical_json(item))
            participating_runs.append(
                {
                    "run_id": run_id,
                    "relative_path": relative_path,
                    "file_sha256": hashlib.sha256(payload).hexdigest(),
                    "status": "active",
                    "updated_at": updated_at,
                    "run_actor": data.get("actor"),
                    "matching_claims": matching_claims,
                }
            )
    participating_runs.sort(key=lambda item: (item["run_id"], item["relative_path"]))
    snapshot: dict[str, Any] = {
        "schema": SCHEMA_CLAIM_SNAPSHOT,
        "claims_root": str(root),
        "source_root": str(source_real),
        "agent_id": agent_id,
        "runs": participating_runs,
        "claimed_paths": sorted(set(all_claimed)),
    }
    snapshot["snapshot_digest"] = f"sha256:{canonical_digest(snapshot)}"
    return snapshot


def _verify_changeset_claims(
    claims_root: str, agent_id: str, changes: list[dict[str, Any]]
) -> dict[str, Any]:
    first = _build_claim_snapshot(claims_root, agent_id)
    second = _build_claim_snapshot(claims_root, agent_id)
    if first != second:
        raise ToolError("claims_snapshot_raced", "authoritative claims changed while snapshotting")
    checked = [_safe_claim_path(change.get("path")) for change in changes]
    claimed = first["claimed_paths"]
    violations = [path for path in checked if not _path_covered_by_claim(claimed, path)]
    return {
        "enabled": True,
        "claimed_paths": claimed,
        "checked": checked,
        "violations": violations,
        "all_covered": not violations,
        "snapshot": first,
    }


def cmd_changeset(args: argparse.Namespace) -> dict:
    baseline = load_baseline(args.baseline)

    root_status = git(args.clone, "status", "--porcelain")
    if root_status.returncode != 0:
        raise ToolError("candidate_not_a_repository", root_status.stderr.strip(), EXIT_POLICY)
    # 忽略 untracked 孤儿仓库目录 (?? dir/), 文件型 untracked 仍视为 dirty (BET-Y1Q3-T1-07).
    tracked_changes = [
        line
        for line in root_status.stdout.splitlines()
        if line.strip() and not (line.startswith("?? ") and line.rstrip().endswith("/"))
    ]
    if tracked_changes:
        raise ToolError("candidate_dirty", "candidate clone root is dirty", EXIT_POLICY)
    links = gitlinks(args.clone)
    for path in links:
        initialized, _head, _origin, clean = submodule_state(args.clone, path)
        if initialized and not clean:
            raise ToolError("candidate_dirty", f"candidate submodule {path} is dirty", EXIT_POLICY)

    root_base = baseline["root_head_sha"]
    root_candidate = root_head(args.clone)
    if not is_ancestor(args.clone, root_base, root_candidate):
        raise ToolError(
            "root_rewind_or_diverged",
            f"candidate root {root_candidate} does not descend from baseline root {root_base}",
            EXIT_POLICY,
        )

    baseline_entries = {e["path"]: e for e in baseline.get("repositories", [])}
    gitlink_paths = set(baseline_entries) | set(links)
    changes = [
        {
            "kind": "root_file",
            "path": path,
            "base_sha": object_at_path(args.clone, root_base, path),
            "candidate_sha": object_at_path(args.clone, root_candidate, path),
            "ancestry_proven": True,
        }
        for path in root_changed_paths(args.clone, root_base, root_candidate)
        if path not in gitlink_paths
    ]
    for path in sorted(set(baseline_entries) | set(links)):
        base_sha = baseline_entries[path]["pinned_sha"] if path in baseline_entries else None
        cand_sha = links.get(path, None)
        if base_sha == cand_sha:
            continue
        initialized, _head, _origin, _clean = submodule_state(args.clone, path)
        if not initialized:
            raise ToolError(
                "child_uninitialized",
                f"submodule {path} changed but is not initialized in the candidate",
                EXIT_POLICY,
            )
        if base_sha is None or cand_sha is None:
            raise ToolError(
                "child_set_drift",
                f"submodule {path} was added or removed; split the topology change",
                EXIT_POLICY,
            )
        child_root = os.path.join(args.clone, path)
        child_head = root_head(child_root)
        if child_head != cand_sha:
            raise ToolError(
                "child_head_gitlink_mismatch",
                f"submodule {path} HEAD {child_head} != candidate gitlink {cand_sha}",
                EXIT_POLICY,
            )
        if not is_ancestor(child_root, base_sha, cand_sha):
            raise ToolError(
                "child_rewind_or_diverged",
                f"submodule {path} does not descend from baseline {base_sha}",
                EXIT_POLICY,
            )
        changes.append(
            {
                "kind": "gitlink",
                "path": path,
                "base_sha": base_sha,
                "candidate_sha": cand_sha,
                "ancestry_proven": True,
            }
        )

    identity = None
    try:
        identity = read_identity(args.clone, required=False)
    except ToolError:
        identity = None

    # D3 升级: 跨仓变更审计 — 校验变更路径在 agent claim 范围内
    claim_verification = None
    if getattr(args, "verify_claims", False):
        claims_root = getattr(args, "claims_root", None)
        if not claims_root:
            raise ToolError("claims_root_required", "--verify-claims requires explicit --claims-root")
        if not identity or identity.get("ready") is not True:
            raise ToolError("clone_identity_required", "claim verification requires a ready clone identity")
        authority_binding = trusted_claims_authority(
            args.clone, root_base, claims_root
        )
        claim_actor_id = identity.get("actor_id", identity["agent_id"])
        claim_verification = _verify_changeset_claims(
            authority_binding["claims_root"], claim_actor_id, changes
        )
        claim_verification["authority_binding"] = authority_binding
        claim_verification["consistency"] = {
            "mode": "best-effort-double-read",
            "atomic_with_push": False,
        }

    no_change = root_base == root_candidate and not changes
    attempt_identity = attempt_binding(identity) if identity else {}
    changeset = {
        "schema": (
            SCHEMA_CHANGESET_ATTEMPT
            if attempt_identity
            else SCHEMA_CHANGESET_CLAIMS
            if claim_verification is not None
            else SCHEMA_CHANGESET
        ),
        "agent_id": identity["agent_id"] if identity else None,
        "clone_root": canonical(args.clone),
        "baseline_manifest_digest": baseline["manifest_digest"],
        "root_base_sha": root_base,
        "root_candidate_sha": root_candidate,
        "changes": changes,
        "no_change": no_change,
        "claim_verification": claim_verification,
    }
    changeset.update(attempt_identity)
    changeset["change_id"] = canonical_digest(changeset, exclude_field="change_id")
    # Timestamped projection is a sibling only; never part of change_id authority.
    changeset["claims_authority_shadow"] = build_claims_authority_shadow_projection(
        claim_verification=claim_verification,
    )

    write_json_exclusive(args.output, changeset, "changeset_write_failed")
    if claim_verification is not None:
        violations = claim_verification.get("violations", [])
        if violations:
            raise ToolError(
                "claim_scope_violation",
                f"changeset contains unclaimed paths: {violations}",
                EXIT_POLICY,
                {"output_path": args.output, "violations": violations},
            )
        if claim_verification.get("all_covered") is not True:
            raise ToolError(
                "claim_verification_incomplete",
                "claim verification did not prove complete coverage",
                EXIT_POLICY,
                {"output_path": args.output},
            )
    return {
        "ok": True,
        "reason": "changeset_generated",
        "clone_root": canonical(args.clone),
        "output_path": args.output,
        "change_id": changeset["change_id"],
        "no_change": no_change,
        "changes_count": len(changes),
        "claims_authority_shadow": changeset["claims_authority_shadow"],
    }


def cmd_verify_changeset(args: argparse.Namespace) -> dict:
    """Rebuild and compare a claim-verified changeset against current clone state."""
    try:
        with open(args.changeset, encoding="utf-8") as fh:
            stored = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise ToolError(
            "changeset_unreadable",
            f"cannot read changeset {args.changeset}: {exc}",
            EXIT_POLICY,
        ) from exc
    if stored.get("schema") not in {
        SCHEMA_CHANGESET_CLAIMS,
        SCHEMA_CHANGESET_ATTEMPT,
    }:
        raise ToolError(
            "changeset_schema_mismatch",
            f"unexpected changeset schema {stored.get('schema')!r}",
            EXIT_POLICY,
        )
    stored_digest = stored.get("change_id")
    # claims_authority_shadow is a timestamped projection sibling, not digest material.
    digest_source = {
        key: value for key, value in stored.items() if key != "claims_authority_shadow"
    }
    recomputed_digest = canonical_digest(digest_source, exclude_field="change_id")
    if stored_digest != recomputed_digest:
        raise ToolError(
            "changeset_digest_mismatch",
            "changeset digest validation failed",
            EXIT_POLICY,
        )
    claims = stored.get("claim_verification")
    if not isinstance(claims, dict) or claims.get("enabled") is not True:
        raise ToolError(
            "changeset_claims_unverified",
            "changeset was not created with successful --verify-claims",
            EXIT_POLICY,
        )
    if claims.get("all_covered") is not True or claims.get("violations"):
        raise ToolError(
            "changeset_claim_scope_violation",
            "changeset contains unclaimed paths",
            EXIT_POLICY,
        )
    claims_root = getattr(args, "claims_root", None)
    if not claims_root:
        raise ToolError("claims_root_required", "verify-changeset requires explicit --claims-root")
    claims_root = canonical(claims_root)
    snapshot = claims.get("snapshot")
    if not isinstance(snapshot, dict) or snapshot.get("claims_root") != claims_root:
        raise ToolError("claims_root_mismatch", "changeset was generated from a different claims root")
    clone_root = canonical(args.clone)
    identity = read_identity(args.clone)
    binding = attempt_binding(identity)
    requested_attempt = getattr(args, "delivery_attempt_id", None)
    if requested_attempt is not None and requested_attempt != binding.get(
        "delivery_attempt_id"
    ):
        raise ToolError(
            "changeset_attempt_mismatch",
            "requested delivery attempt does not match clone identity",
            EXIT_POLICY,
        )
    if (
        identity.get("ready") is not True
        or identity.get("canonical_root") != clone_root
        or identity.get("agent_id") != args.agent_id
    ):
        raise ToolError(
            "changeset_agent_mismatch",
            "ready clone identity does not match requested clone and agent",
            EXIT_POLICY,
        )
    expected_changeset_schema = (
        SCHEMA_CHANGESET_ATTEMPT if binding else SCHEMA_CHANGESET_CLAIMS
    )
    if stored.get("schema") != expected_changeset_schema or any(
        stored.get(key) != value for key, value in binding.items()
    ):
        raise ToolError(
            "changeset_attempt_mismatch",
            "changeset delivery attempt does not match clone identity",
            EXIT_POLICY,
        )
    baseline = load_baseline(args.baseline)
    if (
        baseline.get("agent_id") != args.agent_id
        or baseline.get("canonical_root") != clone_root
        or any(baseline.get(key) != value for key, value in binding.items())
    ):
        raise ToolError(
            "changeset_baseline_mismatch",
            "baseline is not bound to this clone and agent",
            EXIT_POLICY,
        )
    authority_binding = trusted_claims_authority(
        args.clone,
        baseline["root_head_sha"],
        claims_root,
    )
    if claims.get("authority_binding") != authority_binding:
        raise ToolError(
            "claims_authority_binding_mismatch",
            "changeset authority binding does not match baseline topology policy",
            EXIT_POLICY,
        )
    if (
        stored.get("agent_id") != args.agent_id
        or stored.get("clone_root") != clone_root
        or any(stored.get(key) != value for key, value in binding.items())
    ):
        raise ToolError(
            "changeset_clone_mismatch",
            "changeset is not bound to this clone and agent",
            EXIT_POLICY,
        )

    with tempfile.TemporaryDirectory(prefix="agent-clone-verify-") as tmp:
        output = os.path.join(tmp, "current-changeset.json")
        cmd_changeset(
            argparse.Namespace(
                clone=args.clone,
                baseline=args.baseline,
                output=output,
                verify_claims=True,
                claims_root=claims_root,
            )
        )
        with open(output, encoding="utf-8") as fh:
            current = json.load(fh)
    # Shadow projections are timestamped observer siblings, not authority bytes.
    stored_authority = {
        key: value for key, value in stored.items() if key != "claims_authority_shadow"
    }
    current_authority = {
        key: value for key, value in current.items() if key != "claims_authority_shadow"
    }
    if stored_authority != current_authority:
        raise ToolError(
            "changeset_stale",
            "changeset does not match current baseline, HEAD, paths, objects, or claims",
            EXIT_POLICY,
            {
                "stored_head": stored.get("root_candidate_sha"),
                "current_head": current.get("root_candidate_sha"),
                "stored_change_id": stored_digest,
                "current_change_id": current.get("change_id"),
            },
        )
    shadow = current.get("claims_authority_shadow")
    if not isinstance(shadow, dict):
        shadow = build_claims_authority_shadow_projection(
            claim_verification=stored.get("claim_verification")
            if isinstance(stored.get("claim_verification"), dict)
            else None
        )
    return {
        "ok": True,
        "reason": "changeset_verified",
        "clone_root": clone_root,
        "baseline_manifest_digest": stored["baseline_manifest_digest"],
        "root_head_sha": stored["root_candidate_sha"],
        "changed_paths": [change["path"] for change in stored.get("changes", [])],
        "change_id": stored_digest,
        "no_change": stored.get("no_change", False),
        "claims_authority_shadow": shadow,
    }


# ---------------------------------------------------------------------------
# guard
# ---------------------------------------------------------------------------


def cmd_retirement_provenance(args: argparse.Namespace) -> dict:
    """Verify only the delivery commits above one already-authenticated PR base."""
    clone_root = canonical(args.clone)
    identity = read_identity(clone_root)
    agent_id = os.environ.get("AGENT_ID")
    if not agent_id or agent_id != identity.get("agent_id"):
        raise ToolError(
            "clone_identity_mismatch",
            "retirement provenance requires the clone-bound agent identity",
            EXIT_POLICY,
        )
    branch, detached = branch_state(clone_root)
    if detached or branch != identity.get("working_branch"):
        raise ToolError(
            "clone_branch_mismatch",
            "retirement provenance requires the clone identity branch",
            EXIT_POLICY,
        )
    verify_clone_provenance(
        clone_root,
        identity,
        platform_base_sha=args.platform_base,
        platform_head_sha=args.platform_head,
    )
    return {
        "ok": True,
        "reason": "retirement_provenance_verified",
        "clone_root": clone_root,
        "platform_base_sha": args.platform_base,
        "platform_head_sha": args.platform_head,
    }


def path_within(path: str, root: str) -> bool:
    """True when path equals or is contained within root (canonicalized)."""
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:
        return False


def cmd_guard(args: argparse.Namespace) -> dict:
    ws = canonical(args.workspace)
    integration_root = args.integration_root
    if integration_root is None:
        integration_root = os.environ.get("INTEGRATION_WORKSPACE")
    if integration_root is None:
        integration_root = os.path.expanduser("~/Workspace")
    ir = canonical(integration_root)
    agent_id = os.environ.get("AGENT_ID")

    result = {
        "ok": True,
        "workspace": ws,
        "integration_root": ir,
        "agent_id": agent_id,
    }
    if agent_id is None:
        result["state"] = "human"
        result["reason"] = "human_operation_allowed"
        return result
    if ws == ir or path_within(ws, ir):
        raise ToolError(
            "agent_on_integration_root",
            f"agent {agent_id} operating on or inside integration root {ir}",
            EXIT_POLICY,
        )
    identity = None
    try:
        identity = read_identity(ws, required=False)
    except ToolError:
        identity = None
    if identity is None:
        if args.require_clone:
            raise ToolError(
                "clone_identity_required",
                f"agent {agent_id} must operate from an independent agent clone",
                EXIT_POLICY,
            )
        result["state"] = "legacy_isolated_worktree"
        result["reason"] = "legacy_isolated_worktree_allowed"
        return result
    verify_aetherforge_guard_profile_binding(ws, identity)
    if profile_provenance_required(identity):
        verify_clone_provenance(ws, identity)
    if identity.get("profile") is not None:
        profile = identity.get("profile")
        if profile not in {"governance", "full", GOVERNANCE_AETHERFORGE_PROFILE}:
            raise ToolError(
                "clone_readiness_mismatch",
                f"profile {profile!r} is not eligible for writer admission",
                EXIT_POLICY,
            )
        receipt_file = readiness_path(ws)
        try:
            with open(receipt_file, encoding="utf-8") as fh:
                receipt = json.load(fh)
        except (OSError, json.JSONDecodeError) as exc:
            raise ToolError(
                "clone_readiness_missing",
                f"named-profile clone has no valid readiness receipt: {exc}",
                EXIT_POLICY,
            ) from exc
        receipt_digest = canonical_digest(receipt, exclude_field="receipt_digest")
        frozen_ancestor = git(
            ws,
            "merge-base",
            "--is-ancestor",
            identity.get("frozen_root_sha", ""),
            "HEAD",
        )
        if (
            receipt.get("schema")
            != expected_artifact_schema(
                identity,
                SCHEMA_READINESS,
                SCHEMA_READINESS_ATTEMPT,
            )
            or receipt.get("receipt_digest") != receipt_digest
            or identity.get("readiness_receipt_digest") != receipt_digest
            or identity.get("readiness_status") != "ready"
            or receipt.get("status") != "ready"
            or receipt.get("profile") != profile
            or receipt.get("agent_id") != identity.get("agent_id")
            or receipt.get("clone_root") != ws
            or receipt.get("source_url") != redact_remote(identity.get("source_url"))
            or receipt.get("root_head_sha") != identity.get("frozen_root_sha")
            or receipt.get("working_branch") != identity.get("working_branch")
            or any(
                receipt.get(key) != value
                for key, value in attempt_binding(identity).items()
            )
            or frozen_ancestor.returncode != 0
        ):
            raise ToolError(
                "clone_readiness_mismatch",
                "named-profile clone readiness is missing, degraded, or digest-mismatched",
                EXIT_POLICY,
            )
        live_links = gitlinks(ws)
        required_paths = resolve_submodule_profile(profile, live_links)
        receipt_paths = [entry.get("path") for entry in receipt.get("required_submodules", [])]
        configured_origins = expected_submodule_origins(ws)
        if receipt_paths != required_paths:
            raise ToolError(
                "clone_readiness_mismatch",
                "readiness receipt required submodules do not match the named profile",
                EXIT_POLICY,
            )
        if profile == GOVERNANCE_AETHERFORGE_PROFILE:
            verify_aetherforge_profile(ws, identity, receipt["required_submodules"])
        for path in required_paths:
            initialized, child_head, child_origin, clean = submodule_state(ws, path)
            if (
                not initialized
                or child_head != live_links[path]
                or not clean
                or normalize_source(child_origin or "")
                != normalize_source(configured_origins.get(path, ""))
            ):
                child_status = git_isolated(os.path.join(ws, path), "status", "--porcelain")
                raise ToolError(
                    "clone_readiness_mismatch",
                    f"live submodule {path} no longer satisfies the named profile",
                    EXIT_POLICY,
                    {
                        "path": path,
                        "initialized": initialized,
                        "pinned_sha": live_links[path],
                        "child_head": child_head,
                        "clean": clean,
                        "expected_origin": redact_remote(configured_origins.get(path)),
                        "actual_origin": redact_remote(child_origin),
                        "status_returncode": child_status.returncode,
                        "status_sample": child_status.stdout.splitlines()[:5],
                        "status_error": child_status.stderr.strip()[:240],
                        "git_index_file": os.environ.get("GIT_INDEX_FILE"),
                        "git_dir_env": os.environ.get("GIT_DIR"),
                        "git_work_tree_env": os.environ.get("GIT_WORK_TREE"),
                    },
                )
    hooks_proc = git(ws, "config", "--get", "core.hooksPath")
    hooks_path = hooks_proc.stdout.strip() if hooks_proc.returncode == 0 else None
    if (
        identity.get("ready") is True
        and identity["agent_id"] == agent_id
        and identity["canonical_root"] == ws
        and branch_state(ws) == (identity.get("working_branch"), False)
        and hooks_path == ".githooks"
        and os.path.isfile(os.path.join(ws, ".githooks", "pre-commit"))
    ):
        result["state"] = "verified_clone"
        result["reason"] = "clone_identity_matched"
        result["clone_root"] = identity["canonical_root"]
        result.update(attempt_binding(identity))
        return result
    raise ToolError(
        "clone_identity_mismatch",
        f"identity agent {identity['agent_id']} or root {identity['canonical_root']} "
        f"does not match agent {agent_id} at {ws}",
        EXIT_POLICY,
    )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def cmd_source_bundle(args: argparse.Namespace) -> dict:
    """Materialize a reviewed source bundle without asserting agent identity.

    This is deliberately separate from create/readiness/guard. Those commands
    still bind worker identity to exact root gitlinks and native evidence.
    """
    required = (
        GOVERNANCE_AETHERFORGE_SUBMODULES
        if args.profile == GOVERNANCE_AETHERFORGE_PROFILE
        else GOVERNANCE_SUBMODULES
    )
    helper = Path(__file__).resolve().parents[2] / "scripts" / "materialize_release_sources.py"
    if not helper.is_file() or helper.is_symlink():
        raise ToolError("source_bundle_tool_missing", "trusted source bundle materializer unavailable", EXIT_USAGE)
    pin_option = "--release-lock" if getattr(args, "release_lock", False) else f"--pins={args.pins}"
    cmd = [sys.executable, "-I", str(helper), pin_option, f"--destination={args.destination}"]
    worktree = getattr(args, "worktree", None)
    if worktree is not None:
        cmd.append(f"--worktree={worktree}")
    for path in required:
        cmd.extend(["--require", path])
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=3600, check=False)
        report = json.loads(proc.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ToolError("source_bundle_unavailable", "source-only materialization did not return a receipt",
                        EXIT_POLICY, {"worker_clone_ready": False}) from exc
    if not isinstance(report, dict):
        raise ToolError("source_bundle_invalid_receipt", "source-only receipt is not an object", EXIT_POLICY)
    if proc.returncode != 0:
        reason = report.get("reason")
        safe_reason = reason if isinstance(reason, str) and re.fullmatch(r"[A-Z0-9_]+", reason) else "INCOMPLETE"
        raise ToolError("source_bundle_incomplete", safe_reason, EXIT_POLICY, {"worker_clone_ready": False})
    if (
        report.get("state") != "SOURCE_READY"
        or report.get("runtime_verified") is not False
        or report.get("worker_clone_ready") is not False
        or report.get("production_release") is not False
        or (worktree is not None and (report.get("layout") != "DETACHED_WORKTREE" or report.get("pasw_verified") is not False or report.get("worktree_root") != str(Path(worktree).absolute())))
        or type(report.get("repos")) is not int
        or report["repos"] < len(required)
        or not re.fullmatch(r"[0-9a-f]{64}", str(report.get("manifest_sha256", "")))
    ):
        raise ToolError("source_bundle_invalid_receipt", "source-only receipt lacks exact readiness evidence",
                        EXIT_POLICY, {"worker_clone_ready": False})
    return {
        "ok": True,
        "state": "SOURCE_READY",
        "profile": args.profile,
        **({"layout": "DETACHED_WORKTREE", "pasw_verified": False} if worktree is not None else {}),
        "repos": report["repos"],
        "manifest_sha256": report["manifest_sha256"],
        "runtime_verified": False,
        "worker_clone_ready": False,
        "production_release": False,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agent-clone",
        description="Independent agent clone topology (BET-Y1Q1-T1-05 D1 pilot)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--json", action="store_true", help="emit JSON output")

    p = sub.add_parser("create")
    add_common(p)
    p.add_argument("--agent-id", required=True)
    p.add_argument(
        "--delivery-attempt-id",
        required=True,
        help="single delivery-attempt identity; creates agent/<actor>--<attempt>",
    )
    p.add_argument("--source", required=True)
    p.add_argument(
        "--transport-source",
        help="optional local root repository used only to accelerate a verified authority clone",
    )
    p.add_argument(
        "--submodule-source",
        action="append",
        default=[],
        help="repeatable root-gitlink=local-child-repository mapping for accelerated transport",
    )
    p.add_argument("--destination", required=True)
    p.add_argument("--revision")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--no-submodules", action="store_true")
    group.add_argument("--profile", choices=SUBMODULE_PROFILES)
    group.add_argument(
        "--submodule",
        action="append",
        default=[],
        help="initialize only this root gitlink; repeat for multiple paths",
    )
    p.set_defaults(func=cmd_create)

    p = sub.add_parser("source-bundle", help="compose explicit pinned sources only (no worker identity)")
    add_common(p)
    p.add_argument("--profile", choices=("governance", GOVERNANCE_AETHERFORGE_PROFILE), required=True)
    pin_input = p.add_mutually_exclusive_group(required=True)
    pin_input.add_argument("--pins", help="reviewed explicit full-commit source pin JSON")
    pin_input.add_argument("--release-lock", action="store_true", help="use this exact root's committed release child-pin lock")
    p.add_argument("--destination", required=True, help="fresh exclusive bundle directory")
    p.add_argument("--worktree", help="existing clean linked agent worktree; destination is a fresh external receipt directory")
    p.set_defaults(func=cmd_source_bundle)

    p = sub.add_parser("provenance")
    add_common(p)
    p.add_argument("--clone", required=True)
    p.add_argument("--expected-repository", required=True)
    p.add_argument("--output", required=True)
    p.set_defaults(func=cmd_provenance)

    p = sub.add_parser("readiness")
    add_common(p)
    p.add_argument("--clone", required=True)
    p.add_argument("--manifest", required=True)
    p.add_argument("--output", required=True)
    p.set_defaults(func=cmd_readiness)

    p = sub.add_parser("manifest")
    add_common(p)
    p.add_argument("--clone", required=True)
    p.add_argument("--output", required=True)
    p.set_defaults(func=cmd_manifest)

    p = sub.add_parser("verify")
    add_common(p)
    p.add_argument("--clone", required=True)
    p.add_argument("--manifest", required=True)
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("transfer")
    add_common(p)
    p.add_argument("--source-clone", required=True)
    p.add_argument("--source-baseline", required=True)
    p.add_argument("--target-clone", required=True)
    p.add_argument("--target-baseline", required=True)
    p.add_argument(
        "--mode",
        choices=("verification-only",),
        default="verification-only",
        help="v1 only proves an already-manual root-only transfer; it never applies changes",
    )
    p.add_argument(
        "--output",
        help="optional canonical receipt path; exclusive-create only and never overwritten",
    )
    p.add_argument(
        "--strict-gitlinks",
        action="store_true",
        help="read-only proof that changed root gitlinks already advance to remote refs/heads/main",
    )
    p.set_defaults(func=cmd_transfer)

    p = sub.add_parser("changeset")
    add_common(p)
    p.add_argument("--clone", required=True)
    p.add_argument("--baseline", required=True)
    p.add_argument("--output", required=True)
    p.add_argument(
        "--verify-claims",
        action="store_true",
        help="D3 跨仓变更审计: 校验变更路径在 agent claim 范围内",
    )
    p.add_argument("--claims-root", help="authoritative workspace containing workflow runs")
    p.set_defaults(func=cmd_changeset)

    p = sub.add_parser("verify-changeset")
    add_common(p)
    p.add_argument("--clone", required=True)
    p.add_argument("--baseline", required=True)
    p.add_argument("--changeset", required=True)
    p.add_argument("--agent-id", required=True)
    p.add_argument("--delivery-attempt-id")
    p.add_argument("--claims-root", help="same authoritative claims root used to generate changeset")
    p.set_defaults(func=cmd_verify_changeset)

    p = sub.add_parser("retirement-provenance")
    add_common(p)
    p.add_argument("--clone", required=True)
    p.add_argument("--platform-base", required=True)
    p.add_argument("--platform-head", required=True)
    p.set_defaults(func=cmd_retirement_provenance)

    p = sub.add_parser("guard")
    add_common(p)
    p.add_argument("--workspace", required=True)
    p.add_argument("--integration-root")
    p.add_argument(
        "--require-clone",
        action="store_true",
        help="reject agent workspaces without a verified independent-clone identity",
    )
    p.set_defaults(func=cmd_guard)
    return parser


def humanize(result: dict) -> str:
    lines = []
    for key, value in result.items():
        if isinstance(value, (dict, list)):
            value = json.dumps(value, sort_keys=True)
        lines.append(f"{key}: {value}")
    return "\n".join(lines)


def emit(result: dict, pretty: bool) -> None:
    """Write one JSON document to stdout and a summary to stderr."""
    if pretty:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    print(humanize(result), file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result = args.func(args)
    except ToolError as exc:
        error = {"ok": False, "reason": exc.reason, "message": exc.message}
        error.update(exc.details)
        emit(
            error,
            getattr(args, "json", False),
        )
        return exc.exit_code
    except Exception as exc:
        out = {
            "ok": False,
            "reason": "internal_error",
            "message": f"{type(exc).__name__}: {exc}",
        }
        emit(out, getattr(args, "json", False))
        return EXIT_USAGE
    emit(result, getattr(args, "json", False))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
