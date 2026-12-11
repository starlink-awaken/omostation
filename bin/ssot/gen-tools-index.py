#!/usr/bin/env python3
"""
Generate INDEX-TOOLS.md from bin/ scan.

Owner: governance-team
Trigger: 新增 bin/ 工具 / 新增脚本 / 新增 skill
"""

import datetime
import subprocess
from datetime import UTC
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent
WORKSPACE_ROOT = SCRIPT_DIR.parent.parent
INDEX_FILE = WORKSPACE_ROOT / "docs" / "INDEX-TOOLS.md"

TEMPLATE_HEADER = """---
status: active
lifecycle: generated
owner: governance-team
last-reviewed: {last_reviewed}
---

# INDEX-TOOLS.md — 治理工具统一目录

> **维护规则**
> - owner: governance-team
> - trigger: 新增 bin/ 工具 / 新增脚本 / 新增 skill
> - method: 脚本生成 (bin/ssot/gen-tools-index.py)
> - validation: 工具数与实际扫描结果一致
> - status: active
> - created_at: 2026-07-14
> - generated_at: {generated_at}

---

"""


def scan_bin_directory():
    bin_dir = WORKSPACE_ROOT / "bin"
    tools = {}

    # Scan gac/
    gac_dir = bin_dir / "gac"
    if gac_dir.exists():
        tools["gac"] = []
        for f in sorted(gac_dir.glob("*.py")):
            if f.is_file():
                tools["gac"].append(f.name)

    # Scan adr/
    adr_dir = bin_dir / "adr"
    if adr_dir.exists():
        tools["adr"] = []
        for f in sorted(adr_dir.glob("*.py")):
            if f.is_file():
                tools["adr"].append(f.name)

    # Scan ssot/
    ssot_dir = bin_dir / "ssot"
    if ssot_dir.exists():
        tools["ssot"] = []
        for f in sorted(ssot_dir.glob("*.py")):
            if f.is_file():
                tools["ssot"].append(f.name)

    # Scan mof/
    mof_dir = bin_dir / "mof"
    if mof_dir.exists():
        tools["mof"] = []
        for f in sorted(mof_dir.glob("*.py")):
            if f.is_file():
                tools["mof"].append(f.name)

    # Scan root bin/
    tools["root"] = []
    for f in sorted(bin_dir.glob("*.py")):
        if f.is_file():
            tools["root"].append(f.name)

    return tools


def scan_cockpit_commands():
    """Parse cockpit top-level command names from add_parser calls.

    T6-10 god-module split 后顶层注册位于 _subcommands.py (cli.py 只保留
    add_subparsers + register_subcommands 调用), 故优先扫描 _subcommands.py,
    cli.py 仅作回退. (?<!\\w) 排除 research create 类二级 r_sub 注册;
    支持单/双引号与多行写法 (r = sub.add_parser(\\n "research", ...).
    """
    candidates = [
        WORKSPACE_ROOT / "projects" / "cockpit" / "src" / "cockpit" / "_subcommands.py",
        WORKSPACE_ROOT / "projects" / "cockpit" / "src" / "cockpit" / "cli.py",
    ]
    import re

    pattern = re.compile(r"(?<!\w)sub\.add_parser\(\s*[\"']([a-z0-9\-]+)[\"']")
    for cli in candidates:
        if not cli.is_file():
            continue
        text = cli.read_text(encoding="utf-8", errors="ignore")
        names = pattern.findall(text)
        seen = set()
        out = []
        for n in names:
            if n not in seen:
                seen.add(n)
                out.append(n)
        if out:
            return out
    return []


def tracked_skill_names(root: Path) -> list[str] | None:
    """`root` 下**被跟踪**的 skill 名；git 不可读时返回 None。

    容器形态（`skills/<容器>/<name>/SKILL.md`）由 `path.split("/")[-2]` 一并覆盖。
    """
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--", ".agents/skills"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return sorted({p.split("/")[-2] for p in proc.stdout.split("\0") if p.endswith("/SKILL.md")})


def scan_skills():
    """skill 名 —— 取**跟踪集**, 不取工作树。

    `.agents/skills/` 是 gitignore 的本地同步面（`.agents/skills/.gitignore` 内容是
    `*`），各检出不同：canonical 有 58 个指向 magpie 库的符号链接目录，worktree 里
    0 个。生成物要入仓就必须按跟踪集取数 —— 否则同一份 INDEX-TOOLS.md 在不同机器上
    读数不同（113 vs 45），还会漏掉只以容器形态被跟踪的 `sema-terminology-replace`
    （债 GEN-TOOLS-INDEX-SKILL-SCAN-ONE-LEVEL-ONLY）。

    git 不可读时回退到工作树两层扫描，保持既有调用语义。
    """
    tracked = tracked_skill_names(WORKSPACE_ROOT)
    if tracked is not None:
        return tracked
    skills_dir = WORKSPACE_ROOT / ".agents" / "skills"
    skills: list[str] = []
    if not skills_dir.exists():
        return skills
    for d in sorted(skills_dir.iterdir()):
        if not d.is_dir():
            continue
        if (d / "SKILL.md").exists():
            skills.append(d.name)
            continue
        for sub in sorted(d.iterdir()):
            if sub.is_dir() and (sub / "SKILL.md").exists():
                skills.append(sub.name)
    return skills


def generate_gac_tools():
    return """## 工具分类目录

### 1. GaC 治理即代码 (bin/gac/)

| 工具 | 功能 | 调用方式 |
|:-----|:-----|:---------|
| gac-validate.py | 规则结构校验 | `python3 bin/gac/gac-validate.py --gate` |
| gac-drift.py | 声明 vs 实际 drift 检测 | `python3 bin/gac/gac-drift.py` |
| gac-local-gate.py | 本地 gate (CI 入口) | `make gac-local-gate` |
| gac-healthcheck.py | 体系健康 (元治理递归自检) | `python3 bin/gac/gac-healthcheck.py` |
| gac-hygiene-check.py | 工作区卫生 | `python3 bin/gac/gac-hygiene-check.py` |
| gac-executor.py | executor 注册 drift | `python3 bin/gac/gac-executor.py` |
| gac-bootstrap.py | GaC 自举 (4 层检测) | `python3 bin/gac/gac-bootstrap.py` |
| gac-export-agents.py | 生成 agent-gac-rules digest | `python3 bin/gac/gac-export-agents.py` |
| gac-m1-sync.py | GaC 规则 ↔ M1 实例同步 | `python3 bin/gac/gac-m1-sync.py` |
| gac-mof-validate.py | MOF 视角 GaC 校验 | `python3 bin/gac/gac-mof-validate.py` |
| gac-gc.py | 规则垃圾回收 | `python3 bin/gac/gac-gc.py` |
| gac-daemon.py | 后台 drift 监控 | `python3 bin/gac/gac-daemon.py` |
| governance-dashboard.py | GaC 仪表盘数据 | `python3 bin/gac/governance-dashboard.py` |
| gac-hook-pre-edit.py | 编辑前 hook | `python3 bin/gac/gac-hook-pre-edit.py` |
| gac-ingest-legacy.py | ~~legacy 规则摄入~~ 已归档 (`bin/_archive/migrations/`) | —（债 `GAC-INGEST-LEGACY-REFS-NOT-FOLLOWED`） |

"""


def generate_adr_tools():
    return """### 2. ADR 治理 (bin/adr/)

| 工具 | 功能 | 调用方式 |
|:-----|:-----|:---------|
| adr-coverage.py | ADR 编号连续性 + INDEX 一致 | `python3 bin/adr/adr-coverage.py` |
| adr-drift-check.py | P89 R2 drift 检测 (流水线第 1 步) | `python3 bin/adr/adr-drift-check.py` |
| adr-drift-apply.py | P94 R1 touch SUBDIR_MISSING (应用) | `python3 bin/adr/adr-drift-apply.py` |

"""


def generate_ssot_tools():
    return """### 3. SSOT 守护

| 工具 | 功能 | 调用方式 |
|:-----|:-----|:---------|
| doc-link-check.py | 文档链接有效性 | `python3 bin/ssot/doc-link-check.py` |
| ssot-guardian.py | task_count + workspace_hygiene 守护 | `python3 bin/ssot/ssot-guardian.py` |
| ssot-writeback.py | SSOT 回写 | `python3 bin/ssot/ssot-writeback.py` |
| check-boundary.py | 项目边界校验 | `python3 bin/ssot/check-boundary.py` |
| check-cross-refs.py | 交叉引用一致性 | `python3 bin/ssot/check-cross-refs.py` (tracked; `--scope workspace` 做全量审计) |
| doc-governance-check.py | 文档治理检查（ownership/lifecycle/freshness/discoverability；支持 warning signature baseline） | `python3 bin/ssot/doc-governance-check.py --no-new-warnings` |
| ~~doc-governance-migrate.py~~ | 文档元数据迁移（已归档 `bin/_archive/migrations/`） | — |
| check_health_ssot.py | health SSOT 一致 | `python3 bin/check_health_ssot.py` |
| doc-ssot-lint.py | 文档 SSOT 门禁 (CI) | `python3 bin/ssot/doc-ssot-lint.py` |
| gen-project-registry.py | registry 派生 | `python3 bin/mof/gen-project-registry.py` |
| project-layer-index.py | layer digest | `python3 bin/mof/project-layer-index.py` |
| gen-projects-index.py | 项目索引生成 | `python3 bin/ssot/gen-projects-index.py` |
| gen-tools-index.py | 工具索引生成 | `python3 bin/ssot/gen-tools-index.py` |
| gen-knowledge-index.py | 知识索引生成 | `python3 bin/ssot/gen-knowledge-index.py` |
| gen-agents-index.py | Agent索引生成 | `python3 bin/ssot/gen-agents-index.py` |
| gen-capability-registry.py | 三通道能力注册表 | `python3 bin/ssot/gen-capability-registry.py` |
| mcp-attach-smoke.py | 外部 agent 接入烟测 | `python3 bin/ssot/mcp-attach-smoke.py` |
| gen-external-channels-inventory.py | ECCP 外通道 inventory | `python3 bin/ssot/gen-external-channels-inventory.py` |
| check-index-drift.py | 索引漂移检测 | `python3 bin/ssot/check-index-drift.py` |

### 3.1 场景卡工具族 (bin/ssot/scene-*)

> 场景卡 (Scene Card) 全生命周期工具。卡片定义 SSOT: `docs/scene-cards/*.yaml`。
> 分工: 家族 A (卡片定义/候选/生命周期) 只读无副作用; 家族 B (决策收件箱/审批/连接/复盘) 写 `.omo`。

| 工具 | 功能 | 调用方式 |
|:-----|:-----|:---------|
| scene-card-candidates.py | 场景卡候选生成 (proposal_only) | `python3 bin/ssot/scene-card-candidates.py` |
| scene-card-intake.py | 场景卡摄入 (proposal_only) | `python3 bin/ssot/scene-card-intake.py` |
| scene-card-lifecycle.py | 场景卡生命周期管理 (激活/就绪检查) | `python3 bin/ssot/scene-card-lifecycle.py` |
| scene-chain-validator.py | 场景链校验 (journey chain 闭环) | `python3 bin/ssot/scene-chain-validator.py` |
| scene-feedback-collector.py | 场景反馈收集 (feedback loop) | `python3 bin/ssot/scene-feedback-collector.py` |
| scene-card-decision-inbox.py | 决策收件箱核心引擎 (写 .omo/_inbox) | `python3 bin/ssot/scene-card-decision-inbox.py` |
| scene-card-intake-pipeline.py | 摄入流水线 (写 .omo/_inbox) | `python3 bin/ssot/scene-card-intake-pipeline.py` |
| scene-card-approval-flow.py | 审批流 (pending→approved/rejected) | `python3 bin/ssot/scene-card-approval-flow.py` |
| scene-card-connector.py | 场景卡连接器 (能力接线) | `python3 bin/ssot/scene-card-connector.py` |
| scene-card-task-bridge.py | 任务桥接 (写 .omo/_bindings) | `python3 bin/ssot/scene-card-task-bridge.py` |
| scene-card-review.py | 每周复盘统计引擎 | `python3 bin/ssot/scene-card-review.py` |
| gen-scene-card-lineage.py | 场景卡谱系生成 (N8) | `python3 bin/ssot/gen-scene-card-lineage.py` |
| external-scene-trial.py | 外部场景试运行 | `python3 bin/ssot/external-scene-trial.py` |
| internal-scene-preflight.py | 内部场景前置检查 | `python3 bin/ssot/internal-scene-preflight.py` |
| internal-scene-trial.py | 内部场景试运行 | `python3 bin/ssot/internal-scene-trial.py` |

"""


def generate_mof_tools():
    return """### 4. MOF 工具 (bin/mof/)

| 工具 | 功能 | 调用方式 |
|:-----|:-----|:---------|
| mof-m2-coverage.py | M2 覆盖率 | `python3 bin/mof/mof-m2-coverage.py` |

"""


def generate_root_tools():
    return """### 5. 根目录高频工具

| 工具 | 功能 | 调用方 |
|:-----|:-----|:-------|
| agent-workflow.py | Agent Workflow Runner (framework 级) | CLAUDE/AGENTS §0 |
| compass_radar.py | health radar 计算/兼容刷新 | `omo state sync` broker |
| state-stale-emit.py | 发送 state_stale 事件 | post-commit / launchd WatchPaths |
| change-lane-check.py | commit lane 校验 (pre-commit/gac-local-gate) | GaC gate |
| commit-assist.py | 提交辅助脚本 | `python3 bin/commit-assist.py` |
| cockpit-readiness.py | Cockpit 就绪度检查 | `python3 bin/cockpit-readiness.py` |

"""


def generate_p74_section():
    return """### 6. P74 Solidification (工作流沉默治理)

| 工具 | 功能 | 对应 GaC 规则 |
|:-----|:-----|:--------------|
| omo lint projection-guard | runtime projection 路径一致性 | CR-P74-STATE-PROJECTION-GUARD |
| omo lint stamp-policy | runtime 孤儿文件治理 | CR-P74-RUNTIME-STAMP-POLICY |
| agent-workflow.py suggest | advisory 路由建议 | CR-P74-WORKFLOW-SUGGEST |
| agent-workflow.py compliance | workflow 沉默检测 | CR-P74-WORKFLOW-SILENCE |

"""


def generate_cockpit_section(commands: list) -> str:
    section = """
---

## 0. Cockpit CLI 顶层命令 (L3 入口)

> 从 `projects/cockpit/src/cockpit/_subcommands.py` 解析 (T6-10 起注册由 cli.py 拆出; cli.py 仅回退)。人类/Agent 统一入口。
> 接入说明：`.omo/_archive/operations-2026H1/external-agent-attach-card.md`（已归档）

| 命令 | 调用 |
|------|------|
"""
    for c in commands:
        section += f"| `{c}` | `uv run --project projects/cockpit --frozen cockpit {c} --help` |\n"
    section += f"\n**合计**: {len(commands)} 个顶层命令\n"
    section += (
        "\n关键通道：`bos` · `bos list --all` · `channels` · `kems` · `agent-onboard` · `mcp` · `agent-workflow`\n"
    )
    return section


def generate_skills_section(skills):
    section = """
---

## 项目级 Skills (.agents/skills/)

| Skill | 用途 |
|-------|------|
"""
    for skill in skills:
        section += f"| {skill} | {skill.replace('-', ' ')} |\n"
    return section


def generate_footer():
    return """
---

## 说明

> 工具清单由脚本自动生成，完整目录请见 `bin/README.md`
> 
> 工具使用示例请见各项目 `AGENTS.md`
> 
> 通用开发命令请见根 `AGENTS.md` §5
"""


def main():
    import argparse

    parser = argparse.ArgumentParser(description="")
    parser.parse_args()  # --help 生效; 未知参数报错 (原实现忽略 --help 照常执行)

    generated_at = datetime.datetime.now(UTC).isoformat()

    skills = scan_skills()
    cockpit_cmds = scan_cockpit_commands()

    content = TEMPLATE_HEADER.format(
        generated_at=generated_at,
        last_reviewed=generated_at[:10],
    )
    content += generate_cockpit_section(cockpit_cmds)
    content += generate_gac_tools()
    content += generate_adr_tools()
    content += generate_ssot_tools()
    content += generate_mof_tools()
    content += generate_root_tools()
    content += generate_p74_section()
    content += generate_skills_section(skills)
    content += generate_footer()

    with open(INDEX_FILE, "w") as f:
        f.write(content)

    print(f"Generated: {INDEX_FILE} (cockpit_cmds={len(cockpit_cmds)} skills={len(skills)})")


if __name__ == "__main__":
    main()
