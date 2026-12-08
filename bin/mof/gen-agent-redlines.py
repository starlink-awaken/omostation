#!/usr/bin/env python3
"""生成 agent-redlines.md (宪法 Wave 1: severity 分层 digest).

从 governance-checks.yaml::gac.rules 推导 severity:
  red  (阻塞 merge): executor 含 hook_pre_edit (事前拦) / ci_gate (CI 拦)
  gray (warn/审计): 其他 (omo_audit/gac_local_gate/radar_cron 等)

用法: python3 gen-agent-redlines.py [output_path]
默认输出: docs/generated/agent-redlines.md
"""

import os
import sys
from datetime import UTC, datetime
from collections import defaultdict

import yaml

REGISTRY = ".omo/_truth/registry/governance-checks.yaml"
# gac_severity.py 在 bin/gac/, 本脚本在 bin/mof/, 需把 bin/gac 加进 path (DRY with bin/gac/gac-drift.py)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "gac"))
from gac_severity import derive_severity


def main():
    # 原实现把 sys.argv[1] 直接当输出路径 ⇒ `--help` 会在 cwd 打出一个叫 `--help`
    # 的文件（2026-12-08 实测踩到）。改为 argparse: --help 生效、未知参数报错,
    # 位置参数 output_path 保持原契约不变。
    import argparse

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "output_path",
        nargs="?",
        default="docs/generated/agent-redlines.md",
        help="输出路径 (默认 docs/generated/agent-redlines.md)",
    )
    args = parser.parse_args()

    docs = list(yaml.safe_load_all(open(REGISTRY)))
    body = docs[1] if len(docs) > 1 else docs[0]
    rules = body.get("gac", {}).get("rules", [])
    red, gray = [], []
    for r in rules:
        (red if derive_severity(r) == "red" else gray).append(r)

    # frontmatter 由本生成器自产 (2026-12-08): 此前那段头部是 #4328 手工批量补的,
    # 直接重生会把它静默删掉。last-reviewed 取当天, 避免每次重生都写死同一个日期。
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    L = [
        "---",
        "schema: md/v1",
        "status: active",
        "lifecycle: history",
        "owner: governance-team",
        f"last-reviewed: {today}",
        "type: derived",
        "source: bin/mof/gen-agent-redlines.py → .omo/_truth/registry/governance-checks.yaml::gac.rules",
        "---",
        "",
        "# Agent 红线/灰线清单 (宪法 Wave 1)",
        "",
        f"> 自动生成 from `governance-checks.yaml::gac.rules` ({len(rules)} rules). **不要手编辑**.",
        "> severity 推导: executor ∈ {hook_pre_edit, ci_gate} → 🔴 red (阻塞); 否则 → 🟡 gray (warn).",
        "> 重新生成: `python3 bin/mof/gen-agent-redlines.py`",
        "",
        f"## 🔴 红线 ({len(red)} 条 — 阻塞 merge, agent 必须遵守)",
        "",
    ]
    by = defaultdict(list)
    for r in red:
        by[r.get("dimension", "?")].append(r)
    for dim in sorted(by):
        L += [
            f"### {dim} ({len(by[dim])})",
            "",
            "| ID | Name | check_type | executor |",
            "|----|------|-----------|----------|",
        ]
        for r in by[dim]:
            L.append(
                f"| `{r.get('id', '?')}` | {r.get('name', '?')} | "
                f"{r.get('check_type', '?')} | {','.join(r.get('executor') or [])} |"
            )
        L.append("")

    L += [f"## 🟡 灰线 ({len(gray)} 条 — warn/审计, 不阻塞 merge)", ""]
    byg = defaultdict(list)
    for r in gray:
        byg[r.get("dimension", "?")].append(r)
    for dim in sorted(byg):
        L += [f"### {dim} ({len(byg[dim])})", ""]
        for r in byg[dim]:
            L.append(f"- `{r.get('id', '?')}`: {r.get('name', '?')} ({r.get('check_type', '?')})")
        L.append("")

    redlines_path = ".omo/_truth/registry/redlines.yaml"
    chain_rows = []
    if os.path.isfile(redlines_path):
        rl = yaml.safe_load(open(redlines_path)) or {}
        chain_rows = list(rl.get("enforced_red_lines") or [])
    L += [
        "## 📎 链红线 (`redlines.yaml::enforced_red_lines` — 非 GaC required 规则)",
        "",
        "> 与上表 GaC 规则同源 digest，避免 agent 只读本文件时看不见愿景→复盘硬门。",
        "",
    ]
    if chain_rows:
        L += [
            "| ID | severity | executor |",
            "|----|----------|----------|",
        ]
        for row in chain_rows:
            L.append(f"| `{row.get('id', '?')}` | {row.get('severity', '?')} | `{row.get('executor', '')}` |")
        L.append("")
    else:
        L += ["(no enforced_red_lines)", ""]

    os.makedirs(os.path.dirname(args.output_path) or ".", exist_ok=True)
    open(args.output_path, "w").write("\n".join(L))  # audit-exempt: non-atomic-write (generated docs)
    print(f"✅ {args.output_path}: {len(red)} red + {len(gray)} gray = {len(rules)} gac; {len(chain_rows)} redlines.yaml rows")


if __name__ == "__main__":
    main()
