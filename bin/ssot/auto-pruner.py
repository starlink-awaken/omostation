#!/usr/bin/env python3
"""auto-pruner.py — 4 类 drift 自动修复 (BET-Y2Q4-SH-1).

按 spec docs/superpowers/specs/2026-09-25-self-healing-drifts-foundation.md:
  1. ephemeral → 移动 docs/reports/*.md 到 docs/reports/archive/
     (仅 type: ephemeral + status: completed/closed)
  2. runs → close stale active run (status: active → closed, 仅 lock 缺 + age > 48h)
  3. dashboard → 标记 stale (auto-pruner 不重生成, 只更新 generated_at 提示)
     重生成由 bin/ssot/debt-dashboard-regen.py (TODO) 单独跑
  4. ritual → 仅报告, 不自动修 (owner 决策)

circuit-breaker:
  - 默认 dry-run; --apply 才动文件
  - 仅动 git-tracked 文件 (ephemeral move 保持 git history)
  - 不重写 SSOT 文档; 不动 launchd plist; 不 gitlink bump

用法:
  uv run python bin/ssot/auto-pruner.py --dry-run --json    # default
  uv run python bin/ssot/auto-pruner.py --apply             # 实际修复
  uv run python bin/ssot/auto-pruner.py --class ephemeral   # 单类
"""

from __future__ import annotations

import argparse
import contextlib
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

WORKSPACE_ROOT = Path(__file__).resolve().parents[2]
_LIB_DIR = str(WORKSPACE_ROOT / "bin" / "lib")
if _LIB_DIR not in sys.path:
    sys.path.insert(0, _LIB_DIR)
from repo_root import state_file_read  # noqa: E402


def _archive_dir() -> Path:
    return WORKSPACE_ROOT / "docs/reports/archive"

PRUNABLE_CLASSES = ["ephemeral", "runs", "dashboard", "ritual", "brief"]

# run 状态是**顶层** YAML 键。run 文件里 `work_packet:` 等段落含同形的嵌套
# `status:` 字段, 用子串或 `^\s*status:` 判定会把已关闭 run 的嵌套字段当成 run
# 状态。2026-12-05 实测 `.omo/_delivery/agent-workflows/runs/`: 290 个文件含子串
# `status: active`, 其中 289 个顶层是 ok/blocked/failed —— 旧实现在 `--apply` 下
# 会去改那 289 个的嵌套字段 (count=1 取第一个匹配, 而第一个匹配是嵌套那行)。
_RUN_STATUS_RE = re.compile(r"^status:[ \t]*(\S+)", re.MULTILINE)


def _run_status(text: str) -> str | None:
    m = _RUN_STATUS_RE.search(text)
    return m.group(1) if m else None


def prune_ephemeral(dry_run: bool) -> list[dict]:
    """Move ephemeral + completed docs from docs/reports/ to docs/reports/archive/."""
    actions: list[dict] = []
    reports = WORKSPACE_ROOT / "docs/reports"
    if not reports.is_dir():
        return actions
    _archive_dir().mkdir(parents=True, exist_ok=True)
    for child in sorted(reports.iterdir()):
        if not child.is_file() or not child.name.endswith(".md"):
            continue
        if child.parent == _archive_dir():
            continue
        text = child.read_text(encoding="utf-8", errors="ignore")
        m = re.match(r"^---\s*\n(.*?)\n---", text, re.DOTALL)
        if not m:
            continue
        fm = m.group(1)
        type_match = re.search(r"type:\s*(\S+)", fm)
        status_match = re.search(r"status:\s*(\S+)", fm)
        if not (type_match and status_match):
            continue
        if type_match.group(1) != "ephemeral":
            continue
        if status_match.group(1) not in ("completed", "closed"):
            continue
        target = _archive_dir() / child.name
        try:
            dst = str(target.relative_to(WORKSPACE_ROOT))
        except ValueError:
            # target outside workspace (test fixture edge case); fall back to absolute
            dst = str(target)
        actions.append({
            "class": "ephemeral",
            "id": f"EPHEMERAL-ARCHIVE-{child.stem}",
            "src": str(child.relative_to(WORKSPACE_ROOT)) if str(child).startswith(str(WORKSPACE_ROOT)) else str(child),
            "dst": dst,
            "applied": False,
        })
        if not dry_run:
            shutil.move(str(child), str(target))
            actions[-1]["applied"] = True
    return actions


def _run_update_lock(run_id: str):
    """主仓 omo 的 ``run_update_lock`` —— 跨会话互斥 run 文件的读改写。

    本脚本每天定时跑（``.omo/cron/registry.yaml`` SH-1），对 run 文件做
    read-modify-write；而 ``.omo/_delivery/agent-workflows/`` 是**全机共享面**
    （已符号链接化），并发会话的 start/claim/close 都在写同一批文件。
    两边都裸写 ⇒ 后写的把先写的字段整份覆盖 —— BET-Y2Q4-T3-03 实证：run 的
    objective 被并发清理覆写，``bet_id`` 字段消失，``complete`` 报
    ``missing_bet_binding``（DEBT-20260927-RUN-REGISTRY-RACE）。

    拿不到 omo（不在 ``sys.path`` / 注册表缺失）时返回 ``None``，调用方退化为
    无锁 —— 保持改动前的行为，不让 pruner 因为缺 omo 而整条跑不动。
    """
    try:
        from omo.workflow.core import load_registry
        from omo.workflow.lifecycle_locks import run_update_lock

        registry = load_registry(
            WORKSPACE_ROOT / ".omo/_truth/registry/agent-workflows.yaml"
        )
        return run_update_lock(registry, run_id)
    except Exception:
        return None


def prune_runs(dry_run: bool) -> list[dict]:
    """Close stale active runs (status: active + lock missing + age > 48h)."""
    actions: list[dict] = []
    runs_dir = WORKSPACE_ROOT / ".omo/_delivery/agent-workflows/runs"
    if not runs_dir.is_dir():
        return actions
    lock_dir = WORKSPACE_ROOT / ".omo/_delivery/agent-workflows/locks"
    for run_file in sorted(runs_dir.glob("*.yaml")):
        # 廉价预检 (无锁): 绝大多数 run 不是 active, 不必为它们抢锁
        try:
            if _run_status(run_file.read_text(encoding="utf-8", errors="ignore")) != "active":
                continue
        except OSError:
            continue
        run_id = run_file.stem
        lock = _run_update_lock(run_id)
        with (lock if lock is not None else contextlib.nullcontext()):
            # 锁内重读 —— 预检到写入之间别的会话可能已经改过这个文件
            text = run_file.read_text(encoding="utf-8", errors="ignore")
            if _run_status(text) != "active":
                continue
            # check age —— 与写入侧同口径, 只读顶层键 (嵌套段可能有同形 updated_at)
            ts_match = re.search(r"^updated_at:[ \t]*['\"]?([^'\"\s]+)", text, re.MULTILINE)
            if not ts_match:
                ts_match = re.search(r"^created_at:[ \t]*['\"]?([^'\"\s]+)", text, re.MULTILINE)
            if not ts_match:
                continue
            try:
                ts = ts_match.group(1).replace("Z", "+00:00")
                dt = datetime.fromisoformat(ts)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                age_hours = (datetime.now(timezone.utc) - dt).total_seconds() / 3600.0
            except ValueError:
                continue
            if age_hours < 48:
                continue
            # check lock
            lock_present = False
            if lock_dir.is_dir():
                for lf in lock_dir.glob("*.lock.yaml"):
                    if run_id in lf.read_text(encoding="utf-8", errors="ignore"):
                        lock_present = True
                        break
            if lock_present:
                # lock 还在, 不强行关
                continue
            actions.append({
                "class": "runs",
                "id": f"RUN-CLOSE-{run_id}",
                "path": str(run_file.relative_to(WORKSPACE_ROOT)),
                "age_hours": round(age_hours, 1),
                "applied": False,
            })
            if not dry_run:
                new_text = re.sub(r"^status:[ \t]*active\b", "status: closed", text, count=1, flags=re.MULTILINE)
                new_text = re.sub(r"^updated_at:[ \t]*['\"]?[^'\"\s]+", lambda m: f"updated_at: '{datetime.now(timezone.utc).isoformat()}'", new_text, count=1, flags=re.MULTILINE)
                run_file.write_text(new_text, encoding="utf-8")
                actions[-1]["applied"] = True
    return actions


def prune_dashboard(dry_run: bool) -> list[dict]:
    """Dashboard stale → 仅报告. 重生成不在本 pruner 范围 (需 debt-dashboard-regen.py)."""
    actions: list[dict] = []
    p = WORKSPACE_ROOT / ".omo/_control/debt-dashboard/current.yaml"
    if not p.is_file():
        return actions
    actions.append({
        "class": "dashboard",
        "id": "DASHBOARD-STALE-REPORT",
        "path": str(p.relative_to(WORKSPACE_ROOT)),
        "note": "auto-pruner 不重生成 dashboard; 需运行 bin/ssot/debt-dashboard-regen.py (TODO)",
        "applied": False,
    })
    return actions


def prune_ritual(dry_run: bool) -> list[dict]:
    """Ritual lapsed → 仅报告. owner 决策."""
    actions: list[dict] = []
    p = WORKSPACE_ROOT / ".omo/state/heartbeats"
    if not p.is_dir():
        return actions
    for f in sorted(p.iterdir()):
        if not f.is_file() or "weekly" not in f.name or not f.name.endswith(".json"):
            continue
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        ts = data.get("generated_at")
        if not ts:
            continue
        try:
            ts_dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            if ts_dt.tzinfo is None:
                ts_dt = ts_dt.replace(tzinfo=timezone.utc)
            age_days = (datetime.now(timezone.utc) - ts_dt).total_seconds() / 86400.0
        except ValueError:
            continue
        if age_days > 14:
            actions.append({
                "class": "ritual",
                "id": f"RITUAL-LAPSED-REPORT-{f.stem}",
                "path": str(f.relative_to(WORKSPACE_ROOT)),
                "age_days": round(age_days, 1),
                "note": "auto-pruner 不修 ritual; owner 必须手动跑 weekly-review ritual",
                "applied": False,
            })
    return actions


def _age_hours(value: object) -> float | None:
    """ISO 时间戳 ⇒ 距今小时数。读不出来返回 None（不可判 ≠ 0 ≠ 缺失）。"""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - parsed).total_seconds() / 3600.0


def prune_brief(dry_run: bool) -> list[dict]:
    """Brief 内容年龄**如实报告** —— 不再 bump generated_at（TTL 退役）。

    历史 (BET-Y2Q4-SH-6)：本 handler 只会把 ``generated_at`` 改成 now，让
    drift-face-detector 停止报 BRIEF-STALE；但语义内容（objective coverage /
    alerts）**一个字都没刷新** ⇒ 那是「把旧快照说成今天」= 假绿。

    2026-10-26 退役（用户裁决 A）：入口层 brief 改由
    ``bin/panorama/materialize-agent-brief.py`` 从活的 projection revision
    **原样物化**（generated_at 逐字保留）。两个机制同时写同一文件会让
    ``generated_at`` 忽真忽假 ⇒ 本 handler 退化为**只读观察者**：报告内容真实年龄，
    绝不写文件。

    ``dry_run`` 保留是为了不改注册表调用形状；本 handler 已无写操作，两者行为相同。
    """
    actions: list[dict] = []
    p = state_file_read("runtime/dashboard/agent-brief.json", root=WORKSPACE_ROOT)
    path_str = str(p.relative_to(WORKSPACE_ROOT)) if p.is_relative_to(WORKSPACE_ROOT) else str(p)
    if not p.is_file():
        actions.append({
            "class": "brief",
            "id": "BRIEF-MISSING",
            "path": path_str,
            "note": "brief file not present; gitignored or not generated",
            "applied": False,
        })
        return actions
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        actions.append({
            "class": "brief",
            "id": "BRIEF-MALFORMED",
            "path": path_str,
            "note": f"json parse failed: {exc}",
            "applied": False,
        })
        return actions
    if not isinstance(data, dict):
        actions.append({
            "class": "brief",
            "id": "BRIEF-MALFORMED",
            "path": path_str,
            "note": "top-level is not an object",
            "applied": False,
        })
        return actions
    generated_at = data.get("generated_at")
    age_hours = _age_hours(generated_at)
    actions.append({
        "class": "brief",
        "id": "BRIEF-CONTENT-AGE",
        "path": path_str,
        "note": (
            f"内容真实年龄 {age_hours:.1f}h (generated_at={generated_at!r}) —— "
            "TTL 已退役, 本 handler 不改写时间戳; 停更由 drift-face-detector 的 "
            "BRIEF-STALE 如实报出"
        ) if age_hours is not None else (
            f"generated_at 不可解析 ({generated_at!r}) —— TTL 已退役, 本 handler 不改写时间戳"
        ),
        "applied": False,
    })
    return actions


PRUNERS = {
    "ephemeral": prune_ephemeral,
    "runs": prune_runs,
    "dashboard": prune_dashboard,
    "ritual": prune_ritual,
    "brief": prune_brief,
}


def prune_all(dry_run: bool, targets: list[str] | None = None) -> list[dict]:
    if targets is None:
        targets = PRUNABLE_CLASSES
    actions: list[dict] = []
    for cls in targets:
        fn = PRUNERS.get(cls)
        if fn:
            actions.extend(fn(dry_run))
    return actions


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--apply", action="store_true", help="apply fixes (default dry-run)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--class", dest="cls", choices=PRUNABLE_CLASSES, help="prune only this class")
    args = ap.parse_args()
    dry_run = not args.apply
    targets = [args.cls] if args.cls else None
    actions = prune_all(dry_run, targets)
    if args.json:
        payload = {
            "schema": "auto-pruner/v1",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "mode": "apply" if args.apply else "dry-run",
            "total_actions": len(actions),
            "applied": sum(1 for a in actions if a.get("applied")),
            "actions": actions,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        mode = "APPLY" if args.apply else "DRY-RUN"
        print(f"=== auto-pruner ({mode}) ===")
        print(f"Total actions: {len(actions)}")
        if args.apply:
            print(f"Applied: {sum(1 for a in actions if a.get('applied'))}")
        print()
        for a in actions:
            mark = "[x]" if a.get("applied") else "[ ]"
            print(f"  {mark} [{a['class']}] {a['id']}")
            for k in ("src", "dst", "path"):
                if k in a:
                    print(f"      {k}: {a[k]}")
            if "note" in a:
                print(f"      note: {a['note']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())