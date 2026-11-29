#!/usr/bin/env python3
"""gate-disparity-triage.py — 门禁快照与物理实测的差异分诊器。

为什么存在（2026-11-29 实测，measured_from = mini / omostation）:

`bin/panorama/materialize-agent-brief.py` 物化 agent-brief 时把健康读数**显式拆成两轨**:
快照（`health.snapshot`）与物理实测（契约文本「当快照滞后时以底层物理探针实测为准」）。
**第二轨至今没有执行面** —— 仓内只有 `GATE_REVERIFY_SCRIPTS` 映射表与两段渲染行动项
文案的辅助函数, 三样都停在「告诉人该跑什么」: 不跑、不判定、不留结构化结果。

后果是三种性质完全不同的失败被压平成同一行红字（2026-11-29 实测快照
`health.snapshot.gates_failing = ["A4", "A6", "A9"]`）:

- A4: 物理实测已绿 ⇒ 快照滞后, 无事可做
- A6: 物理实测确实红 ⇒ 真问题, 根因在宿主
- A9: 探针按契约拒绝执行 ⇒ 既不能证真也不能证伪

照单执行的人会对 A4 做无效修复, 会把 A9 的「探针没跑起来」误读成「A9 坏了」——
后者正是本仓「陈旧检出会伪造结论」族。

本工具把这件事机械化: 对每个门禁按**它自己的判据源**做物理实测, 归成四类,
并把下面这条钉成硬不变量。

硬不变量（贯穿全文件）:

    探针没跑成 ≠ 绿。

只有底层探针真的产出了读数才可能判 PASS。探针缺失 / 超时 / 输出不可解析 /
按契约拒绝执行, 一律不是绿。

读面（第二轨的快照侧）按**候选链**解析, 不绑定单一路径: 写方由 launchd 带
profile env 写出 `OMOSTATION_STATE_ROOT` 根下那份, 读方在交互 shell / 交付
worktree 里没有那个 env —— 只认单一路径会把「仓根冻结副本」当成现场读数。
候选链按**声明优先级**取第一个可读的（env → 服务注册表声明 → 仓根副本）,
并把读到的是哪一份、有没有排班写方一并报出; 另有更新的读数时报
``newer_candidate_exists``, 不把旧读数冒充最新。

用法::

    python3 bin/gac/gate-disparity-triage.py --json
    python3 bin/gac/gate-disparity-triage.py --gate A4 --gate A6
    python3 bin/gac/gate-disparity-triage.py --plan --json
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = "gate-disparity-triage/v1"

# 物化 agent-brief 的读面。写方（materialize-agent-brief.py，由 launchd 带 profile env 拉起）
# 与读方用同一条路径表达式，但读方在交互 shell / 交付 worktree 里没有那个 env ——
# 落到的仓根副本没有排班写方（AGENTS.md §1.8），会冻结。
BRIEF_RELATIVE = Path("runtime") / "dashboard" / "agent-brief.json"
SERVICES_REGISTRY_RELATIVE = Path(".omo") / "_truth" / "registry" / "services.yaml"
STATE_ROOT_ENV = "OMOSTATION_STATE_ROOT"

SOURCE_EXPLICIT = "explicit"
SOURCE_PROFILE_ENV = "profile_env"
SOURCE_PROFILE_REGISTRY = "profile_registry"
SOURCE_CODE_ROOT = "code_root"

GATE_IDS = ("A1", "A2", "A3", "A4", "A5", "A6", "A7", "A8", "A9", "RF0", "RC-DL")

CLASS_SELF_HEALED = "self_healed"
CLASS_REAL_FAILING = "real_failing"
CLASS_PROBE_UNAVAILABLE = "probe_unavailable"
CLASS_PRECONDITION_BLOCKED = "precondition_blocked"

VERDICT_PASS = "PASS"
VERDICT_FAIL = "FAIL"
VERDICT_UNMEASURED = "UNMEASURED"

# 采集器自身的 verdict 词表 → 本工具的实测判定。
# UNAVAILABLE / DEFERRED 都不是「红」也不是「绿」: 前者是证据取不到, 后者是采集器
# **有意跳过**（仓内既有语义 DEFERRED_REASON: 「a deferral is never reported as a
# source failure」）—— 两者都归入 probe_unavailable, 不冒充真红也不冒充绿。
PANORAMA_VERDICT_FAILING = frozenset({"FAIL", "ABSENT", "NOT_ADMITTED", "PARTIAL"})
PANORAMA_VERDICT_UNMEASURED = frozenset({"UNAVAILABLE", "DEFERRED"})

# 采集器按契约拒绝执行时抛出的具名前置条件 —— 测量没做成, 不是红。
PRECONDITION_NAMES = (
    "projection_code_root_not_current_main",
    "projection_code_root_dirty",
    "projection_omo_gitlink_unavailable",
    "projection_ecos_gitlink_unavailable",
    "projection_omo_checkout_not_at_gitlink",
    "projection_ecos_checkout_not_at_gitlink",
    "projection_omo_checkout_dirty",
    "projection_ecos_checkout_dirty",
    "projection_collector_not_at_bound_commit",
    "projection_value_meter_not_at_bound_commit",
    "projection_dashboard_identity_unbound",
    "projection_dashboard_release_invalid",
    "projection_dashboard_not_current_main",
    "projection_dashboard_tree_dirty",
    "projection_release_identity_helper_missing",
    "projection_release_identity_invalid",
)

# 门禁 → 它自己的判据源。A6/A7/RF0 三项必须与 panorama-collect.py 的
# GATE_REVERIFY_SCRIPTS 逐字一致（运行时校验, 见 check_mapping_mirror）。
JUDGE_SOURCES: dict[str, dict] = {
    "A1": {"kind": "gate-health-check", "script": "bin/gac/gate-health-check.py", "timeout": 180},
    "A2": {"kind": "gate-health-check", "script": "bin/gac/gate-health-check.py", "timeout": 180},
    "A3": {"kind": "gate-health-check", "script": "bin/gac/gate-health-check.py", "timeout": 180},
    "A4": {"kind": "gate-health-check", "script": "bin/gac/gate-health-check.py", "timeout": 180},
    "A5": {"kind": "gate-health-check", "script": "bin/gac/gate-health-check.py", "timeout": 180},
    "A6": {"kind": "verifier-ok", "script": "bin/gac/orca-r0-verify.py", "timeout": 60},
    "A7": {"kind": "verifier-ok", "script": "bin/gac/multica-as0-verify.py", "timeout": 300},
    "A8": {"kind": "panorama-gates", "script": "bin/panorama/panorama-collect.py", "timeout": 300},
    "A9": {"kind": "panorama-gates", "script": "bin/panorama/panorama-collect.py", "timeout": 300},
    "RF0": {"kind": "verifier-ok", "script": "bin/gac/ruflo-rf0-verify.py", "timeout": 90},
    "RC-DL": {"kind": "verifier-ok", "script": "bin/gac/reference-cell-dl-verify.py", "timeout": 30},
}


class TriageError(RuntimeError):
    """工具自身不可用（判据表漂移 / 参数非法）—— 与「探针没跑成」区分开。"""


def default_code_root() -> Path:
    return Path(__file__).resolve().parents[2]


def declared_profile_state_root(code_root: Path) -> Path | None:
    """服务注册表里声明的运行态根 —— 出现多个不同声明时不猜。"""
    registry = code_root / SERVICES_REGISTRY_RELATIVE
    try:
        text = registry.read_text(encoding="utf-8")
    except OSError:
        return None
    values = {m.group(1).strip() for m in re.finditer(r"OMOSTATION_STATE_ROOT:\s*(\S+)", text)}
    if len(values) != 1:
        return None
    return Path(next(iter(values))).expanduser()


def brief_candidates(code_root: Path) -> list[dict]:
    """物化 brief 的候选读面（调用时刻解析，不在 import 时冻结）。"""
    candidates: list[dict] = []
    seen: set[Path] = set()
    env = os.environ.get(STATE_ROOT_ENV)
    if env:
        candidates.append(
            {"kind": SOURCE_PROFILE_ENV, "path": Path(env).expanduser() / BRIEF_RELATIVE,
             "has_scheduled_writer": True}
        )
    declared = declared_profile_state_root(code_root)
    if declared is not None:
        candidates.append(
            {"kind": SOURCE_PROFILE_REGISTRY, "path": declared / BRIEF_RELATIVE,
             "has_scheduled_writer": True}
        )
    candidates.append(
        {"kind": SOURCE_CODE_ROOT, "path": code_root / BRIEF_RELATIVE, "has_scheduled_writer": False}
    )
    deduped: list[dict] = []
    for cand in candidates:
        if cand["path"] in seen:
            continue
        seen.add(cand["path"])
        deduped.append(cand)
    return deduped


def _brief_reading_at(path: Path) -> str | None:
    """brief 内嵌的读数时间 —— 判「哪份最新」用内容里的时间戳，不用文件 mtime。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    health = data.get("health") if isinstance(data.get("health"), dict) else {}
    snapshot = health.get("snapshot") if isinstance(health.get("snapshot"), dict) else {}
    for value in (snapshot.get("snapshot_at"), health.get("generated_at"), data.get("generated_at")):
        if isinstance(value, str) and value:
            return value
    return None


def _reading_sort_key(value: str) -> tuple[int, float, str]:
    try:
        return (1, datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp(), value)
    except ValueError:
        return (0, 0.0, value)


def resolve_brief(code_root: Path, explicit: Path | None) -> dict:
    """解析物化 brief 的读面：按**声明优先级**取第一个可读的候选。

    优先级: env 声明 → 服务注册表声明 → 仓根副本。env 是运行者的显式指定,
    优先于注册表的推断; 仓根副本没有排班写方(会冻结), 只在前两者都读不到时兜底。
    若另有候选的读数更新, 如实报 ``newer_candidate_exists`` —— 不把旧读数当最新。
    """
    if explicit is not None:
        return {
            "path": explicit,
            "kind": SOURCE_EXPLICIT,
            "has_scheduled_writer": None,
            "newer_candidate_exists": False,
            "candidates": [],
        }
    candidates = brief_candidates(code_root)
    infos: list[dict] = []
    for cand in candidates:
        reading_at = _brief_reading_at(cand["path"])
        infos.append(
            {
                "kind": cand["kind"],
                "path": str(cand["path"]),
                "readable": reading_at is not None,
                "reading_at": reading_at,
                "has_scheduled_writer": cand["has_scheduled_writer"],
            }
        )
    chosen: dict | None = None
    for info in infos:
        if info["readable"]:
            chosen = info
            break
    if chosen is None:
        fallback = infos[0]
        return {
            "path": Path(fallback["path"]),
            "kind": fallback["kind"],
            "has_scheduled_writer": fallback["has_scheduled_writer"],
            "newer_candidate_exists": False,
            "candidates": infos,
        }
    newest = max(
        (i for i in infos if i["readable"]),
        key=lambda i: _reading_sort_key(i["reading_at"]),
    )
    return {
        "path": Path(chosen["path"]),
        "kind": chosen["kind"],
        "has_scheduled_writer": chosen["has_scheduled_writer"],
        "newer_candidate_exists": newest["path"] != chosen["path"],
        "candidates": infos,
    }


def _git_text(root: Path, *args: str) -> str:
    try:
        r = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return (r.stdout or "").strip() if r.returncode == 0 else ""


def _run(argv: list[str], cwd: Path, timeout: int) -> tuple[int | None, str, str]:
    """返回 (returncode, stdout, stderr)。returncode=None 表示没跑成（超时/OS 错）。"""
    try:
        r = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            cwd=str(cwd),
            timeout=timeout,
            check=False,
        )
        return r.returncode, r.stdout or "", r.stderr or ""
    except subprocess.TimeoutExpired:
        return None, "", "timeout"
    except OSError as exc:
        return None, "", f"oserror:{exc}"


def extract_reverify_scripts(panorama_path: Path) -> dict[str, str]:
    """从 panorama-collect.py 源码里取出 GATE_REVERIFY_SCRIPTS 字面量。

    用 AST 取而不是 import: panorama-collect.py 在模块层就要 host support 目录,
    普通检出里 import 会直接失败 —— 而本工具必须能在任意检出里跑。
    """
    try:
        tree = ast.parse(panorama_path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return {}
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(
            isinstance(t, ast.Name) and t.id == "GATE_REVERIFY_SCRIPTS" for t in node.targets
        ):
            continue
        try:
            value = ast.literal_eval(node.value)
        except ValueError:
            return {}
        if isinstance(value, dict):
            return {str(k): str(v) for k, v in value.items()}
    return {}


def check_mapping_mirror(code_root: Path) -> dict:
    """A6/A7/RF0 的判据源必须与 panorama-collect.py 的 GATE_REVERIFY_SCRIPTS 一致。

    两份表各自漂移过一次就会让「按判据源复检」变成复检错脚本 —— 所以这里在运行时
    逐字比对, 漂了就是工具不可用（exit 3）, 不是「复检结果」。
    """
    panorama = code_root / "bin/panorama/panorama-collect.py"
    if not panorama.is_file():
        return {"checked": False, "reason": "panorama_collect_missing", "drift": []}
    upstream = extract_reverify_scripts(panorama)
    if not upstream:
        return {"checked": False, "reason": "reverify_table_not_found", "drift": []}
    drift = []
    for gid, script in sorted(upstream.items()):
        mine = JUDGE_SOURCES.get(gid, {}).get("script")
        if mine != script:
            drift.append(f"{gid}: 本工具={mine!r} panorama={script!r}")
    for gid in ("A6", "A7", "RF0"):
        if gid in upstream and gid not in JUDGE_SOURCES:
            drift.append(f"{gid}: 本工具缺该门禁")
    return {"checked": True, "reason": None, "drift": drift, "upstream": upstream}


def load_snapshot(brief: dict) -> dict:
    """读物化 brief 的快照轨。读不到就是读不到 —— 绝不静默说「无失败门禁」。"""
    brief_path = brief["path"]
    provenance = {
        "source": str(brief_path),
        "source_kind": brief.get("kind"),
        "source_has_scheduled_writer": brief.get("has_scheduled_writer"),
        "newer_candidate_exists": brief.get("newer_candidate_exists", False),
        "candidates": brief.get("candidates", []),
    }
    try:
        raw = brief_path.read_text(encoding="utf-8")
    except OSError as exc:
        return {"available": False, "error": f"brief_unreadable:{type(exc).__name__}",
                "failing_gates": [], **provenance}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return {"available": False, "error": f"brief_unparsable:{exc}", "failing_gates": [],
                **provenance}
    if not isinstance(data, dict):
        return {"available": False, "error": "brief_not_an_object", "failing_gates": [],
                **provenance}
    health = data.get("health") if isinstance(data.get("health"), dict) else {}
    snapshot = health.get("snapshot") if isinstance(health.get("snapshot"), dict) else {}
    failing = snapshot.get("gates_failing")
    if failing is None:
        failing = health.get("gates_failing")
    failing_list = [str(g) for g in failing] if isinstance(failing, list) else []
    return {
        "available": True,
        "error": None,
        "snapshot_at": snapshot.get("snapshot_at") or health.get("generated_at") or data.get("generated_at"),
        "gates_total": snapshot.get("gates_total", health.get("gates_total")),
        "gates_pass": snapshot.get("gates_pass", health.get("gates_pass")),
        "failing_gates": failing_list,
        "reading_alignment": health.get("reading_alignment"),
        **provenance,
    }


def probe_gate_health(script: Path, cwd: Path, timeout: int) -> dict:
    """一次调用产出 A1..A5 的物理读数。"""
    if not script.is_file():
        return {"state": "missing", "detail": f"probe missing: {script}", "gates": {}}
    code, out, err = _run([sys.executable, str(script), "--json"], cwd, timeout)
    if code is None:
        return {"state": "error", "detail": err or "probe did not complete", "gates": {}}
    try:
        data = json.loads(out)
    except json.JSONDecodeError as exc:
        return {
            "state": "error",
            "detail": f"probe output unparsable: {exc}",
            "stderr": err.strip()[:400],
            "gates": {},
        }
    gates: dict[str, dict] = {}
    for g in (data.get("gates") if isinstance(data, dict) else None) or []:
        if not isinstance(g, dict):
            continue
        gid = str(g.get("gate", "")).split()[0] if str(g.get("gate", "")).strip() else ""
        if gid:
            gates[gid] = {"ok": bool(g.get("ok")), "detail": str(g.get("output", ""))}
    if not gates:
        return {"state": "error", "detail": "probe payload carries no gates", "gates": {}}
    return {"state": "ok", "detail": "", "gates": gates}


def summarize_payload(data: dict) -> str:
    """从 verifier 载荷里抽一句人读诊断。

    空的 detail 等于没测 —— 读者只能看到一个「FAIL」而不知道该看哪一条。
    """
    for key in ("detail", "reason", "error", "message"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    checks = data.get("checks")
    if isinstance(checks, dict) and checks:
        failed = sorted(str(k) for k, v in checks.items() if v is not True)
        return f"failed_checks={','.join(failed) if failed else '(none)'}"
    probes = data.get("probes")
    if isinstance(probes, dict):
        results = probes.get("results")
        if isinstance(results, list):
            passed = probes.get("passed")
            total = len(results)
            failed = [
                str(r.get("id") or r.get("probe") or "?")
                for r in results
                if isinstance(r, dict) and r.get("ok") is not True
            ]
            head = f"probes passed={passed if passed is not None else '?'}/{total}"
            return head + (f" failed={','.join(failed)}" if failed else "")
    for key in ("api_results", "results", "topology", "trust"):
        rows = data.get(key)
        if isinstance(rows, list) and rows and isinstance(rows[0], dict):
            failed = [
                str(r.get("id") or "?")
                for r in rows
                if isinstance(r, dict) and r.get("ok") is not True
            ]
            return f"{key} failed={','.join(failed) if failed else '(none)'}"
    return ""


def probe_verifier(script: Path, cwd: Path, timeout: int) -> dict:
    """跑一个 `--json` verifier, 归一化成可判定的读数。"""
    if not script.is_file():
        return {"state": "missing", "detail": f"probe missing: {script}"}
    code, out, err = _run([sys.executable, str(script), "--json"], cwd, timeout)
    if code is None:
        return {"state": "error", "detail": err or "probe did not complete"}
    try:
        data = json.loads(out)
    except json.JSONDecodeError as exc:
        return {
            "state": "error",
            "detail": f"probe output unparsable: {exc}",
            "stderr": err.strip()[:400],
        }
    if not isinstance(data, dict) or not isinstance(data.get("ok"), bool):
        return {"state": "error", "detail": "probe payload carries no boolean 'ok'"}
    return {"state": "ok", "ok": data["ok"], "detail": summarize_payload(data)}


def precheck_projection_identity(code_root: Path) -> tuple[bool, str | None, str]:
    """只读复检采集器的身份前置条件。

    不满足就**不执行**采集器: 它的 main() 第一步是 `git checkout -- .omo/`,
    在脏工作树上会把别人（或本工具调用者）的改动回退掉 —— 副作用不能先于
    前置条件发生。
    """
    if not (code_root / ".git").exists():
        return False, "projection_code_root_not_a_git_checkout", "code root 不是 git 检出"
    head = _git_text(code_root, "rev-parse", "HEAD")
    origin = _git_text(code_root, "rev-parse", "refs/remotes/origin/main")
    if not head or head != origin:
        return (
            False,
            "projection_code_root_not_current_main",
            f"HEAD={head or '(none)'} origin/main={origin or '(none)'}",
        )
    status = _git_text(
        code_root,
        "status",
        "--porcelain=v1",
        "--untracked-files=all",
        "--ignore-submodules=all",
    )
    if status:
        return False, "projection_code_root_dirty", "code root 工作树不干净"
    return True, None, ""


def probe_panorama(
    script: Path, root: Path, code_root: Path, timeout: int, allow_publish: bool
) -> dict:
    """跑采集器取 A8/A9 的物理读数。

    ⚠ 采集器的 `--gates` 路径会**发布一个 projection revision**（publish_projection_revision
    在打印门禁之前）。本工具的契约是只读, 所以默认不给发布许可 —— 没许可时
    这两个门禁归 `precondition_blocked`, 而不是「假装测过」。
    """
    if not script.is_file():
        return {"state": "missing", "detail": f"probe missing: {script}"}
    if not allow_publish:
        return {
            "state": "precondition",
            "blocker": "projection_publish_not_authorized",
            "detail": (
                "A8/A9 的唯一物理判据源是 panorama-collect.py, 其 --gates 路径会发布 "
                "一个 projection revision; 本工具默认只读, 需显式 --allow-projection-publish"
            ),
        }
    ok, blocker, why = precheck_projection_identity(code_root)
    if not ok:
        return {"state": "precondition", "blocker": blocker, "detail": why}
    env = dict(os.environ)
    env["PANORAMA_ROOT"] = str(root)
    env["PANORAMA_CODE_ROOT"] = str(code_root)
    code, out, err = _run(
        [sys.executable, str(script), "--gates", "--json"], root, timeout
    )
    if code is None:
        return {"state": "error", "detail": err or "probe did not complete"}
    for name in PRECONDITION_NAMES:
        if name in err:
            return {"state": "precondition", "blocker": name, "detail": err.strip()[:400]}
    if code != 0:
        return {
            "state": "error",
            "detail": f"collector exit={code}",
            "stderr": err.strip()[:400],
        }
    try:
        data = json.loads(out)
    except json.JSONDecodeError as exc:
        return {
            "state": "error",
            "detail": f"probe output unparsable: {exc}",
            "stderr": err.strip()[:400],
        }
    if not isinstance(data, list):
        return {"state": "error", "detail": "probe payload is not a gate array"}
    gates = {}
    for g in data:
        if isinstance(g, dict) and g.get("id"):
            gates[str(g["id"])] = {
                "verdict": str(g.get("verdict", "")),
                "detail": str(g.get("detail", "")),
            }
    if not gates:
        return {"state": "error", "detail": "probe payload carries no gates"}
    return {"state": "ok", "gates": gates}


def classify(measured_verdict: str, probe_state: str, blocker: str | None) -> str:
    """四类归因。**探针没跑成 ≠ 绿** —— UNMEASURED 永远不会落进 self_healed。"""
    if measured_verdict == VERDICT_PASS:
        return CLASS_SELF_HEALED
    if measured_verdict == VERDICT_FAIL:
        return CLASS_REAL_FAILING
    if probe_state == "precondition":
        return CLASS_PRECONDITION_BLOCKED
    return CLASS_PROBE_UNAVAILABLE


def measure_gate(gid: str, probe: dict) -> dict:
    """把一次探针读数归一成 (measured_verdict, class, blocker, detail, evidence)。

    分类一律走 classify() —— 「探针没跑成 ≠ 绿」这条守卫必须只有**一处**，
    散落在各分支的硬编码 return 里等于没有守卫（变异验证时改一处即可全绿）。
    """
    kind = JUDGE_SOURCES[gid]["kind"]
    state = probe.get("state")
    measured = VERDICT_UNMEASURED
    blocker: str | None = None
    detail = ""
    evidence: dict = {}

    if state == "missing":
        detail = probe.get("detail", "")
    elif state == "precondition":
        blocker = probe.get("blocker")
        detail = probe.get("detail", "")
    elif state != "ok":
        detail = probe.get("detail", "")
        evidence = {"stderr": probe.get("stderr", "")}
    elif kind == "gate-health-check":
        entry = probe.get("gates", {}).get(gid)
        if entry:
            measured = VERDICT_PASS if entry["ok"] else VERDICT_FAIL
            detail = entry.get("detail", "")
            evidence = {"gate_ok": entry["ok"]}
        else:
            detail = f"gate {gid} not present in gate-health-check payload"
    elif kind == "verifier-ok":
        measured = VERDICT_PASS if probe.get("ok") is True else VERDICT_FAIL
        detail = probe.get("detail", "")
        evidence = {"ok": probe.get("ok")}
    else:
        entry = probe.get("gates", {}).get(gid)
        if not entry:
            detail = f"gate {gid} not present in collector payload"
        else:
            upstream_verdict = entry.get("verdict", "")
            evidence = {"upstream_verdict": upstream_verdict}
            detail = entry.get("detail", "")
            if upstream_verdict == VERDICT_PASS:
                measured = VERDICT_PASS
            elif upstream_verdict in PANORAMA_VERDICT_FAILING:
                measured = VERDICT_FAIL
            elif upstream_verdict in PANORAMA_VERDICT_UNMEASURED:
                # UNAVAILABLE / DEFERRED: 证据没到手, 不是红也不是绿。
                detail = f"upstream verdict {upstream_verdict}: {entry.get('detail', '')}"
            else:
                detail = f"unknown upstream verdict {upstream_verdict!r}: {entry.get('detail', '')}"

    return {
        "measured_verdict": measured,
        "class": classify(measured, state, blocker),
        "blocker": blocker,
        "detail": detail,
        "evidence": evidence,
    }


def run_probes(gate_ids: list[str], root: Path, code_root: Path, allow_publish: bool) -> dict:
    """按判据源分组执行探针。同一来源只跑一次。"""
    results: dict[str, dict] = {}
    kinds = {JUDGE_SOURCES[gid]["kind"] for gid in gate_ids}

    if "gate-health-check" in kinds:
        probe = probe_gate_health(
            code_root / JUDGE_SOURCES["A1"]["script"],
            root,
            JUDGE_SOURCES["A1"]["timeout"],
        )
        for gid in gate_ids:
            if JUDGE_SOURCES[gid]["kind"] == "gate-health-check":
                results[gid] = probe

    for gid in gate_ids:
        src = JUDGE_SOURCES[gid]
        if src["kind"] != "verifier-ok":
            continue
        results[gid] = probe_verifier(
            code_root / src["script"], root, src["timeout"]
        )

    if "panorama-gates" in kinds:
        probe = probe_panorama(
            code_root / JUDGE_SOURCES["A8"]["script"],
            root,
            code_root,
            JUDGE_SOURCES["A8"]["timeout"],
            allow_publish,
        )
        for gid in gate_ids:
            if JUDGE_SOURCES[gid]["kind"] == "panorama-gates":
                results[gid] = probe

    return results


def build_plan(code_root: Path) -> dict:
    gates = []
    for gid in GATE_IDS:
        src = JUDGE_SOURCES[gid]
        script = code_root / src["script"]
        gates.append(
            {
                "id": gid,
                "kind": src["kind"],
                "script": src["script"],
                "exists": script.is_file(),
            }
        )
    return {
        "schema": SCHEMA,
        "mode": "plan",
        "code_root": str(code_root),
        "gates": gates,
    }


def build_payload(
    gate_ids: list[str],
    root: Path,
    code_root: Path,
    brief: dict,
    allow_publish: bool,
) -> dict:
    snapshot = load_snapshot(brief)
    failing = set(snapshot.get("failing_gates") or [])
    probes = run_probes(gate_ids, root, code_root, allow_publish)

    gates = []
    for gid in gate_ids:
        src = JUDGE_SOURCES[gid]
        measured = measure_gate(gid, probes.get(gid, {"state": "missing", "detail": "probe not run"}))
        gates.append(
            {
                "id": gid,
                "kind": src["kind"],
                "judge_script": src["script"],
                "in_snapshot_failing": gid in failing,
                "measured_verdict": measured["measured_verdict"],
                "class": measured["class"],
                "blocker": measured["blocker"],
                "detail": measured["detail"],
                "evidence": measured["evidence"],
            }
        )

    summary = {cls: 0 for cls in (
        CLASS_SELF_HEALED, CLASS_REAL_FAILING, CLASS_PROBE_UNAVAILABLE, CLASS_PRECONDITION_BLOCKED
    )}
    for g in gates:
        summary[g["class"]] += 1

    actionable = [
        g for g in gates
        if g["class"] == CLASS_REAL_FAILING
        or (g["in_snapshot_failing"] and g["class"] != CLASS_SELF_HEALED)
    ]
    return {
        "schema": SCHEMA,
        "mode": "triage",
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "code_root": str(code_root),
        "root": str(root),
        "snapshot": snapshot,
        "gates": gates,
        "summary": summary,
        "actionable": [g["id"] for g in actionable],
    }


def render_human(payload: dict) -> str:
    lines = ["门禁快照 vs 物理实测 —— 差异分诊", "=" * 52]
    snap = payload["snapshot"]
    if snap.get("available"):
        lines.append(
            f"快照: failing={','.join(snap['failing_gates']) or '(无)'} "
            f"@ {snap.get('snapshot_at') or '(无时间戳)'}"
        )
    else:
        lines.append(f"快照: 不可用 ({snap.get('error')}) —— 第二轨仍已跑完")
    writer = snap.get("source_has_scheduled_writer")
    writer_note = "有排班写方" if writer else ("无排班写方(会冻结)" if writer is False else "未知")
    lines.append(f"读面: {snap.get('source_kind')} @ {snap.get('source')} [{writer_note}]")
    if writer is False:
        lines.append("        ⚠ 该副本没有排班写方 —— 读数可能滞后于现场")
    if snap.get("newer_candidate_exists"):
        newer = [
            c for c in (snap.get("candidates") or [])
            if c.get("readable") and c.get("path") != snap.get("source")
        ]
        newer.sort(key=lambda c: c.get("reading_at") or "", reverse=True)
        if newer:
            lines.append(
                f"        ⚠ 另有更新读数: {newer[0]['kind']} @ {newer[0]['reading_at']}"
            )
    lines.append("-" * 52)
    for g in payload["gates"]:
        flag = "*" if g["in_snapshot_failing"] else " "
        lines.append(
            f"{flag} {g['id']:<6} {g['measured_verdict']:<10} {g['class']:<22} "
            f"{g['detail'][:80]}"
        )
        if g.get("blocker"):
            lines.append(f"        blocker: {g['blocker']}")
    lines.append("-" * 52)
    s = payload["summary"]
    lines.append(
        f"self_healed={s['self_healed']} real_failing={s['real_failing']} "
        f"probe_unavailable={s['probe_unavailable']} precondition_blocked={s['precondition_blocked']}"
    )
    if payload["actionable"]:
        lines.append(f"待办门禁: {', '.join(payload['actionable'])}")
    else:
        lines.append("待办门禁: 无")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--code-root", default=None, help="判据源所在根（默认本仓根）")
    parser.add_argument("--root", default=None, help="探针的工作根（默认同 --code-root）")
    parser.add_argument("--brief", default=None,
                        help="物化 agent-brief 路径（默认按读面候选链解析：env → 服务注册表声明 → 仓根，取第一个可读的）")
    parser.add_argument("--gate", action="append", default=None, help="只复检指定门禁（可重复）")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--plan", action="store_true", help="只打印判据源映射，不执行探针")
    parser.add_argument(
        "--allow-projection-publish",
        action="store_true",
        help="允许 A8/A9 的判据源发布 projection revision（默认不允许，只读契约）",
    )
    args = parser.parse_args(argv)

    code_root = Path(args.code_root).expanduser().resolve() if args.code_root else default_code_root()
    root = Path(args.root).expanduser().resolve() if args.root else code_root
    brief = resolve_brief(
        code_root, Path(args.brief).expanduser() if args.brief else None
    )

    mirror = check_mapping_mirror(code_root)
    if mirror.get("drift"):
        raise TriageError("判据源映射漂移: " + "; ".join(mirror["drift"]))

    if args.plan:
        payload = build_plan(code_root)
        payload["mapping_mirror"] = mirror
        print(json.dumps(payload, ensure_ascii=False, indent=1) if args.json else _render_plan(payload))
        return 0

    if args.gate:
        unknown = [g for g in args.gate if g not in JUDGE_SOURCES]
        if unknown:
            raise TriageError(f"未知门禁: {', '.join(unknown)}")
        gate_ids = list(dict.fromkeys(args.gate))
    else:
        gate_ids = list(GATE_IDS)

    payload = build_payload(gate_ids, root, code_root, brief, args.allow_projection_publish)
    payload["mapping_mirror"] = mirror

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print(render_human(payload))

    if not payload["snapshot"].get("available"):
        # 快照读不到是**显式失败**, 不是「无失败门禁」—— 静默返回绿是本仓反复踩的坑。
        print(
            f"[gate-disparity-triage] 快照不可用: {payload['snapshot'].get('error')}"
            f" (brief={payload['snapshot'].get('source')}, 候选="
            f"{len(payload['snapshot'].get('candidates') or [])}); 第二轨实测结论已在上方输出",
            file=sys.stderr,
        )
        return 2
    return 0


def _render_plan(payload: dict) -> str:
    lines = ["判据源映射（未执行探针）", "=" * 52]
    for g in payload["gates"]:
        mark = "ok " if g["exists"] else "缺失"
        lines.append(f"{g['id']:<6} {g['kind']:<20} {mark:<5} {g['script']}")
    return "\n".join(lines)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except TriageError as exc:
        print(f"[gate-disparity-triage] 工具不可用: {exc}", file=sys.stderr)
        raise SystemExit(3) from exc
