#!/usr/bin/env python3
"""arch-health-meter.py — 架构健康度 6 维度量化采集 (BET-Y1Q4-T6-18).

维度:
  1. 场景 (Scene)   — scene_card 总数 + lifecycle 分布
  2. 架构 (Arch)    — SFOP 槽位一致性 + DFSQ 层级
  3. 进化 (Evol)    — 3Y bet done 比例
  4. 运维 (Ops)     — runtime 在线率 (粗略)
  5. 防腐 (AntiC)   — GaC drift + SSOT 漂移
  6. 感知 (Perc)    — skill/workflow 覆盖

Usage:
  python3 bin/arch-health-meter.py           # markdown 表格
  python3 bin/arch-health-meter.py --json    # JSON 输出
  python3 bin/arch-health-meter.py --week    # 周报模式 (含趋势占位)

Exit codes:
  0  success
  1  runtime error
  2  data integrity warning
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

WS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WS / "bin" / "lib"))
from repo_root import state_file_read  # noqa: E402


# ---------------------------------------------------------------------------
# 维度 1: 场景 (Scene)
# ---------------------------------------------------------------------------
def dim_scene() -> dict:
    """扫描 docs/scene-cards/*.yaml, 统计 lifecycle 分布。

    **用规范解析器 `lib/scene_card_document.load_scene_card_document`**, 不再手写
    frontmatter 正则: 场景卡是没有行首 `---` 的 YAML 文档（`---` 在**尾部**当文档
    分隔符）, 手写 `^---` 正则会一张都读不到 —— 实测规范解析器 70/70、手写正则 0/70,
    周报的「场景」维因此长期印 `0 cards`（与真读数同形的假零）。
    """
    scene_dir = WS / "docs" / "scene-cards"
    if not scene_dir.exists():
        return {"total": 0, "by_lifecycle": {}, "error": "docs/scene-cards/ missing"}
    if str(WS) not in sys.path:
        sys.path.insert(0, str(WS))
    try:
        from lib.scene_card_document import load_scene_card_document
    except Exception as exc:  # 缺 PyYAML / 解析器缺席 —— 报不可用, 不折叠成 0
        return {"total": 0, "by_lifecycle": {}, "error": f"scene-card 解析器不可用: {exc}"}
    distribution: Counter = Counter()
    total = 0
    for f in scene_dir.glob("*.yaml"):
        try:
            card = load_scene_card_document(f)
        except Exception as exc:
            return {"total": 0, "by_lifecycle": {}, "error": f"{f.name}: {exc}"}
        lifecycle = str(getattr(card, "lifecycle", None) or "?")
        distribution[lifecycle] += 1
        total += 1
    return {
        "total": total,
        "by_lifecycle": dict(distribution.most_common()),
    }


# ---------------------------------------------------------------------------
# 维度 2: 架构 (Architecture)
# ---------------------------------------------------------------------------
def dim_architecture() -> dict:
    """SFOP 槽位 + DFSQ 层级."""
    sfop_result = _run_check("bin/gac/check-sfop-slots.py --json", default={})
    chain_result = _run_check("bin/gac/check-execution-chain.py --json", default={})
    return {
        "sfop_ok": sfop_result.get("ok", False) if isinstance(sfop_result, dict) else False,
        "sfop_slots": sfop_result.get("slots", {}) if isinstance(sfop_result, dict) else {},
        "chain_ok": chain_result.get("ok", False) if isinstance(chain_result, dict) else False,
    }


# ---------------------------------------------------------------------------
# 维度 3: 进化 (Evolution)
# ---------------------------------------------------------------------------
def dim_evolution() -> dict:
    """3Y bet done 比例 + 30d 增量."""
    ledger = WS / "docs" / "plans" / "3y-bet-ledger.yaml"
    if not ledger.exists():
        return {"total": 0, "done": 0, "ratio": 0.0, "done_30d": 0, "error": "ledger missing"}
    try:
        import yaml  # type: ignore
    except ImportError:
        return {"error": "PyYAML not installed"}
    try:
        data = yaml.safe_load(ledger.read_text(encoding="utf-8"))
    except Exception as e:
        return {"error": f"parse failed: {e}"}
    bets = data.get("bets", [])

    # BET-Y2Q1-T10-03: 归档合并读 — 健康统计不缩水
    _arch = ledger.parent / "3y-bet-ledger-archive.yaml"
    if _arch.is_file():
        try:
            _adoc = yaml.safe_load(_arch.read_text(encoding="utf-8"))
            if isinstance(_adoc, dict) and isinstance(_adoc.get("bets"), list):
                _seen = {b.get("id") for b in bets}
                bets.extend(b for b in _adoc["bets"] if isinstance(b, dict) and b.get("id") not in _seen)
        except yaml.YAMLError:
            pass
    total = len(bets)
    done = sum(1 for b in bets if b.get("status") == "done")
    now = datetime.now(timezone.utc)
    done_30d = 0
    for b in bets:
        if b.get("status") != "done":
            continue
        done_at = b.get("done_at")
        if not done_at:
            continue
        try:
            # done_at 可能是 "2026-09-05 11:50:00+00:00" 格式
            ts = str(done_at).replace(" ", "T").replace("+00:00", "Z")
            dt = datetime.fromisoformat(ts.rstrip("Z"))
            if (now - dt).days <= 30:
                done_30d += 1
        except Exception:
            continue
    return {
        "total": total,
        "done": done,
        "ratio": round(done / total, 4) if total else 0.0,
        "done_30d": done_30d,
    }


# ---------------------------------------------------------------------------
# 维度 4: 运维 (Operations)
# ---------------------------------------------------------------------------
def dim_operations() -> dict:
    """runtime 在线率 (从 system.yaml 的 runtime 块)."""
    sys_yaml = state_file_read(".omo/state/system.yaml", root=WS)
    if not sys_yaml.exists():
        return {"online": 0, "total": 0, "ratio": 0.0, "error": "system.yaml missing"}
    try:
        import yaml  # type: ignore
    except ImportError:
        return {"error": "PyYAML not installed"}
    try:
        data = yaml.safe_load(sys_yaml.read_text(encoding="utf-8"))
    except Exception as e:
        return {"error": f"parse failed: {e}"}
    rt = data.get("runtime", {}) or {}
    # 期待格式: runtime.daemons = {"name": {"online": true, ...}}
    daemons = rt.get("daemons", {}) or {}
    total = len(daemons)
    online = sum(1 for v in daemons.values() if isinstance(v, dict) and v.get("online"))
    return {
        "online": online,
        "total": total,
        "ratio": round(online / total, 4) if total else 0.0,
    }


# ---------------------------------------------------------------------------
# 维度 5: 防腐 (Anti-Corrosion)
# ---------------------------------------------------------------------------
def dim_anticorrosion() -> dict:
    """GaC drift 项数 + 治理 SSOT 漂移告警."""
    # meta-doctor.py 没有 --json（只有 --workspace/--reference-root/--refs-only），
    # 多传一个会让它直接 argparse 报错、_run_check 折叠成 default —— 于是这一维
    # 恒报 drift=0。它的默认输出本身就是 JSON。
    meta = _run_check("bin/gac/meta-doctor.py --workspace .", default=None)
    guardian = _run_check("bin/ssot/ssot-guardian.py", default="")
    meta_available = isinstance(meta, dict) and bool(meta)
    meta_drift = None
    if meta_available:
        summary = meta.get("summary") if isinstance(meta.get("summary"), dict) else {}
        meta_drift = (
            meta.get("drift_count")
            or meta.get("drifts")
            or len(meta.get("findings") or [])
            or len(meta.get("drifts_list") or [])
            # meta-doctor 实际产出的字段（summary 里）
            or summary.get("stale_beats", 0)
            or summary.get("absent_beats", 0)
            or summary.get("dead_refs", 0)
            or 0
        )
    # ssot-guardian 返回 exit 0/1 + 文本; 用 stderr/stdout 简单判断
    guardian_clean = "PASS" in str(guardian) and "FAIL" not in str(guardian).split("\n")[0]
    return {
        "meta_doctor_drift_count": meta_drift,
        "meta_doctor_available": meta_available,
        "meta_doctor_error": None if meta_available else "meta-doctor 未产出 JSON（命令失败或超时）",
        "ssot_guardian_clean": guardian_clean,
    }


# ---------------------------------------------------------------------------
# 维度 6: 感知 (Perception)
# ---------------------------------------------------------------------------
def dim_perception() -> dict:
    """skill 数 + workflow 沉默数.

    skill 数取 `.agents/skills/**/SKILL.md` 的**文件计数** —— AGENTS.md 指定的实时
    计数。原实现解析 `INDEX.md` 的「共 N 个 skills」散文，而该文件由本仓之外的
    generator 产物，措辞一漂移正则就静默不匹配，读数退回 `0 skills`（与「一个
    skill 都没有」同形的假零）。
    """
    skills_dir = WS / ".agents" / "skills"
    wf_dir = WS / ".omo" / "_truth" / "registry" / "agent-workflows"
    if not skills_dir.is_dir():
        return {
            "skill_count": 0,
            "workflow_count": 0,
            "silent_workflows": _silent_workflow_count(),
            "error": ".agents/skills/ missing",
        }
    skill_count = sum(1 for f in skills_dir.rglob("SKILL.md"))
    wf_count = sum(1 for f in wf_dir.rglob("*.yaml")) if wf_dir.is_dir() else 0
    return {
        "skill_count": skill_count,
        "workflow_count": wf_count,
        "silent_workflows": _silent_workflow_count(),
    }


def _silent_workflow_count() -> int:
    """P74 沉默工作流数 —— 复用 `bin/gac/check-silent-workflows.py`（fail-soft）。

    原实现写死 0（TODO），于是这张表永远报 `silent=0`，与真检测同形的假读数。
    检测器缺席 / 非零退出 / 输出不可解析时退回 0，不拖累本维度。
    """
    checker = WS / "bin" / "gac" / "check-silent-workflows.py"
    if not checker.is_file():
        return 0
    try:
        proc = subprocess.run(
            [sys.executable, str(checker), "--json"],
            capture_output=True, text=True, timeout=60, cwd=str(WS),
        )
    except (OSError, subprocess.SubprocessError):
        return 0
    if proc.returncode != 0:
        return 0
    try:
        return int(json.loads(proc.stdout).get("warn_count", 0))
    except (json.JSONDecodeError, TypeError, ValueError):
        return 0


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------
def _run_check(cmd: str, default):
    """运行子命令, 解析 stdout 为 JSON. 失败时返回 default."""
    try:
        result = subprocess.run(
            cmd,
            cwd=WS,
            shell=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (subprocess.SubprocessError, OSError):
        return default
    if result.returncode != 0 and not result.stdout:
        return default
    try:
        return json.loads(result.stdout)
    except (json.JSONDecodeError, ValueError):
        return result.stdout  # 文本


def collect_all() -> dict:
    return {
        "scene": dim_scene(),
        "architecture": dim_architecture(),
        "evolution": dim_evolution(),
        "operations": dim_operations(),
        "anti_corrosion": dim_anticorrosion(),
        "perception": dim_perception(),
    }


def to_markdown(report: dict, week: bool = False) -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    out = [f"# 架构健康度 6 维度周报 · {now}\n"]
    out.append("SSOT: `.omo/standards/architecture-health-six-dim.md` (T6-18)\n")
    out.append("| 维度 | 当前 | 趋势 (上周) | 备注 |")
    out.append("|------|------|-------------|------|")

    s = report["scene"]
    if s.get("error"):
        # 缺席不是 0: docs/scene-cards/ 不存在时报「0 cards」会被读成「一张都没有」
        out.append(f"| 场景 | 不可用（{s['error']}） | — | — |")
    else:
        out.append(f"| 场景 | {s['total']} cards ({', '.join(f'{k}={v}' for k, v in s.get('by_lifecycle', {}).items())}) | — | — |")

    a = report["architecture"]
    sfop = "OK" if a["sfop_ok"] else "FAIL"
    chain = "OK" if a["chain_ok"] else "FAIL"
    out.append(f"| 架构 | SFOP {sfop} + DFSQ {chain} | — | — |")

    e = report["evolution"]
    if e.get("error"):
        # 台账缺席/解析失败不是 0/0: 那会被读成「一个 BET 都没有」
        out.append(f"| 进化 | 不可用（{e['error']}） | — | — |")
    else:
        out.append(f"| 进化 | {e['done']}/{e['total']} bet done ({e['ratio']*100:.1f}%, 30d +{e['done_30d']}) | — | — |")

    o = report["operations"]
    if o.get("error"):
        # 缺席不是 0%: system.yaml 没物化时报 0/0 在线会被读成「所有 daemon 都挂了」
        out.append(f"| 运维 | 不可用（{o['error']}） | — | — |")
    else:
        out.append(f"| 运维 | {o['online']}/{o['total']} 在线 ({o['ratio']*100:.0f}%) | — | — |")

    c = report["anti_corrosion"]
    if not c.get("meta_doctor_available", True):
        drft = f"不可用（{c.get('meta_doctor_error') or 'meta-doctor 无输出'}）"
    else:
        drft = c.get("meta_doctor_drift_count", "?")
    ssg = "clean" if c.get("ssot_guardian_clean") else "warnings"
    out.append(f"| 防腐 | drift={drft}, ssot-guardian={ssg} | — | — |")

    p = report["perception"]
    if p.get("error"):
        out.append(f"| 感知 | 不可用（{p['error']}） | — | — |")
    else:
        out.append(f"| 感知 | {p['skill_count']} skills + {p['workflow_count']} workflows (silent={p['silent_workflows']}) | — | — |")

    out.append("")
    if week:
        out.append("## 趋势 (本周 vs 上周)")
        # 这里原本写死三句断言（「多数维度持平, 自动化采集稳定」…），
        # 而工具从不采集上周快照 —— 等于凭空给周报编结论。改成明说没有数据,
        # 只保留「该看什么」的静态提示, 且标注它不是读数。
        out.append("- ⚠️ 无上周快照 ⇒ 给不出真实趋势；下面是固定提示, 不是读数。")
        out.append("- 该看: 防腐 drift 是否增长; 进化 done 速率 (与本 bet 落地同步)。")
    return "\n".join(out)


def main() -> int:
    global WS
    parser = argparse.ArgumentParser(prog="arch-health-meter", description="6-dim architecture health")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--week", action="store_true", help="weekly report mode")
    parser.add_argument("--workspace", default=str(WS), help="workspace root")
    args = parser.parse_args()

    WS = Path(args.workspace).resolve()
    report = collect_all()

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(to_markdown(report, week=args.week))
    return 0


if __name__ == "__main__":
    sys.exit(main())
