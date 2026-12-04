#!/usr/bin/env python3
"""
LocalBrain Worker Daemon - Extended lb-task/0.1 Implementation
Track 2: Worker Fleet & Protocol Orchestrator (Agent Beta / Delivery Squad)

Implements:
- GET /health: Health probe
- GET /metrics: Metric counters
- POST /jobs: Asynchronous job submission with strict data_class guard
- GET /jobs/<id>: Async job polling with status, stdout, stderr
Zero third-party pip dependencies required (Python 3.8+ standard library).
"""

import datetime
import hashlib
import hmac
import json
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse

# Global state


def _local_identity():
    """本机稳定标识（**机器事实** ⇒ **不接受请求方声明**）。

    ⚠ 默认取 `socket.gethostname()`（这台机器上实测 = `bot-0X`）。
    ⚠ `LB_IDENTITY_FILE` 指向的身份文件是**可选覆盖**（提案 §1.6 建议：
      由 work-agent `config/machine-anchors.json` 的那一条 anchor 落下来）。
      ⚠ 读不到 ⇒ 退回 hostname 并**写 stderr**（不静默吞掉配置错误）。
    """
    path = (os.environ.get("LB_IDENTITY_FILE") or "").strip()
    if path:
        try:
            with open(path, "r", encoding="utf-8") as fh:
                text = (fh.read() or "").strip()
            if text:
                return text.splitlines()[0].strip()
        except OSError:
            sys.stderr.write("[LB-WORKER] identity file unreadable, fallback to hostname: %s\n" % path)
    return socket.gethostname()


HOSTNAME = _local_identity()
START_TIME = time.time()
JOBS = {}
JOBS_LOCK = threading.Lock()
METRICS = {
    "total": 0,
    "succeeded": 0,
    "failed": 0,
    "rejected": 0,
    "by_cmd": {}
}
METRICS_LOCK = threading.Lock()

# ============================================================================
# lb-task/0.2 · P1 守卫层（**默认全部关闭** ⇒ 0.1 行为逐字节不变）
# ============================================================================
# ⚠ **为什么默认关**：改协议 = 改所有执行节点的 worker 代码 ⇒ 会破坏现有调用方
#   ⇒ 提案 `staging/protocol/LB-TASK-0.2-PROPOSAL-20261028.md` §2 的 **P1** 要求
#   「**只加代码、开关默认关**」，**P2** 才在单节点开开关复测。
# ⚠ **开关口径**：全部来自**环境变量**（部署时用 systemd drop-in 注入）
#   ⇒ **关掉开关即恢复 0.1 行为**（提案 §2 的回退口径），**不需要回滚代码**。
# ⚠ **协议版本号仍是 `lb-task/0.1`**（提案 **P4**：只加能力、不改契约）⇒ 所有 0.1 调用方不受影响。
# ⚠ **本机标识只从机器事实取**（`socket.gethostname()`），**不接受请求方声明**
#   （提案 §1.6）⇒ 伪造 `X-Worker-Id` 头不会改变归属判定。
# ⚠ **秘密只从文件读**（不走 argv / 不走环境变量）⇒ 不进 `ps`、不进 systemd 清单。

def _env_flag(name, default="0"):
    v = (os.environ.get(name, default) or "").strip().lower()
    return v in ("1", "true", "yes", "on")


def _env_int(name, default):
    try:
        return int((os.environ.get(name) or "").strip() or default)
    except ValueError:
        return int(default)


GUARD_AUTH = _env_flag("LB_GUARD_AUTH")
GUARD_LEASE = _env_flag("LB_GUARD_LEASE")
GUARD_DOMAIN = _env_flag("LB_GUARD_DOMAIN")
GUARD_TARGET = _env_flag("LB_GUARD_TARGET_HOST")
GUARD_CONCURRENCY = _env_flag("LB_GUARD_CONCURRENCY")
GUARD_PERSIST = _env_flag("LB_GUARD_PERSIST")
GUARD_CANCEL = _env_flag("LB_GUARD_CANCEL")
REQUIRE_TARGET_HOST = _env_flag("LB_REQUIRE_TARGET_HOST")

MAX_CONCURRENCY = max(1, _env_int("LB_MAX_CONCURRENCY", 1))
QUEUE_MAX = max(1, _env_int("LB_QUEUE_MAX", 8))
ALLOWED_DOMAINS = tuple(sorted({
    d.strip() for d in (os.environ.get("LB_ALLOWED_DOMAINS") or "").split(",") if d.strip()
}))
STATE_DB_PATH = os.environ.get("LB_STATE_DB") or "/var/lib/lb-worker/state.sqlite"
AUTH_KEY_FILE = os.environ.get("LB_AUTH_KEY_FILE") or ""
PLACEMENT_SECRET_FILE = os.environ.get("LB_PLACEMENT_SECRET_FILE") or ""
LEASE_FILE = os.environ.get("LB_LEASE_FILE") or ""
CURRENT_EPOCH_ENV = _env_int("LB_CURRENT_EPOCH", 0)
# ⚠ **epoch 的权威源**（提案 §4 第 4 点）：ops-engine 单点签发，写这个文件；
#   worker **只校验**（不签发、不新建服务）⇒ 原子替换文件即可提升 epoch，**不必重启 worker**
EPOCH_FILE = (os.environ.get("LB_EPOCH_FILE") or "").strip()

# ---- 槽位与队列（并发闸）----
SLOT_LOCK = threading.Lock()
RUNNING = set()
QUEUE = []
PROCS = {}          # job_id → 子进程句柄（取消用）
CANCELLED = set()   # job_id → 已请求取消（执行线程据此保留 cancelled 语义）
JOB_CANCEL_LOCK = threading.Lock()


def _read_secret_file(path):
    """⚠ **秘密只从文件读**；读不到 ⇒ 空串（⇒ 鉴权必然失败 ⇒ 不会静默放行）。"""
    if not path:
        return ""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def _hmac_hex(key, payload):
    return hmac.new(key.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def _sha256_hex(text):
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# 幂等状态持久化（提案 §1.3）
# ---------------------------------------------------------------------------
_STATE_LOCK = threading.Lock()


def _state_conn():
    """打开/建库。⚠ **打不开 ⇒ 抛**（⇒ 守卫开着时不静默退化成内存幂等）。"""
    d = os.path.dirname(STATE_DB_PATH)
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    conn = sqlite3.connect(STATE_DB_PATH, timeout=10)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS idem ("
        " key TEXT PRIMARY KEY, job_id TEXT, state TEXT, snapshot TEXT,"
        " output_sha256 TEXT, effect_digest TEXT, epoch INTEGER,"
        " created_at TEXT, completed_at TEXT, revoked INTEGER DEFAULT 0)"
    )
    conn.commit()
    return conn


def _state_get_idem(key):
    with _STATE_LOCK:
        conn = _state_conn()
        try:
            cur = conn.execute(
                "SELECT job_id, state, snapshot, output_sha256, effect_digest, epoch,"
                " created_at, completed_at, revoked FROM idem WHERE key = ?", (key,))
            row = cur.fetchone()
        finally:
            conn.close()
    if not row:
        return None
    keys = ("job_id", "state", "snapshot", "output_sha256", "effect_digest", "epoch",
            "created_at", "completed_at", "revoked")
    return dict(zip(keys, row))


def _state_put_idem(key, **fields):
    cols = ["key"]
    vals = [key]
    for k, v in fields.items():
        cols.append(k)
        vals.append(v)
    with _STATE_LOCK:
        conn = _state_conn()
        try:
            conn.execute("INSERT OR REPLACE INTO idem (%s) VALUES (%s)"
                         % (",".join(cols), ",".join(["?"] * len(cols))), vals)
            conn.commit()
        finally:
            conn.close()


def _state_revoke(key):
    with _STATE_LOCK:
        conn = _state_conn()
        try:
            conn.execute("UPDATE idem SET revoked = 1, state = 'revoked' WHERE key = ?", (key,))
            conn.commit()
        finally:
            conn.close()


def _state_current_epoch():
    """本机当前 epoch（**worker 只校验，不签发** —— 提案 §4 第 4 点）。

    ⚠ **权威源 = `LB_EPOCH_FILE`**（ops-engine 单点签发、原子替换）
      ⇒ 提升 epoch **不需要重启 worker**。
    ⚠ `LB_CURRENT_EPOCH` 是**兜底下限**（文件缺失/损坏时用它）。
    """
    cur = CURRENT_EPOCH_ENV
    if EPOCH_FILE:
        try:
            with open(EPOCH_FILE, "r", encoding="utf-8") as fh:
                val = int((fh.read() or "0").strip())
            cur = max(cur, val)
        except (OSError, ValueError):
            pass
    return int(cur)


def _lease_known(lease_id, expires_at):
    """租约是否已知。

    ⚠ **两种口径**（缺 `LB_LEASE_FILE` 时是**弱口径**，必须如实标注）：
      ① 配了租约文件 ⇒ 只认文件里登记过的 `lease_id`；
      ② 没配 ⇒ **只校验 `lease_expires_at` 未过期**（任何未过期的 lease_id 都算已知）。
    """
    if LEASE_FILE:
        try:
            with open(LEASE_FILE, "r", encoding="utf-8") as fh:
                table = json.load(fh)
            if lease_id not in table:
                return False
            exp = table.get(lease_id)
            if exp and _expired(exp):
                return False
            return True
        except (OSError, ValueError):
            return False
    return True


def _expired(expires_at):
    """`lease_expires_at` 是否已过期（ISO8601；解析不了 ⇒ 按**过期**处理，不静默放行）。"""
    if not expires_at:
        return False
    text = str(expires_at).strip().replace("Z", "+00:00")
    try:
        when = datetime.datetime.fromisoformat(text)
    except ValueError:
        return True
    if when.tzinfo is None:
        when = when.replace(tzinfo=datetime.timezone.utc)
    return when.timestamp() <= time.time()


# ---------------------------------------------------------------------------
# P1 守卫判定（一次跑完；命中即拒，**按提案 §1.2 的语义分句**）
# ---------------------------------------------------------------------------
def _guard_reject(headers, raw_body, data):
    """返回 (HTTP 码, body) 或 None（None = 放行）。

    ⚠ **顺序有讲究**：鉴权(401) → 租约/epoch(409) → 域(403) → 目标主机(409)
      ⇒ **「未授权」与「身份过期」与「目的地不对」三件事可区分**
      （提案 §1.2 强调：409 与 429 与 401 的区分很关键）。
    """
    if GUARD_AUTH:
        key_id = headers.get("X-LB-Auth-Key", "")
        signature = headers.get("X-LB-Signature", "")
        secret = _read_secret_file(AUTH_KEY_FILE)
        if not secret or not key_id or not signature:
            return 401, {"error": "unauthorized", "reason": "missing_or_invalid_token"}
        expect = _hmac_hex(secret, key_id + ":" + raw_body)
        if not hmac.compare_digest(expect, signature):
            return 401, {"error": "unauthorized", "reason": "missing_or_invalid_token"}

    if GUARD_LEASE:
        cur = _state_current_epoch()
        epoch = data.get("epoch")
        if epoch is not None:
            try:
                epoch_num = int(epoch)
            except (TypeError, ValueError):
                # ⚠ 解析不了 ⇒ 按**旧租约**拒（⚠ 不静默放行，也不得 500）
                return 409, {"error": "stale_lease", "current_epoch": cur,
                             "reason": "epoch_unparsable"}
            if epoch_num < cur:
                return 409, {"error": "stale_lease", "current_epoch": cur}
        lease_id = data.get("lease_id")
        expires_at = data.get("lease_expires_at")
        if expires_at and _expired(expires_at):
            return 409, {"error": "stale_lease", "current_epoch": cur,
                         "lease_expires_at": expires_at}
        if lease_id and not _lease_known(lease_id, expires_at):
            return 409, {"error": "stale_lease", "current_epoch": cur,
                         "lease_expires_at": expires_at}
        if not lease_id and not expires_at and epoch is None:
            return 409, {"error": "stale_lease", "current_epoch": cur, "reason": "lease_required"}

    if GUARD_DOMAIN:
        domain = data.get("domain")
        if not domain or domain not in ALLOWED_DOMAINS:
            return 403, {"error": "domain_not_allowed", "domain": domain,
                         "allowed": list(ALLOWED_DOMAINS)}

    if GUARD_TARGET:
        target_host = data.get("target_host")
        if not target_host:
            if REQUIRE_TARGET_HOST:
                return 409, {"error": "wrong_host", "target_host": None, "this_host": HOSTNAME,
                             "reason": "target_host_required"}
            # ⚠ **弱口径**（如实标注）：未强制要求 target_host ⇒ **不做归属判定**
            #   ⇒ 这是降级模式；复测部署必须同时开 `LB_REQUIRE_TARGET_HOST=1`
        else:
            # ⚠ **请求方声明的本机身份**：**不接受**，但要**交叉核对**
            #   ⇒ 声明与 target_host 矛盾 ⇒ 409（= 「伪造身份头」的可执行负例）
            declared = headers.get("X-Worker-Id") or headers.get("X-Host") or ""
            if declared and declared != target_host:
                return 409, {"error": "wrong_host", "target_host": target_host,
                             "this_host": HOSTNAME, "reason": "identity_header_conflict"}
            if target_host != HOSTNAME:
                return 409, {"error": "wrong_host", "target_host": target_host, "this_host": HOSTNAME}
            secret = _read_secret_file(PLACEMENT_SECRET_FILE)
            if secret:
                token = data.get("placement_token") or ""
                epoch = data.get("epoch") or 0
                expires_at = data.get("lease_expires_at") or ""
                expect = _hmac_hex(secret, "%s|%s|%s" % (target_host, epoch, expires_at))
                if not token or not hmac.compare_digest(expect, token):
                    return 409, {"error": "wrong_host", "target_host": target_host,
                                 "this_host": HOSTNAME, "reason": "placement_token_invalid"}
    return None


# ---------------------------------------------------------------------------
# TaskObject v1.0 admission (T279 Phase 2 第一增量)
# 中立信封 → 内部 lb-task job 的薄转换层; 落回 /jobs 同一守卫/白名单/幂等链。
# 校验口径对齐 projects/runtime/src/runtime/taskobject_adapter.py::_validate_taskobject。
# ---------------------------------------------------------------------------
TASKOBJECT_INTENTS = {"run", "query", "control", "custom"}


def _taskobject_to_job(envelope):
    """TaskObject v1.0 → 内部 job dict。返回 (job, None) 或 (None, error)。"""
    if not isinstance(envelope, dict):
        return None, "envelope must be an object"
    for field in ("id", "intent"):
        if field not in envelope or not str(envelope.get(field, "")).strip():
            return None, "Missing required field: %s" % field
    target = envelope.get("target")
    if not isinstance(target, dict) or "service" not in target or "tool" not in target:
        return None, "Missing target.service / target.tool"
    if envelope.get("intent") not in TASKOBJECT_INTENTS:
        return None, "Invalid intent: %s" % envelope.get("intent")
    raw_params = target.get("params")
    params = raw_params if isinstance(raw_params, dict) else {}
    ttl = envelope.get("ttl")
    try:
        timeout = min(int(ttl) if isinstance(ttl, (int, float)) else 30, 3600)
    except (TypeError, ValueError):
        timeout = 30
    job = {
        # target.tool 走既有 ALLOWED_COMMANDS 白名单 (admission 不放宽任何闸)
        "cmd": str(target.get("tool")),
        "args": params.get("args", []) if isinstance(params.get("args"), list) else [],
        "timeout": timeout,
        # 信封 id 作幂等锚: 同一 TaskObject 重投 ⇒ 同一 job (幂等链复用)
        "idempotency_key": "taskobject:%s" % envelope["id"],
        "data_class": params.get("data_class") or "public",  # 安全默认: 信封未声明 ⇒ public (不默认 internal)
        # 租约三字段透传 (信封顶层执行凭证随信封走, 缺失即 guard 层 lease_required
        # —— 2026-12-04 E2E 第四形态实证: 不透传则合法带租约信封也被误拒)
        "epoch": envelope.get("epoch"),
        "lease_id": envelope.get("lease_id"),
        "lease_expires_at": envelope.get("lease_expires_at"),
        # 溯源: 信封元数据透传 (内部记录, 不参与执行)
        "_taskobject": {
            "id": envelope["id"],
            "intent": envelope["intent"],
            "service": target.get("service"),
            "priority": envelope.get("priority"),
        },
    }
    return job, None
def _spawn(job_id):
    """起执行线程（⚠ 锁外调用，避免嵌套持锁）。"""
    thread = threading.Thread(target=execute_job_async, args=(job_id,), daemon=True)
    thread.start()


def _reserve_slot(job_id):
    """**原子地**占槽或排队。

    ⚠ **占槽与排队上限必须在同一个锁内判定** ⇒ 否则「队列已满」也会先占掉一个槽。
    ⚠ 返回 `("started", None)` / `("queued", pos)` / `("rejected", None)`。
    """
    with SLOT_LOCK:
        if not GUARD_CONCURRENCY or len(RUNNING) < MAX_CONCURRENCY:
            RUNNING.add(job_id)
            return "started", None
        if len(QUEUE) >= QUEUE_MAX:
            return "rejected", None
        QUEUE.append(job_id)
        return "queued", len(QUEUE)


def _release_slot(job_id):
    """释放槽位并把队列头拉起来（⚠ 锁外起线程，避免嵌套持锁）。

    ⚠⚠⚥ **P1 修正**：已被取消的排队任务**不得再被执行**
      ⇒ 否则「取消」只是改了状态字，副作用照样发生（= 取消是假的）。

    ⚠⚠⚥ **一次性守卫**：`cancel` 路径会**同步**释放槽位 ⇒ 执行线程随后再调一次时
      ⇒ **不得重复拉队列**（否则会多起一个任务 ⇒ 并发闸被突破）。
    """
    nxt = None
    with SLOT_LOCK:
        with JOBS_LOCK:
            rec = JOBS.get(job_id)
            if rec is not None and rec.get("slot_released"):
                return          # ⚠ 已释放过 ⇒ 直接返回（幂等）
            if rec is not None:
                rec["slot_released"] = True
        RUNNING.discard(job_id)
        while QUEUE:
            cand = QUEUE.pop(0)
            with JOB_CANCEL_LOCK:
                was_cancelled = cand in CANCELLED
            if was_cancelled:
                with JOBS_LOCK:
                    j = JOBS.get(cand)
                    if j is not None and j.get("status") == "queued":
                        j["status"] = "cancelled"
                        j["exit_code"] = -3
                        j["completed_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
                        j["cancelled_by_client"] = True
                continue
            if GUARD_CONCURRENCY and len(RUNNING) >= MAX_CONCURRENCY:
                QUEUE.insert(0, cand)   # ⚠ 槽位已被别人抢走 ⇒ 放回队首
                break
            RUNNING.add(cand)
            nxt = cand
            break
    if nxt is None:
        return
    with JOBS_LOCK:
        job = JOBS.get(nxt)
        if job is not None:
            job["status"] = "running"
            job["started_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    _spawn(nxt)


def _cgroup_self_dir():
    """本进程所在 cgroup 目录（cgroup v2）。

    ⚠ **必须走 `/proc/self/cgroup` 取相对路径** ⇒ 直接读 `/sys/fs/cgroup/memory.peak`
      拿到的是**根 cgroup（整机）**的峰值 ⇒ 归因错误。
    """
    try:
        with open("/proc/self/cgroup", "r", encoding="utf-8") as fh:
            for line in fh:
                parts = line.strip().split(":", 2)
                if len(parts) == 3 and parts[0] == "0" and parts[1] == "":
                    return "/sys/fs/cgroup" + parts[2]
    except OSError:
        pass
    return "/sys/fs/cgroup"


def _cgroup_snapshot():
    """服务级 cgroup 观测值（⚠ **不是每任务归因** —— 任务共享同一个 service cgroup）。

    ⚠ 提案 §1.4 要求回写「实际峰值与**是否触闸**」⇒ 这里同时读上限与节流计数。
    """
    out = {"memory_peak_kb": None, "memory_limit_kb": None, "memory_limit_hit": None,
           "cpu_usage_usec": None, "cpu_limit": None, "cpu_throttled_count": None,
           "cpu_limit_hit": None, "attribution": "service_cgroup_not_per_job"}
    cg = _cgroup_self_dir()
    out["cgroup_path"] = cg
    try:
        with open(os.path.join(cg, "memory.peak"), "r", encoding="utf-8") as fh:
            out["memory_peak_kb"] = int(fh.read().strip()) // 1024
    except (OSError, ValueError):
        try:
            with open(os.path.join(cg, "memory.current"), "r", encoding="utf-8") as fh:
                out["memory_peak_kb"] = int(fh.read().strip()) // 1024
        except (OSError, ValueError):
            pass
    try:
        with open(os.path.join(cg, "memory.max"), "r", encoding="utf-8") as fh:
            raw = fh.read().strip()
        if raw != "max":
            out["memory_limit_kb"] = int(raw) // 1024
            if out["memory_peak_kb"] is not None:
                out["memory_limit_hit"] = out["memory_peak_kb"] >= out["memory_limit_kb"]
    except (OSError, ValueError):
        pass
    try:
        with open(os.path.join(cg, "cpu.stat"), "r", encoding="utf-8") as fh:
            for line in fh:
                parts = line.split()
                if len(parts) < 2:
                    continue
                if parts[0] == "usage_usec":
                    out["cpu_usage_usec"] = int(parts[1])
                elif parts[0] == "nr_throttled":
                    out["cpu_throttled_count"] = int(parts[1])
    except (OSError, ValueError, IndexError):
        pass
    if out["cpu_throttled_count"] is not None:
        out["cpu_limit_hit"] = out["cpu_throttled_count"] > 0
    try:
        with open(os.path.join(cg, "cpu.max"), "r", encoding="utf-8") as fh:
            raw = fh.read().split()
        if len(raw) == 2 and raw[0] != "max":
            out["cpu_limit"] = {"quota_us": int(raw[0]), "period_us": int(raw[1])}
    except (OSError, ValueError, IndexError):
        pass
    return out



# Security Allowlist for Commands
ALLOWED_COMMANDS = {
    "python3", "python", "bash", "sh", "node", "curl", "wget", "jq", "cat", "ls", "docker"
}

# Data classification policy
def _run_bounded(argv, timeout, capture_output=True, text=True, on_start=None):
    """跑一个子进程，**到点就杀，杀完不回收**，**超时照抛 `TimeoutExpired`**。

    ⚠⚠⚥⚠▣ **⚠ 这里原本是 `subprocess.run(..., timeout=)`** ——
      ⚠ **POSIX 上它在超时后调 `process.wait()`（无限等）**
      ⇒ ⇒ ⚠ **子进程卡在【不可中断】的 I/O 里时，父进程跟着一起挂死**
      ⇒ ⇒ ⚠ **⇒ 而这是一个【常驻服务】** ⇒ ⇒ **挂死 ⇒ ⇒ 整个服务不再接活**
      ⇒ ⇒ ✅ **⇒ 改成【轮询 + 到点就杀 + 杀完不回收】**

    ⚠ **⚠ 这是一份【第二实现】**（⚠ 仓里的 `scripts/_bounded_read.py` 是第一份）
      ⇒ ⇒ ⚠ **⚠ 为什么不能直接用它**：⚠ **本服务是独立部署的**
      （⚠ 自带 `worker.service` · ⚠ 零第三方依赖）⇒ ⇒ ⚠ **只能自带**
      ⇒ ⇒ ⚠ **两份实现不许分叉** ⇒ ⇒ ⚠ **判据必须【两个都钉住】**

    ⚠ **⚠ 超时必须照抛 `TimeoutExpired`**（⚠ 调用方靠它判「超时」）
      ⇒ ⇒ ⚠ **⇒ 与原版的唯一差别**：⚠ **原版超时后无限等，本版到点就杀**
    """
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE)
    # ⚠⚠⚥ **P1 新增**：`on_start` 钩子（⚠ **取消语义**要拿到子进程句柄才能终止它）。
    #   ⚠ **不新增任何 `subprocess.*` 调用点** ⇒ 仓库的「POSIX 陷阱逐处登记」判据不受影响。
    if on_start is not None:
        try:
            on_start(proc)
        except Exception:
            pass
    deadline = time.time() + timeout
    while True:
        try:
            _wait = max(0.0005, min(0.2, deadline - time.time()))
            out, err = proc.communicate(timeout=_wait)
            break
        except subprocess.TimeoutExpired:
            if time.time() >= deadline:
                try:
                    proc.kill()
                except Exception:
                    pass
                try:
                    proc.wait(timeout=0.5)
                except Exception:
                    pass
                # ⚠⚠⚥ **⚠ 照抛**（⚠ 调用方的 `except subprocess.TimeoutExpired` 靠它）
                raise subprocess.TimeoutExpired(argv, timeout)
    if text:
        out = out.decode('utf-8', 'replace') if out is not None else None
        err = err.decode('utf-8', 'replace') if err is not None else None
    return subprocess.CompletedProcess(argv, proc.returncode, out, err)


ALLOWED_DATA_CLASSES = {"public", "internal"}
FORBIDDEN_DATA_CLASSES = {"unit-restricted", "home-private"}

def execute_job_async(job_id):
    """执行一个 job（⚠⚠⚥ **P1：参数只剩 job_id** —— 命令/参数/超时从 `JOBS` 读，
    这样**排队中的任务**可以在被拉起时再取参数 ⇒ 支持并发闸与取消语义）。"""
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is None:
            return
        cmd = job.get("cmd")
        args = job.get("args", [])
        timeout = job.get("timeout", 30)
        job["status"] = "running"
        job["started_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    full_cmd = [cmd] + args

    def _register(proc):
        PROCS[job_id] = proc

    try:
        # ⚠⚠⚥ **⚠ 原本是 `subprocess.run(..., timeout=timeout)`**
        #   ⚠ **POSIX 陷阱**：⚠ 超时后 `process.wait()` ⇒ **无限等**
        #   ⇒ ⇒ ⚠ **⇒ 这是常驻服务 ⇒ ⇒ 挂死 ⇒ ⇒ 整个服务不再接活**
        #   ⇒ ⇒ ✅ **⇒ 改成有界执行**（⚠ 语义对齐：⚠ 超时照抛 `TimeoutExpired`）
        proc = _run_bounded(full_cmd, timeout, capture_output=True, text=True,
                            on_start=_register if GUARD_CANCEL else None)
        exit_code = proc.returncode
        stdout = proc.stdout[:4000]
        stderr = proc.stderr[:2000]
        status = "succeeded" if exit_code == 0 else "failed"
    except subprocess.TimeoutExpired:
        exit_code = -1
        stdout = ""
        stderr = f"Job timed out after {timeout} seconds"
        status = "failed"
    except Exception as e:
        exit_code = -2
        stdout = ""
        stderr = f"Execution error: {str(e)}"
        status = "failed"

    # ⚠⚠⚥ **P1**：被取消的任务**保留 cancelled 语义**（否则终止信号会被算成 failed）
    with JOB_CANCEL_LOCK:
        if job_id in CANCELLED:
            status = "cancelled"
            exit_code = -3
            stdout = stdout or ""
            stderr = stderr or "cancelled by client"

    with JOBS_LOCK:
        JOBS[job_id]["status"] = status
        JOBS[job_id]["exit_code"] = exit_code
        JOBS[job_id]["stdout"] = stdout
        JOBS[job_id]["stderr"] = stderr
        JOBS[job_id]["completed_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        if GUARD_PERSIST:
            # ⚠⚠⚥ **F17（部分）**：回写**服务级 cgroup** 观测值（⚠ **不是每任务归因**）
            JOBS[job_id]["resource_sample"] = _cgroup_snapshot()

    with METRICS_LOCK:
        if status == "succeeded":
            METRICS["succeeded"] += 1
        elif status != "cancelled":
            METRICS["failed"] += 1

    PROCS.pop(job_id, None)

    # ⚠⚠⚥ **P1**：幂等状态持久化落库（提案 §1.3）⇒ **跨 worker 重启**同键仍可命中
    if GUARD_PERSIST:
        key = JOBS.get(job_id, {}).get("idempotency_key")
        if key:
            try:
                _state_put_idem(
                    key,
                    job_id=job_id,
                    state=status,
                    snapshot=json.dumps(JOBS.get(job_id, {}), ensure_ascii=False),
                    output_sha256=_sha256_hex(stdout),
                    effect_digest=_sha256_hex((stdout or "") + "\n" + (stderr or "")),
                    epoch=JOBS.get(job_id, {}).get("epoch"),
                    completed_at=JOBS.get(job_id, {}).get("completed_at"),
                )
            except Exception as e:
                sys.stderr.write("[LB-WORKER] idempotency persist failed: %s\n" % e)

    # ⚠⚠⚥ **P1**：释放槽位并把队列头拉起来
    _release_slot(job_id)


class LBTaskHandler(BaseHTTPRequestHandler):
    def _send_json(self, status_code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/health":
            self._send_json(200, {
                "ok": True,
                "worker_id": HOSTNAME,
                "protocol": "lb-task/0.1",
                "taskobject_admission": True,  # T279 Phase 2: POST /tasks 收 TaskObject v1.0 信封
                "uptime_seconds": int(time.time() - START_TIME),
                # ⚠⚠⚥ **P1（附加字段，不改 0.1 契约）**：当前开着的守卫开关
                #   ⇒ 复测时能确认「这台机到底开了哪些闸」（⚠ 0.1 调用方不受影响）
                "guards": {
                    "auth": GUARD_AUTH,
                    "lease": GUARD_LEASE,
                    "domain": GUARD_DOMAIN,
                    "target_host": GUARD_TARGET,
                    "concurrency": GUARD_CONCURRENCY,
                    "persist": GUARD_PERSIST,
                    "cancel": GUARD_CANCEL,
                    "require_target_host": REQUIRE_TARGET_HOST,
                    "max_concurrency": MAX_CONCURRENCY,
                    "allowed_domains": list(ALLOWED_DOMAINS),
                    "current_epoch": _state_current_epoch() if GUARD_LEASE else CURRENT_EPOCH_ENV,
                    "state_db": STATE_DB_PATH if GUARD_PERSIST else None,
                    "running": len(RUNNING),
                    "queued": len(QUEUE)
                }
            })
            return

        if path == "/metrics":
            with METRICS_LOCK:
                metrics_copy = dict(METRICS)
            self._send_json(200, {
                "worker_id": HOSTNAME,
                "metrics": metrics_copy
            })
            return

        if path.startswith("/jobs/"):
            job_id = path[len("/jobs/"):]
            with JOBS_LOCK:
                job = JOBS.get(job_id)
            if not job:
                self._send_json(404, {"error": f"job not found: {job_id}"})
                return
            self._send_json(200, job)
            return

        self._send_json(404, {"error": "not found"})

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        # ⚠⚠⚥ **P1：撤回（revoke）** —— 同键重提必须 409 且**不得重放副作用**（提案 §1.3）
        if path.startswith("/jobs/") and path.endswith("/revoke"):
            self._handle_revoke(path[len("/jobs/"):-len("/revoke")])
            return

        # TaskObject v1.0 admission (T279 Phase 2): /tasks 与 /jobs 共用 body 解析,
        # 转换后落回同一守卫/白名单/幂等/并发链 —— admission 层不放宽任何闸。
        if path not in ("/jobs", "/tasks"):
            self._send_json(404, {"error": "not found"})
            return

        content_length = int(self.headers.get("Content-Length", 0))
        if content_length <= 0 or content_length > 65536:
            self._send_json(400, {"error": "invalid content length"})
            return

        try:
            body = self.rfile.read(content_length).decode("utf-8")
            data = json.loads(body)
        except Exception as e:
            self._send_json(400, {"error": f"invalid json: {str(e)}"})
            return

        if path == "/tasks":
            job, t_err = _taskobject_to_job(data)
            if t_err is not None:
                with METRICS_LOCK:
                    METRICS["rejected"] += 1
                self._send_json(400, {"error": "invalid taskobject: %s" % t_err,
                                      "protocol": "taskobject/v1.0"})
                return
            data = job  # 语义降级: 以 /jobs 形态走原链

        # ⚠⚠⚥ **P1 守卫（默认关 ⇒ 0.1 下整段跳过）**
        if not isinstance(data, dict):
            self._send_json(400, {"error": "invalid json: body must be an object"})
            return
        guard = _guard_reject(self.headers, body, data)
        if guard is not None:
            code, payload = guard
            with METRICS_LOCK:
                METRICS["rejected"] += 1
            self._send_json(code, payload)
            return

        cmd = data.get("cmd")
        args = data.get("args", [])
        timeout = min(int(data.get("timeout", 30)), 3600)  # max 1 hour for crawlers
        data_class = data.get("data_class")
        idempotency_key = data.get("idempotency_key")

        # 1. Validate data classification boundary
        if data_class in FORBIDDEN_DATA_CLASSES:
            with METRICS_LOCK:
                METRICS["rejected"] += 1
            self._send_json(400, {
                "error": f"data_class not allowed: {data_class} (protocol boundary rejection)",
                "data_class": data_class
            })
            return

        if data_class not in ALLOWED_DATA_CLASSES:
            with METRICS_LOCK:
                METRICS["rejected"] += 1
            self._send_json(400, {
                "error": f"unrecognized data_class: {data_class}",
                "allowed": list(ALLOWED_DATA_CLASSES)
            })
            return

        # 2. Validate command allowlist
        if not cmd or cmd not in ALLOWED_COMMANDS:
            with METRICS_LOCK:
                METRICS["rejected"] += 1
            self._send_json(400, {
                "error": f"cmd not allowed: {cmd}",
                "allowed": list(ALLOWED_COMMANDS)
            })
            return

        # 3. Idempotency Check
        # ⚠⚠⚥ **P1**：持久化优先（提案 §1.3）⇒ **跨 worker 重启**同键仍命中；
        #   **撤回了的键 ⇒ 409 revoked**（不得重放副作用）。
        if idempotency_key:
            if GUARD_PERSIST:
                try:
                    row = _state_get_idem(idempotency_key)
                except Exception as e:
                    with METRICS_LOCK:
                        METRICS["rejected"] += 1
                    self._send_json(503, {"error": "state_store_unavailable", "reason": type(e).__name__})
                    return
                if row:
                    if row.get("revoked"):
                        with METRICS_LOCK:
                            METRICS["rejected"] += 1
                        self._send_json(409, {
                            "error": "revoked",
                            "idempotency_key": idempotency_key,
                            "job_id": row.get("job_id")
                        })
                        return
                    snapshot = {}
                    try:
                        snapshot = json.loads(row.get("snapshot") or "{}")
                    except ValueError:
                        snapshot = {}
                    snapshot.setdefault("job_id", row.get("job_id"))
                    snapshot.setdefault("idempotency_key", idempotency_key)
                    snapshot["deduplicated"] = True
                    snapshot["idempotency_persisted"] = True
                    self._send_json(200, snapshot)
                    return
            else:
                with JOBS_LOCK:
                    for jid, existing in JOBS.items():
                        if existing.get("idempotency_key") == idempotency_key:
                            self._send_json(200, {
                                **existing,
                                "deduplicated": True
                            })
                            return

        # 4. Generate Job
        job_id = uuid.uuid4().hex[:12]
        job_record = {
            "protocol": "lb-task/0.1",
            "job_id": job_id,
            "status": "pending",
            "cmd": cmd,
            "args": args,
            "timeout": timeout,
            "data_class": data_class,
            "idempotency_key": idempotency_key,
            "submitted_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "exit_code": None,
            "stdout": "",
            "stderr": "",
            "deduplicated": False
        }
        # ⚠⚠⚥ **P1**：把 0.2 的归属字段**回显**（便于取证：谁派给谁的）
        for _field in ("domain", "epoch", "lease_id", "lease_expires_at", "target_host"):
            if _field in data:
                job_record[_field] = data[_field]

        with JOBS_LOCK:
            JOBS[job_id] = job_record

        with METRICS_LOCK:
            METRICS["total"] += 1
            METRICS["by_cmd"][cmd] = METRICS["by_cmd"].get(cmd, 0) + 1

        # ⚠⚠⚥ **P1：并发闸**（提案 §1.4）—— 超限 ⇒ **排队**（202 + queued=true），不是并发跑
        # ⚠ **顺序很重要**：**先占槽/排队，再落幂等状态**
        #   ⇒ 队列满（429）时**不留 pending 幂等行**
        #   （否则同键重提会被误判成「已去重」，而那个任务其实从没跑过）
        outcome, position = _reserve_slot(job_id)
        if outcome == "rejected":
            with JOBS_LOCK:
                JOBS.pop(job_id, None)
            with METRICS_LOCK:
                METRICS["rejected"] += 1
            self._send_json(429, {
                "error": "queue_full",
                "queued": len(QUEUE),
                "running": len(RUNNING),
                "max_concurrency": MAX_CONCURRENCY,
                "queue_max": QUEUE_MAX
            })
            return

        # ⚠⚠⚥ **P1：先落幂等状态**（⚠ 崩溃/重启后同键仍能命中 ⇒ 不会重放副作用）
        if GUARD_PERSIST and idempotency_key:
            try:
                _state_put_idem(
                    idempotency_key,
                    job_id=job_id,
                    state="pending",
                    snapshot=json.dumps(job_record, ensure_ascii=False),
                    epoch=data.get("epoch"),
                    created_at=job_record["submitted_at"],
                )
            except Exception as e:
                # ⚠⚠⚥ **落库失败 ⇒ 不静默退化**：撤掉占槽、撤掉任务、报 503
                #   （否则任务会跑，但**幂等保护已失效** ⇒ 崩溃重放无从谈起）
                sys.stderr.write("[LB-WORKER] idempotency persist failed: %s\n" % e)
                _release_slot(job_id)
                with JOBS_LOCK:
                    JOBS.pop(job_id, None)
                with METRICS_LOCK:
                    METRICS["rejected"] += 1
                self._send_json(503, {"error": "state_store_unavailable",
                                      "reason": type(e).__name__})
                return

        if outcome == "queued":
            with JOBS_LOCK:
                JOBS[job_id]["status"] = "queued"
                JOBS[job_id]["queued"] = True
                JOBS[job_id]["queue_position"] = position
        else:
            _spawn(job_id)

        # Return 202 Accepted with job descriptor
        self._send_json(202, job_record)

    # ⚠⚠⚥ **P1：撤回（revoke）** —— 把幂等键标成 revoked ⇒ 同键重提 409
    def _handle_revoke(self, job_id):
        if not GUARD_PERSIST:
            self._send_json(501, {"error": "revoke_not_enabled", "protocol": "lb-task/0.1"})
            return
        with JOBS_LOCK:
            job = JOBS.get(job_id)
        if not job:
            self._send_json(404, {"error": f"job not found: {job_id}"})
            return
        key = job.get("idempotency_key")
        if not key:
            self._send_json(400, {"error": "job has no idempotency_key"})
            return
        try:
            _state_revoke(key)
        except Exception as e:
            self._send_json(503, {"error": "state_store_unavailable", "reason": type(e).__name__})
            return
        with JOBS_LOCK:
            job["revoked"] = True
        self._send_json(200, {"job_id": job_id, "status": "revoked", "idempotency_key": key})

    # ⚠⚠⚥ **P1：取消（cancel）** —— 终止子进程 + 释放槽位（提案 §1.4）
    def do_DELETE(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if not path.startswith("/jobs/"):
            self._send_json(404, {"error": "not found"})
            return
        job_id = path[len("/jobs/"):]
        if not GUARD_CANCEL:
            # ⚠ 开关关 ⇒ 与 0.1 一致（未实现的方法由基类返回 501）
            self._send_json(501, {"error": "cancel_not_enabled", "protocol": "lb-task/0.1"})
            return
        with JOBS_LOCK:
            job = JOBS.get(job_id)
        if not job:
            self._send_json(404, {"error": f"job not found: {job_id}"})
            return
        if job.get("status") in ("succeeded", "failed", "cancelled"):
            self._send_json(200, {"job_id": job_id, "status": job.get("status"),
                                  "exit_code": job.get("exit_code")})
            return
        with JOB_CANCEL_LOCK:
            CANCELLED.add(job_id)
        proc = PROCS.get(job_id)
        if proc is not None:
            try:
                proc.terminate()
            except Exception:
                pass
            # ⚠ 给它一点时间自己退；不退再杀（⚠ **不回收** ⇒ 不引入无界等待）
            deadline = time.time() + 2.0
            while time.time() < deadline:
                if proc.poll() is not None:
                    break
                time.sleep(0.05)
            if proc.poll() is None:
                try:
                    proc.kill()
                except Exception:
                    pass
        with JOBS_LOCK:
            job["status"] = "cancelled"
            job["exit_code"] = -3
            job["completed_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            job["cancelled_by_client"] = True
        # ⚠⚠⚥ **同步释放槽位**（提案 §1.4「DELETE ⇒ 释放租约/槽位」）
        #   ⇒ 释放是**确定**的，不依赖执行线程何时收尾（异步释放会让
        #     「刚 cancel 完就派下一个任务」的那个任务先排队一轮）。
        #   ⚠ 一次性守卫在 `_release_slot` 内 ⇒ 执行线程随后的那次调用是**幂等空操作**。
        _release_slot(job_id)
        self._send_json(200, {"job_id": job_id, "status": "cancelled", "exit_code": -3})

    def log_message(self, format, *args):
        # Concise logging
        sys.stderr.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {format % args}\n")


def run_server(port=8080, host=None):
    # 默认监听所有网卡（worker 面向实验网提供执行面，由 PVE 防火墙与协议层把关）。
    # 测试实例用 LB_WORKER_HOST=127.0.0.1 只绑回环，避免把可执行作业的服务暴露到所有网卡。
    server_address = (host or os.environ.get("LB_WORKER_HOST") or "0.0.0.0", port)
    httpd = HTTPServer(server_address, LBTaskHandler)
    sys.stderr.write(f"[LB-WORKER] Server listening on http://{server_address[0]}:{port} (host={HOSTNAME})\n")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        sys.stderr.write("\n[LB-WORKER] Stopping server...\n")
        httpd.server_close()


if __name__ == "__main__":
    port = int(os.environ.get("LB_WORKER_PORT", 8080))
    run_server(port)
