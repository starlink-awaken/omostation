#!/usr/bin/env python3
"""Run the local Governance-as-Code gate used by hooks and CI, driven by SGF-v1 metadata policy."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

WORKSPACE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(WORKSPACE / "bin" / "lib"))
from repo_root import projection_read, projection_write_path  # noqa: E402
from repo_root import state_root as runtime_state_root  # noqa: E402

SGF_POLICY_YAML = (
    WORKSPACE / "projects" / "ecos" / "src" / "ecos" / "ssot" / "mof" / "m1" / "governance" / "sgf-policy.yaml"
)


def load_sgf_policy() -> dict:
    """Load SGF-v1 dynamic configuration. Fallback to hardcoded default values if missing.

    2026-11-13: 文件缺失时**一声不响**地退回硬编码 `DEFAULT_POLICY`，而两者不是同一套
    门禁 —— 实测 policy 77 条 gate / default 72 条，strict 全量 87 vs 84，差集 19 条
    （CI 独有 `ci-surfaces-check` / `sfop-slots` / `execution-chain` /
    `resident-*-check` / `bet-retro-due-check` 等 12 条；default 独有
    `doc-governance` / `debt-integrity-check` / `test-coverage-check` 等 7 条）。
    子模块没初始化的检出（worktree / 新克隆）会静默跑另一套门禁，且 stderr 零字节。
    改为显式告警：门禁面可以降级，不能无声降级。
    """
    if SGF_POLICY_YAML.is_file():
        try:
            import yaml

            return yaml.safe_load(SGF_POLICY_YAML.read_text(encoding="utf-8")) or {}
        except Exception as e:
            print(
                f"[WARN] Failed to load sgf-policy.yaml: {e}. Falling back to default policy.",
                file=sys.stderr,
            )
    print(
        f"[WARN] SGF policy not found at {SGF_POLICY_YAML} — falling back to the hardcoded "
        "DEFAULT_POLICY. The active gate set is NOT the CI gate surface (projects/ecos "
        "submodule uninitialized?); do not read this run as full gate coverage.",
        file=sys.stderr,
    )
    return {}


# 默认降级策略 (防止 yaml 丢失崩溃)
DEFAULT_POLICY = {
    "settings": {"output": {"terminal_mode": "slim"}},
    "gates": [
        {"id": "gac-validate", "command": ["bin/gac/gac-validate.py", "--gate"]},
        {"id": "gac-drift", "command": ["bin/gac/gac-drift.py"]},
        {
            "id": "write-owner-audit",
            "command": [
                "bin/ssot/write-owner-audit.py",
                "--range",
                "auto",
                "--advisory",
            ],
        },
        {
            "id": "install-watch-agent",
            "command": ["bin/gac/install-watch-agent.py"],
            "ci_skip": True,
            "ops_only": True,
        },
        {"id": "test-mcp-kos", "command": ["bin/ssot/test-mcp-kos.py"]},
        {
            "id": "check-cockpit-ui-dist",
            "command": ["bin/ssot/check-cockpit-ui-dist.py", "--json"],
        },
        {"id": "agent-workflow-lint", "command": ["bin/agent-workflow.py", "lint"]},
        {
            "id": "capability-ownership",
            # --json: 注册能力实现全在未检出子模块时自报 measured:false,
            # 而不是把「输入没备齐」计成删除防腐 FAIL。
            "command": ["bin/gac/check-capability-ownership.py", "--json"],
            "note": "CAP-OWN: 能力所有权 + 删除防腐 (差距治理 S1). 注册能力实现缺失(IMPL-EXISTS) → 阻断; owner 缺失/孤儿能力 → info",
        },
        {
            "id": "derived-only-fast-track",
            "command": ["bin/gac/check-derived-only-fast-track.py"],
            "note": "GOV-REBAL: 派生文档-only fast-track 判定 (差距治理 S5). 纯派生文档变更 → 建议轻量 workflow; 混入源码 → 常规 gate. 软信号, 不阻断",
        },
        {
            "id": "auto-fix-loop",
            # --json: PATH-DRIFT 目标全在未检出子模块时自报 measured:false。
            "command": ["bin/gac/auto-fix-loop.py", "--json"],
            "timeout": 150,
            "note": "AUTO-FIX: 漂移检测→分类→修复闭环 (差距治理 S5). PATH-DRIFT error 级阻断; DERIVED-STALE/ORPHAN-SCRIPT 报告 + --apply 自动修复",
        },
        {
            "id": "command-discovery",
            "command": ["bin/gac/command-discovery.py"],
            "note": "UX-NOISE: 命令发现层 (差距治理 S5). 密度/重复/易混淆定位, 软信号不阻断",
        },
        {
            "id": "agent-workflow-integrations",
            "command": ["bin/agent-workflow.py", "integrations"],
        },
        {
            "id": "agent-workflow-adapters",
            "command": ["bin/agent-workflow.py", "adapters"],
        },
        {
            "id": "agent-workflow-bootstrap",
            "command": ["bin/agent-workflow.py", "bootstrap", "--skip-health"],
        },
        {
            "id": "agent-workflow-verify-plan",
            "command": [
                "bin/agent-workflow.py",
                "verify",
                "--file",
                "bin/agent-workflow.py",
            ],
            "agent_workflow_only": True,
        },
        {
            "id": "agent-workflow-compliance",
            "command": ["bin/agent-workflow.py", "compliance"],
            "agent_workflow_only": True,
        },
        {
            "id": "agent-workflow-doctor",
            "command": ["bin/agent-workflow.py", "doctor"],
            "ci_skip": True,
            "agent_workflow_only": True,
        },
        {
            "id": "agent-workflow-observe",
            "command": ["bin/agent-workflow.py", "observe"],
        },
        {
            "id": "governance-evolution",
            "command": ["bin/gac/governance-evolution.py", "validate", "--json"],
        },
        {
            "id": "mof-schema-validate",
            "command": [
                "projects/ecos/src/ecos/ssot/tools/mof-schema-validate.py",
                "--json",
            ],
            "ci_skip": True,
            "agent_workflow_only": True,
        },
        {
            "id": "mof-state-bridge",
            "command": [
                "projects/ecos/src/ecos/ssot/tools/mof-state-bridge.py",
                "--json",
            ],
        },
        {"id": "mof-drift", "command": ["bin/mof/mof-drift"]},
        {"id": "m4-bootstrap-reflex", "command": ["bin/mof/mof-bootstrap.py", "all"]},
        {"id": "doc-ssot-lint", "command": ["bin/ssot/doc-ssot-lint.py"]},
        {
            "id": "doc-governance",
            "command": ["bin/ssot/doc-governance-check.py", "--no-new-warnings"],
        },
        {
            "id": "project-layer-index",
            "command": ["bin/mof/project-layer-index.py", "--check"],
            "ci_only": True,
        },
        {"id": "doc-ssot-snapshots", "command": ["bin/ssot/doc-governance-check.py"]},
        {
            # --json: 断链目标全在未检出子模块 / gitignore 生成态时自报 measured:false,
            # 而不是把「输入没备齐」计成文档有错。
            "id": "doc-link-check",
            "command": ["bin/ssot/doc-link-check.py", "--json"],
        },
        {
            "id": "change-lane-check",
            "command": ["bin/change-lane-check.py", "--staged"],
        },
        {
            "id": "dependency-baseline-drift",
            # `--json` 由 REQUIRED_COMMAND_FLAGS 统一补齐（见 REQUIRED_COMMAND_FLAGS 归一化块）。
            "command": ["bin/mof/gen-dependency-baseline.py", "--check"],
            "ci_only": True,
        },
        {
            "id": "matrix-consistency",
            "command": ["bin/ssot/matrix-consistency-lint.py", "--skip-launchd"],
            "ci_skip": True,
        },
        {
            "id": "governance-semantic-gate",
            "command": ["bin/gac/governance-semantic-gate.py", "--json"],
            # 2026-09-30: 60 -> 180, 与被它覆盖的默认值同步。实测该检查 30-56s,
            # 60s 上限周期性 TIMEOUT 并翻转 gate。详见 _DEFAULT_CHECK_TIMEOUTS 同名条目。
            "timeout": 180,
        },
        {"id": "adr-coverage", "command": ["bin/adr/adr-coverage.py", "--json"]},
        # ADR-0373 (C5): sweep history drift gate (CR-SWEEP-INDEX-AUTO)
        {"id": "sweep-index-check", "command": ["bin/sweep/sweep_index.py", "--check"]},
        {
            # 合并了原先重复声明的两条（一条无 --json 一条有）——见债条目
            # GATE-DEFAULT-DUPLICATE-STATE-FRESHNESS：保留机器可读形式，同时
            # 继承 ci_only，使执行面与合并前一致。
            "id": "state-freshness-check",
            "command": ["bin/gac/state-freshness-check.py", "--json"],
            "ci_only": True,
        },
        {
            "id": "current-state-coherence",
            "command": ["bin/ssot/current-state-coherence.py", "--json"],
        },
        {
            "id": "check-dashboard-registry-consistency",
            "command": ["bin/ssot/check-dashboard-registry-consistency.py"],
        },
        {"id": "check-toolbox-ssot", "command": ["bin/ssot/check-toolbox-ssot.py"]},
        {
            "id": "check-domain-m1-alignment",
            "command": ["bin/ssot/check-domain-m1-alignment.py"],
        },
        {"id": "test-gac-engine", "command": ["bin/ssot/test-gac-engine.py"]},
        {
            "id": "service-config-validate",
            "command": ["bin/mof/gen-service-configs.py", "--validate"],
        },
        {
            "id": "service-config-drift",
            # --json: 两种「没测成」都要机器可读 —— 本机 plist 目录缺席
            # (launchd_observer_unavailable)、或注册表层没有生成器自有 launchd
            # 服务 (no_generator_owned_launchd_services)。否则只能读人类文本。
            "command": ["bin/mof/gen-service-configs.py", "--check", "--json"],
            "ci_skip": True,
        },
        {"id": "bdsk-shadow-sandbox", "command": ["bin/gac/bdsk-shadow-sandbox.py"]},
        {
            "id": "gac-consensus-inject-check",
            "command": ["bin/gac/gac-consensus-inject.py", "--check"],
            # 与子仓 sgf-policy.yaml（权威源）对齐: 只在 strict/CI 跑。
            # 2026-12-08 前兜底与权威源在此 flag 上分叉, 而兜底只在子模块缺席时生效
            # ⇒ 两份声明各自演化 (债 GATE-CI-ONLY-PLUS-CI-SKIP-NEVER-RUNS)。
            "ci_only": True,
        },
        {
            "id": "gac-compute-onboard-check",
            "command": ["bin/gac/gac-compute-onboard.py", "--check"],
        },
        # P44 测试覆盖门禁: 每个 Python 项目必须有 tests/
        {"id": "test-coverage-check", "command": ["bin/gac/test-coverage-check.py"]},
        # P45 债务完整性门禁: seed_items 全部存在且非空
        {"id": "debt-integrity-check", "command": ["bin/gac/debt-integrity-check.py"]},
        # P45 W1 OMO state write guard: 检测 system.yaml 多写冲突 + 写权限违规
        {
            "id": "omo-state-write-guard",
            "command": ["bin/gac/omo-state-write-guard.py"],
        },
        # P45 W1 BRIEF.md protect: 检测 BRIEF.md 是否被外部覆盖
        {"id": "brief-protect", "command": ["bin/mof/generate-brief.py", "--protect"]},
        # P85 G1+G2: redline executability wiring. The redline registry
        # at .omo/_truth/registry/redlines.yaml points to these gates;
        # adding/removing rows there is the safe edit surface.
        {
            "id": "check-severity-registry",
            # `--json` 由 REQUIRED_COMMAND_FLAGS 统一补齐（见 REQUIRED_COMMAND_FLAGS 归一化块）。
            "command": ["bin/gac/check-severity-registry.py"],
        },
        # CRON-BARE-PYTHON3-PY39-IMPORT-DEATH 决策(3): cron 解释器可执行性。
        # 不进 SOFT_CHECKS —— 阻断与否由脚本自己的限期 (ENFORCE_AFTER) 决定,
        # warn 期恒 exit 0, 过期未收敛自动转红; 放进 SOFT_CHECKS 就把限期取消了。
        {
            "id": "cron-interpreter-executability",
            "command": ["bin/gac/check-cron-interpreter-executability.py", "--json"],
            "timeout": 60,
        },
        # PANORAMA-GATE-DETAIL-UNRELIABLE ③: A 系门禁 detail 一致性。
        # 不进 SOFT_CHECKS —— 阻断与否由脚本自己的限期 (ENFORCE_AFTER) 决定,
        # warn 期恒 exit 0; 跨平面偏斜与仪器自证失败只 advisory。
        {
            "id": "gate-detail-contract",
            "command": ["bin/gac/check-gate-detail-contract.py", "--json"],
            "timeout": 60,
        },
        {
            "id": "check-submodule-rewind",
            "command": ["bin/gac/check-submodule-rewind.py"],
        },
        {
            "id": "submodule-ancestry-gate",
            "command": [
                "bin/gac/check-submodule-rewind.py",
                "--range",
                "origin/main",
                "HEAD",
                "--no-write-debt",
            ],
            "timeout": 60,
        },
        {
            "id": "check-work-landed",
            # `--json` 由 REQUIRED_COMMAND_FLAGS 统一补齐（见 REQUIRED_COMMAND_FLAGS 归一化块）。
            "command": ["bin/gac/check-work-landed.py"],
            # 全量 run 扫描 (closed 170+, 每 ref 一次 git 查询) 实测 ~100s;
            # 45s 会超时被杀误报 FAIL (2026-10-14 实证: 直接跑 PASS 97s, gate 内 FAIL)
            "timeout": 240,
        },
        # ADR-0424 配套: 校验错误知识库 (pitfalls yaml) 一致性 — 解析/必填字段/id 唯一
        {
            "id": "error-knowledge-check",
            "command": ["bin/gac/error-knowledge.py", "check"],
        },
        {
            "id": "check-governance-ratio",
            # `--json` 由 REQUIRED_COMMAND_FLAGS 统一补齐（见 REQUIRED_COMMAND_FLAGS 归一化块）。
            "command": ["bin/gac/check-governance-ratio.py"],
        },
        {
            "id": "check-redline-coverage",
            "command": ["bin/gac/check-redline-coverage.py"],
        },
        # P85 G2.2: workorder schema is warn-only by default; promote
        # to --strict in CI after the grace period (G2 follow-up).
        {
            "id": "check-workorder-schema",
            "command": ["bin/gac/check-workorder-schema.py"],
        },
        # P85 G3: P84 dual-track守护. Three checks enforcing the
        # dual-track isolation contract (P84 §0).
        {
            "id": "check-dual-track-purity",
            "command": ["bin/gac/check-dual-track-purity.py"],
        },
        {"id": "check-silent-loss", "command": ["bin/gac/check-silent-loss.py"]},
        {
            "id": "check-adversarial-effectiveness",
            "command": ["bin/gac/check-adversarial-effectiveness.py"],
        },
        {
            "id": "check-evidence-honest-closure",
            # --json: runs 目录在 `.omo/_delivery/**`（gitignore 面），CI 干净检出里
            # 不存在；带 flag 才能让本 check 自报 `measured: false` 而不是空绿。
            "command": ["bin/gac/check-evidence-honest-closure.py", "--json"],
        },
        {
            "id": "check-gateway-status-doc",
            "command": ["bin/gac/check-gateway-status-doc.py"],
        },
        {
            "id": "check-foundry-deck-coverage",
            "command": ["bin/gac/check-foundry-deck-coverage.py"],
        },
        {
            "id": "check-evidence-freshness",
            # `--json` 由 REQUIRED_COMMAND_FLAGS 统一补齐（见 REQUIRED_COMMAND_FLAGS 归一化块）——
            # 在这里加会被 submodule 策略绕过。
            "command": ["bin/gac/check-evidence-freshness.py"],
        },
        {
            "id": "check-governance-trend",
            "command": ["bin/gac/check-governance-trend.py"],
        },
        # P7x-bus-foundation-rollout (ADR-0180): dormant-adapter detector.
        # Catches the P71 class-A "declaration without execution" trap.
        {"id": "bus-usage-report", "command": ["bin/ssot/bus-usage-report.py"]},
        # P43 BOS 追踪门禁: bos-unimplemented.yaml 不准包含已实现服务
        {"id": "bos-tracking-gate", "command": ["bin/ssot/bos-tracking-gate.py"]},
        # P7x-bus-foundation-rollout follow-up: real cross-process ZMQ e2e.
        # Spawns 2 subprocesses + uses TCP sockets (~2-5s). ci_only=True so
        # pre-commit skips the cost; CI strict runs it.
        {
            "id": "bus-e2e-harness",
            "command": ["bin/ssot/bus-e2e-harness.py", "--count", "30", "--json"],
            "ci_only": True,
        },
        # Short-term improvement: INDEX 自动更新检查 (CI strict 跑, pre-commit 跳过)
        # 检测 docs/INDEX-*.md 是否与真实内容漂移
        {
            "id": "check-index-drift",
            "command": ["bin/ssot/check-index-drift.py"],
            "ci_only": True,
        },
        # P0-A + G2 (2026-07-28): 三锁接线. 均为 BLOCKING (不在 SOFT_CHECKS, exit!=0 → gate [FAIL]).
        #   layer-call-direction: new-violation blocking (baseline 存量 11 grace, 已实现 L213-229;
        #     G1 --files 增量快路径, pre-commit <1s, CI strict 全量 ~3s).
        #   mof-capabilities-drift: exit 1 on any drift (声明/执行鸿沟, 当前 drift=0).
        #   doc-claims: exit 1 on findings (scope=all 17 projects, 当前 0 findings).
        # 定位 SSOT: governance-checks.yaml (CR-X4-LAYER-CALL / CR-X4-REGISTRY-DRIFT / CR-X4-DOC-CLAIMS).
        # 旧注释 "exit=0 只报告不阻断 / 需另加 baseline" 已废 (baseline L213-229 早已实现, G2 核实).
        {
            "id": "mof-capabilities-drift-check",
            "command": ["bin/mof/check-mof-capabilities-drift.py"],
        },
        {"id": "doc-claims-check", "command": ["bin/mof/check-doc-claims.py"]},
        {
            "id": "layer-call-direction-check",
            "command": [
                "bin/ssot/check-layer-call-direction.py",
                "--baseline",
                ".omo/_truth/registry/layer-call-baseline.txt",
            ],
        },
    ],
}

# 动态读取并组装策略
# 门禁命令的**旗标归一化**：唯一消费点，两种来源（submodule 策略 / DEFAULT_POLICY）都生效。
REQUIRED_COMMAND_FLAGS: dict[str, tuple[str, ...]] = {
    # 这些 check 靠 `--json` 输出 `measured:false` 才能被 `_declared_not_measured` 归类。
    # 名单不是手写的: 由「自报 measured 的 check」全量枚举导出 —— 凡在 GATES_LIST 里、
    # 脚本会吐 `measured` 而 effective command 不带 `--json` 的, 都必须在这里补上,
    # 否则 submodule 策略会整体绕过 DEFAULT_POLICY 的旗标 (2026-12-10 复盘)。
    "check-evidence-freshness": ("--json",),
    "check-governance-ratio": ("--json",),
    "dependency-baseline-drift": ("--json",),
    "check-severity-registry": ("--json",),
    "check-work-landed": ("--json",),
    # 下面 7 条是 2026-12-10 补的: 它们都会吐 `measured`, 但两个策略面都没带 `--json`
    # (current-state-coherence 只在 DEFAULT_POLICY 里有, 于是 sgf 加载时自报被读丢)。
    "auto-fix-loop": ("--json",),
    "capability-ownership": ("--json",),
    "check-evidence-honest-closure": ("--json",),
    "current-state-coherence": ("--json",),
    "debt-staleness": ("--json",),
    "debt-integrity-check": ("--json",),
    "service-config-drift": ("--json",),
    "service-config-validate": ("--json",),
    # 2026-12-15 补 2 条: 两件都是 `gate: true` 的阻断档, 但输入面全在 gitignore 面
    # (.omo/_delivery/agent-workflow/runs + .omo/state/collab-dualtrack.yaml,
    # .omo/_delivery/collab-scenarios) ⇒ CI 干净检出上按构造双双缺席, 旧实现打印
    # PASS = 空绿, 等于「门禁永不失败」。带 --json 才能让它们自报 measured:false。
    "check-silent-loss": ("--json",),
    "check-adversarial-effectiveness": ("--json",),
    # doc-link-check 在 sgf-policy.yaml 里声明的是**不带 --json** 的命令, 而子模块
    # 策略优先于 DEFAULT_POLICY ⇒ 生效命令没有 --json, 它自报的 measured 永远读不到
    # (2026-12-15 实测: 生效命令 ['bin/ssot/doc-link-check.py'])。
    "doc-link-check": ("--json",),
    "check-cockpit-ui-dist": ("--json",),
    # 它的两个子检查输入面不同命: collab-dualtrack.yaml 被跟踪(CI 在),
    # brief 投影在 .omo/state/runtime/(gitignore) ⇒ CI 缺席。带 --json 才能把
    # `partial: true` + `parts` 吐出来, 让「brief 那半边没跑」在报告里显形。
    "check-dual-track-purity": ("--json",),
}


def normalize_gate_commands(policy: dict) -> dict:
    """给 `REQUIRED_COMMAND_FLAGS` 声明的 check 补齐旗标（就地修改并返回）。

    命令的权威面有两个：`projects/ecos` 的 sgf-policy.yaml（子模块在时就它说了算）与
    本文件的 DEFAULT_POLICY（fallback）。2026-11-25 实测发现：只在 DEFAULT_POLICY 里
    加旗标时, 子模块策略会**整体绕过** ⇒ 「自报没测成」契约在 CI 与齐备检出上从未生效
    （partial 树反而生效, 恰好反了）。故统一在此补齐, 不再依赖任一来源自带旗标。
    """
    for gate in policy.get("gates", []):
        flags = REQUIRED_COMMAND_FLAGS.get(gate.get("id"))
        if not flags:
            continue
        cmd = list(gate.get("command") or [])
        for flag in flags:
            if flag not in cmd:
                cmd.append(flag)
        gate["command"] = cmd
    return policy


POLICY = normalize_gate_commands(load_sgf_policy() or DEFAULT_POLICY)
GATES_LIST = list(POLICY.get("gates", DEFAULT_POLICY["gates"]))

# 根侧覆盖 write-owner-audit 的采集面 (与下面 root-owned guards 同一理由: 子模块更新不得
# 静默改回)。sgf-policy.yaml 给的是 `--staged`, 而 git 索引在门禁实际运行的每个场合都是空集 ——
# CI 的 actions/checkout 不 stage、post-commit 时索引已清空、手工跑门禁也不 stage —— 于是
# 「审计 0 个文件 ⇒ PASS」恒真, write-owners.yaml 声明的 no-direct-write 从未生效 (实录 #5149,
# 债务项 OMO-WRITEOWNER-AUDIT-VACUOUS-FOUR-PATHS)。范围面才看得见交付的改动; 先以 --advisory
# 只报数上线 —— 实测近 200 commits 里触及规则面的 30 个有 21 个是 broker 自身写入, 直接阻断
# 会误拦合规交付, 是否升为阻断留给 owner 裁决。
_woa_cmd = ["bin/ssot/write-owner-audit.py", "--range", "auto", "--advisory"]
for _i, _g in enumerate(GATES_LIST):
    if _g.get("id") == "write-owner-audit":
        GATES_LIST[_i] = {**_g, "command": _woa_cmd}
        break
else:
    GATES_LIST.append({"id": "write-owner-audit", "command": _woa_cmd})

# Root-owned convergence and root-directory guards are intentionally appended outside
# the ecos submodule policy so a submodule update cannot silently remove them.
for _root_gate in (
    {
        "id": "root-directory-governance",
        "command": ["bin/ssot/root-directory-governance-scan.py", "--check", "--json"],
    },
    {
        "id": "bin-scripts-convergence-audit",
        "command": ["bin/ssot/bin-scripts-convergence-audit.py", "--check", "--json"],
    },
    {
        # advisory: affected_roots 自上次复审后被 commit 碰过 ⇒ 条目说的那件事
        # 可能已不成立。判据是**信号不是判决** (roots 变了 != 条目错了), 只报数不阻断;
        # 但必须可达 —— 不可达的工具等于没有。读数按落在 roots 上的 commit 数降序,
        # 二元命中在活跃期会全红、没有区分度。
        "id": "debt-staleness",
        "command": ["bin/gac/check-debt-staleness.py"],
        "timeout": 120,
    },
    {
        "id": "omo-runtime-final-tree",
        "command": [
            "bin/gac/omo-runtime-stamp-policy.py",
            "--treeish",
            "HEAD",
            "--json",
        ],
    },
):
    if not any(gate.get("id") == _root_gate["id"] for gate in GATES_LIST):
        GATES_LIST.append(_root_gate)

# Root-owned observability/contract guards. 这两条在 ci-surfaces.yaml 里声明
# `workflow: gac-gate.yml`, 但 gac-gate.yml **不跑 ci-check-runner** ⇒ 那个声明
# 从未被任何平面执行 (2026-11-23 实测: 运行时 GATES_LIST 90 条里没有它们,
# 五个平面全缺席)。与 write-owner-audit 同因: 声明与执行面不符的登记项,
# 只有真的进运行时面才算接线。两者当前都是 advisory (限期未到), 不阻断。
for _root_gate in (
    {
        "id": "cron-interpreter-executability",
        "command": ["bin/gac/check-cron-interpreter-executability.py"],
        "timeout": 180,
    },
    {
        # 调度心跳: `stale` (桩部署过而批死) 阻塞; `missing` (该机器未部署此桩) 只报告。
        # 接线动机 (2026-12-12): 本判据此前**只有单测、没有任何 CI/gate 调用点** ⇒ 从不
        # 运行; 实测 `cron-fast` 自 2026-12-10 11:20 起心跳冻结 (进程卡死占着锁), 无
        # 人发现。`missing` 不阻塞是它能进共享门禁的前提 —— gac-gate 在 CI 与主机
        # 是同一条命令, 而 CI 与任何新检出天然 missing。
        "id": "scheduler-heartbeats",
        "command": ["bin/gac/check-scheduler-heartbeats.py", "--strict"],
        "timeout": 120,
    },
    {
        "id": "gate-detail-contract",
        "command": ["bin/gac/check-gate-detail-contract.py"],
        "timeout": 120,
    },
):
    if not any(gate.get("id") == _root_gate["id"] for gate in GATES_LIST):
        GATES_LIST.append(_root_gate)

# Root-owned document governance is intentionally appended outside the ecos
# submodule policy so a submodule update cannot silently remove the gate.
if not any(gate.get("id") == "doc-governance" for gate in GATES_LIST):
    GATES_LIST.append(
        {
            "id": "doc-governance",
            "command": ["bin/ssot/doc-governance-check.py", "--no-new-warnings"],
        }
    )

# Root-owned current-state projection: the external ecos policy cannot remove
# the guard that keeps state, goals, tasks and Scene Card activation explicit.
if not any(gate.get("id") == "current-state-coherence" for gate in GATES_LIST):
    GATES_LIST.append(
        {
            "id": "current-state-coherence",
            "command": ["bin/ssot/current-state-coherence.py", "--json"],
        }
    )

# Root-owned 终态任务证据有效性守卫 (2026-11-23 接线):
# 债务项 VERIFY-MODE-TASK-JUDGE-UNWIRED: `verify.py --mode task` 长期未接任何门禁，
# 导致终态债务证据校验空转。先以 advisory/SOFT_CHECKS 接入，保持可见性而不阻断存量。
if not any(gate.get("id") == "task-verify" for gate in GATES_LIST):
    GATES_LIST.append(
        {
            "id": "task-verify",
            "command": ["bin/ssot/verify.py", "--mode", "task"],
            "timeout": 60,
            "note": "终态任务与债务证据有效性校验 (VERIFY-MODE-TASK-JUDGE-UNWIRED 接线); advisory 不阻断",
        }
    )

# Root-owned ADR-0466 法条 2 宿主零污染守卫 (2026-11-22 接线):
# ADR-0466 §5 法条 2 明文要求 `check-test-host-hygiene.py`「纳入门禁流水线」,
# 但它此前只登记在 bin/_registry, 没有任何执行入口 —— 一道被声明却不存在的防线。
# 它读**宿主**目录 (~/.local/share/omostation), 在 CI / 新克隆里那些目录不存在,
# 故走 `--json` + `measured: false` 契约: 缺席即诚实报「没测成」, 不报 PASS (空绿)。
if not any(gate.get("id") == "test-host-hygiene" for gate in GATES_LIST):
    GATES_LIST.append(
        {
            "id": "test-host-hygiene",
            "command": ["bin/gac/check-test-host-hygiene.py", "--json"],
        }
    )

# Root-owned BET 摘要漂移核对 (2026-12-13 接线):
# 债 BET-EVIDENCE-DIGEST-MASS-STALENESS-UNWIRED: `sync-bet-digests.py --check` 能测出
# 1985 条摘要漂移 (spec 331 + evidence.* 1654, 351 BET), 但 `.github/workflows/`、
# `Makefile`、`.omo/cron/` 三处零命中 —— 一道被声明却不存在的核对。
# 接成 **advisory (SOFT_CHECKS)**: 工具的判定里 `spec` 是契约摘要 (改了 spec 就必须改
# 台账), `evidence.*` 的语义 (证据面要不要不可变) 仍待裁, 所以不阻断; 但让它每次可见。
# 噪声有界: 工具输出最多 10 条 + "and N more"。
if not any(gate.get("id") == "bet-digest-drift" for gate in GATES_LIST):
    GATES_LIST.append(
        {
            "id": "bet-digest-drift",
            "command": ["bin/ssot/sync-bet-digests.py", "--check"],
            "timeout": 300,
            "note": "BET 摘要漂移 (spec 契约摘要 + evidence.*); advisory 不阻断, 见债 BET-EVIDENCE-DIGEST-MASS-STALENESS-UNWIRED",
        }
    )

# 债 BET-DONE-SPEC-DIGEST-MASS-STALENESS (路径 (d) 的落地工具): `bet-spec-body-drift.py`
# 沿 git log 反查与 content_digest 相等的那一版, 再按正文归一化比对, 分成
# mechanical_only / body_drift / unverifiable —— 2026-12-13 实测 498 条:
# body_drift 6 / mechanical_only 476 / unverifiable 16。它已登记在
# bin/_registry/scripts/governance/ (maturity: stable) 却三处零命中, 与
# sync-bet-digests 同为「被声明却不存在的核对」。
# 接成 **advisory (SOFT_CHECKS)**: 三条处置路线 (re-attest / 冻结快照 / 归一化口径)
# 仍待裁, 但 6 条真 body_drift 应当每次可见。噪声有界: 报告模式 26 行。
if not any(gate.get("id") == "bet-spec-body-drift" for gate in GATES_LIST):
    GATES_LIST.append(
        {
            "id": "bet-spec-body-drift",
            "command": ["bin/plan/bet-spec-body-drift.py"],
            "timeout": 300,
            "note": "BET spec 正文漂移 (mechanical_only/body_drift/unverifiable); advisory 不阻断, 见债 BET-DONE-SPEC-DIGEST-MASS-STALENESS",
        }
    )

# Root-owned X2 规则健康守卫 (2026-11-22 接线):
# ADR-0080 D1 把 `x2-rule-lint` 列为 4 个必接的 pre-commit 钩子之一, 理由是
# 「P83-P85 新增的治理工具均无集成, 治理质量靠 agent 自觉跑」。该 ADR 写的机制
# (`.pre-commit-config.yaml`) 在本仓是**声明表不是生效面** (见该文件顶部), 真正
# 的本地门禁是 gac-local-gate —— 于是这条要求在本面落空。同批 4 个里
# `adr-coverage` / `governance-dashboard` 已由 sgf-policy 纳进门禁, 这两个没有。
# 只接不带 `--strict` 的常规档: ADR 要求的是「字段错配阻塞」( error 级 ),
# warn 不阻塞 (当前 2 条 warn 是既有事实, 不该由接线那一刻翻红)。
if not any(gate.get("id") == "x2-rule-lint" for gate in GATES_LIST):
    GATES_LIST.append(
        {
            "id": "x2-rule-lint",
            "command": ["bin/gac/x2-rule-lint.py"],
        }
    )

# Root-owned conflict-marker guard (2026-08-07): 拦截 git 合并冲突标记 (<<<<<<< / >>>>>>>)
# 入库, 治本 ecos `0ff6ad3` 把冲突标记 commit 进 sgf-policy.yaml → test-gac-engine YAML 解析
# FAIL → 全仓 push 被卡. 放 root-owned 段, 防 ecos 子模块 policy 移除. 详见 ADR 见 evidence
# docs/operations/2026-08-07-pre-push-guard-regression-evidence.md (发现2).
if not any(gate.get("id") == "check-conflict-markers" for gate in GATES_LIST):
    GATES_LIST.append(
        {
            "id": "check-conflict-markers",
            "command": ["bin/gac/check-conflict-markers.py", "--all"],
        }
    )

if not any(gate.get("id") == "check-swarm-collision" for gate in GATES_LIST):
    GATES_LIST.append(
        {
            "id": "check-swarm-collision",
            "command": ["bin/gac/check-swarm-collision.py"],
        }
    )

# Root-owned 差距治理 gate (S1 CAP-OWN + S5 GOV-REBAL/AUTO-FIX/UX-NOISE):
# 放 root-owned 段防 ecos 子模块 sgf-policy 覆盖丢失 (S1 capability-ownership 曾被
# sgf-policy 覆盖, 未真正进 gate — 本段修复该盲区). 语义:
#   capability-ownership      CAP-OWN    能力删除防腐 (error 阻断)
#   derived-only-fast-track   GOV-REBAL  派生文档-only fast-track 判定 (软信号)
#   auto-fix-loop             AUTO-FIX   漂移检测→分类→修复闭环 (PATH-DRIFT error 阻断)
#   command-discovery         UX-NOISE   命令密度/重复/易混淆定位 (软信号)
#   sfop-slots                SFOP/DFSQ  COMP-WS 槽位 + 唯一 dispatcher (CR-SFOP-01/02 阻断)
#   execution-chain           脚本/CI/cron 触发链覆盖 (CR-EXEC-CHAIN-01 阻断)
for _gap_gate in (
    {
        "id": "capability-ownership",
        "command": ["bin/gac/check-capability-ownership.py"],
    },
    {
        "id": "derived-only-fast-track",
        "command": ["bin/gac/check-derived-only-fast-track.py"],
    },
    {
        "id": "auto-fix-loop",
        "command": ["bin/gac/auto-fix-loop.py"],
        "timeout": 150,
    },
    {
        "id": "command-discovery",
        "command": ["bin/gac/command-discovery.py"],
    },
    {
        "id": "sfop-slots",
        "command": ["bin/gac/check-sfop-slots.py", "--json"],
        "note": "SFOP/DFSQ: COMP-WS 必须声明 sfop_slot+dao_layer; 活跃 S 槽至多一个且为 COMP-WS-omo; H→B via F or cockpit.adapters; claimed-active cron must declare sfop_slot (CR-SFOP-01/02/05/06 阻断, 非 SOFT)",
    },
    {
        # lane 隔离历史欠账台账的自洽校验 (ADR-0122 §46)。
        # --check 只验台账**内在自洽** (不依赖完整历史) —— CI 的 checkout 默认
        # depth=1, 而「台账 == 实际历史」的等值校验要读全历史, 在 CI 上必然误报,
        # 故该 flag **刻意未实现** (理由同 lane-debt-ledger.py::_check_ledger 的
        # docstring; 曾被引作 --verify-history, 债条目
        # LANE-DEBT-LEDGER-VERIFY-HISTORY-UNIMPLEMENTED)。
        # 台账是纯记录面 (不被消费、不构成豁免), 故列为 SOFT。
        "id": "lane-debt-ledger",
        "command": ["bin/ops/lane-debt-ledger.py", "--check"],
    },
    {
        "id": "execution-chain",
        "command": ["bin/gac/check-execution-chain.py", "--json"],
        "timeout": 45,
        "note": "Fuse script-registry + ci-surfaces + cron; extra-active orphans fail-closed (CR-EXEC-CHAIN-01). Live gaps are warnings.",
    },
):
    if not any(gate.get("id") == _gap_gate["id"] for gate in GATES_LIST):
        GATES_LIST.append(_gap_gate)

# Root-owned DFSQ/v1 (2026-08-25): COMP-WS slot self-report + unique S=omo,
# plus fused constitution stack coverage (scripts × CI × cron × skill ×
# workflow × MCP × CLI × githooks). ecos sgf-policy.yaml may list these;
# append here so CHECKS cannot lose blocking ids on submodule overwrite.
# Not in SOFT_CHECKS / CI_ONLY / OPS_ONLY.
for _dfsq_gate in (
    {
        "id": "sfop-slots",
        "command": ["bin/gac/check-sfop-slots.py", "--json"],
    },
    {
        "id": "execution-chain",
        "command": ["bin/gac/check-execution-chain.py", "--json"],
        "timeout": 45,
    },
):
    if not any(gate.get("id") == _dfsq_gate["id"] for gate in GATES_LIST):
        GATES_LIST.append(_dfsq_gate)

# Root-owned bin 配额"变更侧问责" (2026-08-24, 并发 #2076): 每次变更自己负责守恒.
# 检查 <base>..HEAD 中 bin/ 下 .py/.sh 新增 vs 删除, 净增 → FAIL.
# 全局计数 (gac-validate subtraction-quota) 降级 advisory, 本 check 为增量问责.
# 放 root-owned 段, 防 ecos 子模块 policy 移除.
if not any(gate.get("id") == "bin-quota-diff" for gate in GATES_LIST):
    GATES_LIST.append(
        {
            "id": "bin-quota-diff",
            "command": ["bin/gac/check-bin-quota-diff.py", "--base", "origin/main"],
        }
    )

# Root-owned §7 索引条首短语字面可命中门禁 (2026-11-11, BET-Y2Q4-T10-346):
# 放 root-owned 段而非 DEFAULT_POLICY["gates"] —— 本机 POLICY 由 ecos 子模块 sgf-policy.yaml
# 提供 (78 gates)，DEFAULT_POLICY 只是 policy 缺失时的降级副本，写进它等于没接线
# (CR-X2-GATE-DETAIL-CONTRACT 即栽在同一处：注册了但两条执行路径都不跑它)。
# 不进 SOFT_CHECKS —— 阻断与否由脚本自己的 ENFORCE_AFTER=2026-12-12 决定。
if not any(gate.get("id") == "pitfalls-index" for gate in GATES_LIST):
    GATES_LIST.append(
        {
            "id": "pitfalls-index",
            "command": ["bin/gac/check-pitfalls-index.py", "--json"],
            "timeout": 60,
        }
    )

# Root-owned PITFALL-GAT-006 detector (2026-09-05): 检测当前分支是否在 main 已自愈后
# 重复造轮子. 分支 diff 为空 + main 有近期 merge → WARNING (exit 0, 非阻断).
# 防多 agent 并发下修复目标已被其他 PR 达成, 合并后回退 main 正确值.
# 详见 .omo/_knowledge/pitfalls/gate/PITFALL-GAT-006.yaml
if not any(gate.get("id") == "pitfall-gat006-check" for gate in GATES_LIST):
    GATES_LIST.append(
        {
            "id": "pitfall-gat006-check",
            "command": ["bin/gac/check-pitfall-gat006.py"],
        }
    )


# ROOT 声明规则 5 守卫 (2026-09-19): task-yaml-rules.md 声称
# test_opc_phase_governance_alignment.py (18 tests) 阻断 self-add status 字段,
# 而该测试从未实现 → 悬空引用。本守卫以规则 5 真实语义落地 (gate_status 枚举 +
# readiness_status/cadence_status 禁入), 代替该悬空声明。
if not any(gate.get("id") == "task-field-governance" for gate in GATES_LIST):
    GATES_LIST.append(
        {
            "id": "task-field-governance",
            "command": ["bin/gac/check-task-field-governance.py"],
            "note": "TASK-YAML-RULES 规则 5 守卫: 阻断自加非规范 status 字段回归 "
            "(OPC P5-P7 事故复演)。gate_status 枚举守卫 + readiness_status/"
            "cadence_status 禁入。",
        }
    )

# Root-owned 测试集可收集性守卫 (2026-09-21): CI 只跑 ~11 个主仓测试文件
# (governance-check.yml 7 个 + gac-gate.yml 2 个 cockpit), 余下 ~353 个是
# "孤儿测试" —— 不运行 → 引用已删文件 / fixture 落后契约 无人知。
# 2026-09-21 实测: 4 个文件 collection error 即让 `pytest tests/` 整体 Interrupted,
# 使测试集既不能本地全量跑也不能接入 CI (腐化实例: 引用被 bin 配额归档的脚本)。
# 本守卫只验"每个测试文件可 import", 不执行测试 (故不受存量逻辑失败影响);
# 环境性缺失 (子模块未 init / 第三方包) 归 env 不 FAIL, 见脚本内分类器。
if not any(gate.get("id") == "test-collection" for gate in GATES_LIST):
    # 外层预算必须 **大于** `check-test-collection.py --timeout` 的内层上限
    # (600s), 否则内层挂死兜底永远没有机会生效 —— 外层先杀掉整个进程, 只留下
    # 一句 "TIMEOUT after 300s", 既读不出是「收集慢」还是「收集挂死」, 也拿不到
    # 脚本自己的分类报告 (仓内腐化 / 环境性跳过)。同 `test_gate_timeout_budget.py`
    # 已钉住的 `governance-semantic-gate` 不变量 (外层 >= 内层), 那条只覆盖了
    # 一个 gate, 漏了本条。
    #
    # 实测 (2026-12-10): 同一条 gate 的耗时在 63s 与 >300s 之间抖动, 先后把
    # `main` 48503903471 (08:23:42→08:29:05) 与本分支 48514612295 /
    # 48517003769 打成 TIMEOUT (三次日志均为 `TIMEOUT after 300s`, 无 stdout)。
    # 60s 的正常耗时对 300s 预算只有 5 倍余量, 而 runner 侧 CPU 争用足以吃掉它。
    GATES_LIST.append(
        {
            "id": "test-collection",
            "command": ["bin/gac/check-test-collection.py"],
            "timeout": 900,
            "note": "主仓测试集可收集性 (防孤儿测试腐烂); 仓内腐化 FAIL, 环境性跳过报告",
        }
    )

# 主仓 ci_only override (followup D 治本, 2026-07-03): 这俩 check 依赖全量子模块/generated,
# ci_only 原放 ecos sgf-policy (子模块), 被 ecos 主线开发覆盖丢失 (PR#93 ecos 184bca4 被 M3.GacRule 覆盖,
# origin/main gitlink 悬空). 移主仓强制 ci_only (non-strict pre-commit 跳, CI strict 兜底),
# 不依赖易被子模块主线覆盖的 ecos SSOT.
_CI_ONLY_OVERRIDE_MAIN = {"governance-evolution", "doc-ssot-lint"}
for _g in GATES_LIST:
    if _g["id"] in _CI_ONLY_OVERRIDE_MAIN:
        _g["ci_only"] = True

# Machine/runtime mutation must never be reached through a command named
# validate/check/gate.  The live ECOS policy predates the ops_only field, so
# keep a root-owned fail-safe until that projection is migrated.  Operators can
# still invoke the installer directly when they explicitly intend to mutate
# LaunchAgents and launchd state.
_OPS_ONLY_OVERRIDE_MAIN = {"install-watch-agent"}
for _g in GATES_LIST:
    if _g["id"] in _OPS_ONLY_OVERRIDE_MAIN:
        _g["ops_only"] = True

# ── 并集底座（2026-11-26）────────────────────────────────────────────────────
# DEFAULT_POLICY 里这 5 条在 submodule 策略中没有等价命令, 于是齐备树/CI **从不执行**
# （债条目 GATE-POLICY-SOURCE-COVERAGE-SKEW）。这里在生效策略缺该 id 时从 DEFAULT 回填,
# 使两套策略的 gate 集合一致 —— 前提已实测: 这 5 条在齐备树手跑全部 rc=0, 回填不会立刻变红。
#
# 明确**不含** `submodule-ancestry-gate`: 它与 sgf-policy 的 `check-submodule-rewind`
# 是同一脚本 (仅多 --range/--no-write-debt 旗标), 回填等于把同一个检查跑两遍。
DEFAULT_BACKFILL_IDS = (
    "bdsk-shadow-sandbox",
    "debt-integrity-check",
    "error-knowledge-check",
    "sweep-index-check",
    "test-coverage-check",
)
for _bid in DEFAULT_BACKFILL_IDS:
    if not any(g.get("id") == _bid for g in GATES_LIST):
        _backfilled = next(
            (g for g in DEFAULT_POLICY["gates"] if g.get("id") == _bid), None
        )
        if _backfilled is not None:
            GATES_LIST.append(_backfilled)

# 归一化再跑一遍**最终** GATES_LIST: 上面的 root-owned append 与 backfill 都不经过
# `normalize_gate_commands` (它只作用于 POLICY["gates"]), 于是 REQUIRED_COMMAND_FLAGS
# 对它们无效 —— 2026-12-10 实证 `debt-staleness` 因此仍无 `--json`, 其 `measured:false`
# 自报被门禁读丢。放在这里, 字典才是**所有** gate 的旗标来源。
normalize_gate_commands({"gates": GATES_LIST})

CHECKS = tuple((g["id"], g["command"]) for g in GATES_LIST)
CI_ONLY_CHECKS = {g["id"] for g in GATES_LIST if g.get("ci_only")}
CI_SKIP_CHECKS = {g["id"] for g in GATES_LIST if g.get("ci_skip")}
OPS_ONLY_CHECKS = {g["id"] for g in GATES_LIST if g.get("ops_only")}
AGENT_WORKFLOW_GATE_CHECKS = {g["id"] for g in GATES_LIST if g.get("agent_workflow_only")}
BROKEN_CHECKS = {g["id"] for g in GATES_LIST if g.get("broken")}
# Live sgf-policy.yaml often omits timeout; semantic-gate runs several
# subprocesses and false-timeouts at the 15s default. Named defaults apply
_DEFAULT_CHECK_TIMEOUTS = {
    # The default doctor runs 23 registered checks plus its AGCP drift probe
    # sequentially and exceeded 60s; use a finite 120s end-to-end boundary.
    "agent-workflow-doctor": 120,
    # Dry-run detection has sequential git diff (30s), registry validation
    # (30s), document validation (60s) and branch lookup (5s). Allow 25s
    # for local parsing/overhead; retain the finite hard timeout and all checks.
    "auto-fix-loop": 150,
    # 2026-09-30: 60s 预算结构性不可能满足 —— governance-semantic-gate.py 内部
    # `_run_json` 每个子检查就允许 180s, 一次要跑 8 个子检查。实测同机三次
    # 56.26s / 38.36s / 30.47s (2 倍方差, 6+ 并发 agent), 三次语义全 PASS
    # (ok=true blocking_failures=0), 但 60s 硬顶只有 3.7s 余量, 于是周期性
    # TIMEOUT 并被当成 blocking ERROR 翻转整个 gate —— 阻断交付却不代表任何
    # 语义问题。这与上方 agent-workflow-doctor 60s→120s 是**同一个病**。
    # 预算提到 180s, 与内部单子检查上限对齐, 留约 3 倍于实测最大值的余量。
    "governance-semantic-gate": 180,
    "execution-chain": 45,
    "layer-call-direction-check": 45,
    "gac-drift": 45,
    "mof-schema-validate": 45,
    "sfop-slots": 45,
    # bet-retro-due-check: CI 冷环境 import yaml + 读 378-bet ledger 需 7-8s,
    # gate 内系统负载下超 15s 默认 → false TIMEOUT (2026-09-08 CI 实证, PR #3436)
    "bet-retro-due-check": 60,
    # agent-workflow-compliance: 同默认 15s 太薄。实测（共享 delivery 面 168 个
    # run）稳定 17.4 / 18.1 / 17.6s ⇒ **此前每次必超时**（门禁里 returncode=-1
    # `TIMEOUT after 15s`）而单跑 rc=0 —— 与 bet-retro-due-check 同类的
    # false TIMEOUT, 只是触发面在「带共享 delivery 锚点的检出」而非 CI 冷环境。
    # 60s ≈ 3.3× 实测最大值, 与 governance-semantic-gate 的余量口径一致。
    "agent-workflow-compliance": 60,
    # pitfall-gat006-check: 内部 git fetch origin main 自身就有 ~10s 超时,
    # 15s 外层默认给 fetch+log 的余量太薄, CI 负载下反复 false TIMEOUT
    # (2026-09-11 CI 实证, PR #3518, 与 PR #3436 同一类问题同一个修法)
    "pitfall-gat006-check": 30,
}
_CHECK_TIMEOUTS = {g["id"]: g.get("timeout", _DEFAULT_CHECK_TIMEOUTS.get(g["id"], 15)) for g in GATES_LIST}
# SOFT checks: finding_topics 仍输出, 但不翻转 gate (门禁降噪)
#
# NOTE: `governance-semantic-gate` 曾列在此处, 理由写作 "evolution/release_ready
# 是软信号" —— 该理由已失效, 且掩盖了脚本内部的分级:
#   blocking=True (常规模式即阻断): gac-mof-validate / adr-coverage / service-config-validate
#   blocking=release-only:          agent-workflow-status / governance-evolution-packages
#                                   (非 --release 时 blocking=False, 本就非阻断)
# 把整个聚合器降级为 soft, 使上述 blocking 子检查的失败【无法翻转 gate】——
# 与 sgf-policy.yaml 对其 "阻断性" 的声明自相矛盾。实证: ADR 一致性缺陷
# (重复编号 / INDEX 失配) 曾因此零成本进入 main (#4113 事后修复)。
# 移除后交回脚本自身退出码 (0 if not blocking_failures else 1) 决定。
# 退出码约定 (skip ≠ pass): check 脚本以 78 (sysexits 风格) 表示「条件性跳过」
# —— 依赖的运行时产物 (gitignored) 不在本机, 检查没跑. gate 把它算作 not-ok
# 但**不阻断**: 报 [SKIP] 而非 PASS (否则就是假绿), 也不翻转 gate (产物缺失
# 在 CI/新 worktree 是常态). 消费方: bin/ssot/test-mcp-kos.py (KOS 索引缺失).
CHECK_SKIP_EXIT_CODE = 78

SOFT_CHECKS = {
    "brief-protect",  # BRIEF.md protect 提示手工修改, 非门禁阻断
    "current-state-coherence",  # 运行态动态推导软信号
    "ci-surfaces-check",  # CI Surface 重叠软警告
    "derived-only-fast-track",  # GOV-REBAL (S5): 纯派生文档 fast-track 建议, 非阻断
    "command-discovery",  # UX-NOISE (S5): 命令密度/重复定位, 非阻断
    "resident-bos-check",  # CR-RESIDENT-BOS-01: agora bos-services.yaml 缺 resident 域, 非阻断
    "pitfall-gat006-check",  # PITFALL-GAT-006: 分支与 main 等价检测, 警告不阻断
    "lane-debt-ledger",  # lane 隔离历史欠账台账自洽校验, 纯记录面不阻断
    "task-verify",  # VERIFY-MODE-TASK-JUDGE-UNWIRED: 终态任务与债务证据校验, advisory 不阻断
    "bet-digest-drift",  # BET-EVIDENCE-DIGEST-MASS-STALENESS-UNWIRED 接线: 摘要漂移可见但不阻断
    "bet-spec-body-drift",  # BET-DONE-SPEC-DIGEST-MASS-STALENESS 路径(d)接线: 正文漂移可见但不阻断
}


# ── E1 (2026-09-28): gate 并行执行 ──────────────────────────────────────
# gate 默认进线程池并行; 下列 gate 因【写工作区/state/子模块】、【走网络/远程】
# 或【独占本机资源】必须串行 —— 并行会引入数据竞争或 remote 冲突。
# 分类依据: 2026-09-27 对 87 个 gate 的逐项普查(命令级读写判定)。
# 新增 gate 默认走并行 ⇒ 配静态守卫 + tests/unit/gac/test_gac_local_gate_parallel.py
# 断言本集合覆盖全部已知写类, 防未来新增写类 gate 漏登记。
SERIAL_ONLY: frozenset[str] = frozenset(
    {
        # 写类: 会改工作区 / .omo/state / 子模块指针
        "gac-validate",  # 有规则级错误时追加写 .omo/_knowledge/rule-violations.jsonl
        "install-watch-agent",  # --write + shutil 写 launchd (ops_only, 自动运行恒跳过)
        "agent-workflow-lint",
        "agent-workflow-integrations",
        "agent-workflow-adapters",
        "agent-workflow-bootstrap",  # 必写 run state
        "agent-workflow-verify-plan",
        "agent-workflow-compliance",
        "agent-workflow-doctor",
        "agent-workflow-observe",
        # 网络/远程: 并行会引发 remote 争用
        "pitfall-gat006-check",  # 实跑 git fetch origin main
        "gac-compute-onboard-check",  # curl/urllib 探测本地算力服务 (broken)
        # 独占本机资源: socket / sqlite
        "bus-e2e-harness",  # 起本机 ZMQ loopback socket + 子进程
        "gac-consensus-inject-check",  # 可能 ALTER sqlite (kos DB)
    }
)

# 静态守卫: SERIAL_ONLY 里若有拼错/未登记的 id, 并行化就不会生效于该名称 —— 显式告警
_unknown_serial_only = SERIAL_ONLY - {g["id"] for g in GATES_LIST}
if _unknown_serial_only:  # pragma: no cover - 配置错误提示
    print(
        f"[WARN] SERIAL_ONLY 含未登记/拼错的 gate（并行化对它们无效）: {sorted(_unknown_serial_only)}",
        file=sys.stderr,
    )


def _available_ram_gb() -> float:
    """系统空闲内存 (GB); 取不到时返回 -1.0 (未知, 不猜)。

    判据用 vm_stat 的 free 页 —— 与 2026-12-23 内核 panic 的崩溃水位同源:
    崩溃瞬间 free = 914 页 = 14.3 MB; 本机日常水位 10~20 GB。
    不用 inactive 兜底: 崩溃现场 inactive 仍有 57 GB, 但那批文件页被 git
    映射着、回收不掉, 不能当"可用"算。
    """
    try:
        out = subprocess.run(
            ["vm_stat"], capture_output=True, text=True, timeout=5
        ).stdout
    except Exception:  # noqa: BLE001 - 读不到就当未知, 不猜
        return -1.0
    page = 16384
    free = None
    for line in out.splitlines():
        if line.startswith("page size of"):
            try:
                page = int(line.split()[3])
            except (IndexError, ValueError):
                pass
        elif line.startswith("Pages free:"):
            try:
                free = int(line.split(":", 1)[1].strip().rstrip("."))
            except (IndexError, ValueError):
                free = None
    if free is None:
        return -1.0
    return free * page / (1024**3)

def _gate_jobs() -> int:
    """并行度: GAC_GATE_JOBS 覆盖, 默认 min(4, cpu_count); 空闲内存不足时回退串行。

    <=1 即完全回退串行。

    2026-12-23: 默认并发 8 → 4, 并加内存水位闸。
      起因: pre-push 门禁并发扇出 git, 把物理内存压到只剩 14.3 MB,
      压缩器打满 100% 硬上限 ⇒ watchdogd 90 秒签不到 ⇒ 内核 panic
      (当日 4 次, 签名 panic(cpu N): watchdog timeout: no checkins from
      watchdogd in 92~94 seconds; 栈快照里 8~13 个并发 git 各映射 ~87 GB
      文件页)。
      并发只改墙钟不改结论 (见本文件 run_checks 的 slots 归位逻辑),
      所以降并发不改变任何判定结果, 只改耗时。
    """
    try:
        configured = int(os.environ.get("GAC_GATE_JOBS", "0"))
    except ValueError:
        configured = 0
    if configured > 0:
        return configured
    avail = _available_ram_gb()
    if 0 <= avail < 4.0:
        print(
            f"[WARN] 空闲内存仅 {avail:.1f} GB (阈值 4 GB) ⇒ 门禁并行度回退串行, "
            "避免 git 扇出压垮内存 (2026-12-23 内核 panic 治本)",
            file=sys.stderr,
        )
        return 1
    return max(1, min(4, os.cpu_count() or 1))


# Concurrent-write isolation (P79 治本):
#   多 agent 共享主树时, 一个 gate run 期间另一个 agent 写入 .omo/state/*.yaml
#   会让 read-then-check 的子进程看到 torn state. 解决方案: 在 gate 启动时
#   snapshot 所有 read 输入路径的 (mtime, size) 指纹, 每跑完一个 check 比对
#   一次, 如有变化 emit topic=concurrent-write-drift (severity=warn, blocking=False)
#   让用户知道 gate 结果可能受 concurrent 写干扰, 但不 fail. CI 上更彻底:
#   启动时 acquire fcntl 锁 .omo/_delivery/.gate-lock (5min timeout), 阻止其他
#   agent 的 omo state sync 同窗口跑. 本地用 flock 不阻塞其他 agent 走旁路.
SNAPSHOT_PATHS = (
    ".omo/state/health.yaml",
    ".omo/state/system.yaml",
    ".omo/state/system_health.yaml",
    ".omo/_control/governance-data.json",
    ".omo/_control/debt-dashboard/current.yaml",
    ".omo/_delivery/observability/events.jsonl",
    ".omo/_delivery/agent-workflows/events.jsonl",
    ".omo/_truth/registry/governance-checks.yaml",
)


def _read_state_fingerprint() -> dict[str, tuple[float, int]]:
    """Snapshot (mtime, size) for each known read-side state file."""
    fp: dict[str, tuple[float, int]] = {}
    for rel in SNAPSHOT_PATHS:
        p = WORKSPACE / rel
        try:
            st = p.stat()
            fp[rel] = (st.st_mtime, st.st_size)
        except FileNotFoundError:
            fp[rel] = (0.0, -1)
    return fp


_CONCURRENT_DRIFT = {"detected": False, "files": []}
_state_fingerprint_snapshot: dict[str, tuple[float, int]] = {}


def _check_drift(snapshot: dict[str, tuple[float, int]]) -> list[str]:
    """Diff current (mtime, size) against snapshot. Return list of drifted paths."""
    drift: list[str] = []
    for rel, before in snapshot.items():
        p = WORKSPACE / rel
        try:
            st = p.stat()
            now = (st.st_mtime, st.st_size)
        except FileNotFoundError:
            now = (0.0, -1)
        if now != before:
            drift.append(rel)
    return drift


def _update_drift_topic(report: dict, drift: list[str]) -> None:
    """Record concurrent-drift finding as a soft warning topic."""
    if not drift:
        return
    _CONCURRENT_DRIFT["detected"] = True
    _CONCURRENT_DRIFT["files"] = list(drift)
    topic = {
        "check": "gac-local-gate",
        "topic": "concurrent-write-drift",
        "label": "并发写盘漂移 (concurrent agent wrote during gate run)",
        "command": "git status --short .omo/ && uv run --with pyyaml python bin/agent-workflow.py compliance",
        "returncode": 1,
        "severity": "warn",
        "blocking": False,
        "summary": f"{len(drift)} state file(s) mutated mid-run: {', '.join(drift[:5])}",
        "finding_count": 1,
    }
    topics = report.get("finding_topics") or []
    topics.append(topic)
    report["finding_topics"] = topics


def _is_ci_env() -> bool:
    """CI 环境 (GitHub Actions 等). 本地运维 check (doctor 等) 在此跳过."""
    return os.environ.get("GITHUB_ACTIONS") == "true" or os.environ.get("CI") == "true"


def staged_files_git() -> list[str]:
    """git diff --cached 读 staged 文件."""
    result = subprocess.run(
        ["git", "diff", "--cached", "--name-only"],
        cwd=WORKSPACE,
        capture_output=True,
        text=True,
        check=False,
    )
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def staged_touches_agent_workflow() -> bool:
    """staged 是否涉 agent-workflow (doctor/compliance/verify 只在涉时跑)."""
    return any(
        f
        in {
            "bin/agent-workflow.py",
            "lib/agent_workflow_projection.py",
            "tests/test_agent-workflow.py",
            "tests/test_agent_workflow_projection.py",
        }
        or f == ".omo/_truth/registry/agent-workflows.yaml"
        or f.startswith(".omo/_truth/registry/agent-workflows/")
        for f in staged_files_git()
    )


def gate_checks(
    scope: str = "staged",
    files: list[str] | None = None,
    run_id: str = "",
    strict: bool = False,
    risk_profile: str | None = None,
) -> tuple[tuple[str, list[str]], ...]:
    touch_aw = strict or staged_touches_agent_workflow()
    result: list[tuple[str, list[str]]] = []
    for name, command in CHECKS:
        if name in OPS_ONLY_CHECKS:
            continue  # explicit operator action; automatic verification is read-only
        if name in AGENT_WORKFLOW_GATE_CHECKS and not touch_aw:
            continue  # staged 不涉 agent-workflow → skip, 隔离并发 dirty
        if name in CI_ONLY_CHECKS and not strict:
            continue  # 全局 digest pre-commit 不稳定 → CI 兜底
        if name in CI_SKIP_CHECKS and _is_ci_env():
            continue  # 本地运维 check (doctor), CI 无 .venv/CLI → 跳
        if name in BROKEN_CHECKS and not strict:
            continue  # 已知不可用 (broken: True), 仅 strict 模式下检查
        if risk_profile == "low" and name not in {
            "doc-governance",
            "doc-link-check",
            "check-conflict-markers",
            "layer-call-direction-check",
            "doc-claims-check",
            "check-submodule-rewind",
        }:
            continue
        if risk_profile == "medium" and name not in RISK_AWARE_CHECKS:
            continue
        if name == "change-lane-check":
            result.append((name, scoped_change_lane_command(scope, files, run_id)))
        elif name == "doc-link-check":
            cmd = scoped_doc_link_command(scope, files, run_id, strict)
            if cmd is None:
                continue  # 无 staged md → skip
            result.append((name, cmd))
        elif name == "layer-call-direction-check":
            # G1: pre-commit 增量快路径 (--files staged <1s), CI strict 全量 baseline
            result.append((name, scoped_layer_call_command(scope, files, command, strict)))
        else:
            result.append((name, command))
    return tuple(result)


def _matched_files_from_env() -> list[str]:
    raw = os.environ.get("AGENT_WORKFLOW_MATCHED_FILES", "")
    if not raw:
        return []
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(payload, list):
        return []
    return [str(item) for item in payload if str(item)]


def scoped_change_lane_command(
    scope: str = "files",
    files: list[str] | None = None,
    run_id: str = "",
) -> list[str]:
    cmd = ["bin/change-lane-check.py"]
    if scope == "staged":
        cmd.append("--staged")
    elif scope == "files":
        for file in sorted(files or _matched_files_from_env()):
            cmd.extend(["--file", file])
    elif scope == "run":
        for file in sorted(change_lane_files_for_scope(scope, files, run_id)):
            cmd.extend(["--file", file])
    return cmd


def _doc_link_globs() -> tuple[str, ...]:
    """Read canonical LOCAL_DOC_GLOBS from doc-link-check.py so scoped matches default."""
    import ast

    doc_check_py = WORKSPACE / "bin" / "ssot" / "doc-link-check.py"
    try:
        tree = ast.parse(doc_check_py.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "LOCAL_DOC_GLOBS":
                        val = ast.literal_eval(node.value)
                        if isinstance(val, (tuple, list)) and all(isinstance(item, str) for item in val):
                            return tuple(val)
    except (OSError, SyntaxError, ValueError):
        pass
    return (
        "AGENTS.md",
        "CLAUDE.md",
        "README.md",
        "ARCHITECTURE.md",
        "LAYER-INDEX.md",
        "projects/AGENTS.md",
        "projects/*/AGENTS.md",
        "projects/*/CLAUDE.md",
    )


def _matches_doc_link_surface(path: str, globs: tuple[str, ...] | None = None) -> bool:
    """Segment-exact match against doc-link-check LOCAL_DOC_GLOBS.

    PurePosixPath('docs/README.md').match('README.md') returns True in Python, which
    would leak docs/** notes such as docs/pitfalls.md into scoped --files checks.
    """
    import fnmatch
    from pathlib import PurePosixPath

    parts = PurePosixPath(path).parts
    if not parts or any(p in ("", ".", "..") for p in parts):
        return False
    patterns = globs if globs is not None else _doc_link_globs()
    for pat in patterns:
        pat_parts = PurePosixPath(pat).parts
        if len(parts) == len(pat_parts) and all(
            fnmatch.fnmatchcase(part, pat_part) for part, pat_part in zip(parts, pat_parts)
        ):
            return True
    return False


def scoped_doc_link_command(scope: str, files: list[str] | None, run_id: str, strict: bool) -> list[str] | None:
    # --json: doc-link-check 在「全部断链目标都属输入没备齐」时自报 measured:false,
    # 只有 JSON 才能让 gac-local-gate 的 _declared_not_measured 归到 not_measured。
    if strict:
        return ["bin/ssot/doc-link-check.py", "--json"]

    if scope == "files":
        candidates = list(files or _matched_files_from_env())
    elif scope == "run":
        candidates = change_lane_files_for_scope(scope, files, run_id)
    else:
        candidates = staged_files_git()

    md_files = [f for f in candidates if _matches_doc_link_surface(f)]
    if not md_files:
        return None
    return ["bin/ssot/doc-link-check.py", "--json", "--files"] + md_files


def scoped_layer_call_command(scope: str, files: list[str] | None, base_command: list[str], strict: bool) -> list[str]:
    """G1: layer-call 增量快路径 (治 CI >25s 超时, 2026-07-28).

    strict (CI) → base_command 全量 baseline 检查 (覆盖完整, ~3s).
    非 strict (pre-commit) → 只扫 staged .py/.ts/.tsx, base_command 追加 --files (<1s).
    无 staged 代码文件 → base_command (全量, 保持覆盖, 不跳过).
    """
    if strict:
        return base_command
    if scope == "staged":
        staged = staged_files_git()
    elif scope == "files":
        staged = files or _matched_files_from_env()
    else:
        staged = files or []
    code_files = [f for f in staged if f.endswith((".py", ".ts", ".tsx"))]
    if not code_files:
        return base_command
    return base_command + ["--files"] + code_files


def change_lane_files_for_scope(scope: str, files: list[str] | None, run_id: str) -> list[str]:
    if scope == "staged":
        return staged_files_git()
    if scope == "files" and files:
        return files
    if scope == "run" and run_id:
        run_file = WORKSPACE / f".omo/_delivery/agent-workflows/runs/{run_id}.yaml"
        if run_file.is_file():
            try:
                import yaml

                run_data = yaml.safe_load(run_file.read_text(encoding="utf-8")) or {}
                return run_data.get("claim_policy", {}).get("files", [])
            except Exception:
                pass
    return []


# ADR-0209 A6: three finding-topic checks — classify structured issues even on soft warn.
FINDING_TOPIC_CHECKS: dict[str, dict[str, str]] = {
    "governance-semantic-gate": {
        "topic": "governance-semantic",
        "label": "治理语义门 (semantic / evolution / service-config)",
    },
    "gac-compute-onboard-check": {
        "topic": "compute-onboard",
        "label": "算力并网自检 (AetherForge 五渠连通)",
    },
    "bus-usage-report": {
        "topic": "bus-dormant-adapter",
        "label": "总线休眠适配器 (declaration without execution)",
    },
    "pitfall-gat006-check": {
        "topic": "pitfall-gat006-redundant-branch",
        "label": "分支等价检测 (main 已自愈 / 重复造轮子)",
    },
}

ADAPTIVE_CHECKS: set[str] = {
    "check-submodule-rewind",
}

RISK_AWARE_CHECKS: set[str] = {
    "doc-governance",
    "doc-link-check",
    "check-conflict-markers",
    "layer-call-direction-check",
    "doc-claims-check",
    "mof-capabilities-drift-check",
    "change-lane-check",
    "check-submodule-rewind",
    "submodule-ancestry-gate",
    "check-work-landed",
    "check-governance-ratio",
    "check-redline-coverage",
    "check-workorder-schema",
    "check-dual-track-purity",
    "check-silent-loss",
    "check-adversarial-effectiveness",
    "check-evidence-honest-closure",
    "check-gateway-status-doc",
    "check-foundry-deck-coverage",
    "check-evidence-freshness",
    "check-governance-trend",
    "bus-usage-report",
    "bos-tracking-gate",
    "check-index-drift",
    "gac-validate",
    "gac-drift",
    "write-owner-audit",
    "test-mcp-kos",
    "check-cockpit-ui-dist",
    "agent-workflow-lint",
    "agent-workflow-integrations",
    "agent-workflow-adapters",
    "agent-workflow-bootstrap",
    "agent-workflow-observe",
    "governance-evolution",
    "mof-schema-validate",
    "mof-state-bridge",
    "mof-drift",
    "m4-bootstrap-reflex",
    "doc-ssot-lint",
    "doc-ssot-snapshots",
    "dependency-baseline-drift",
    "matrix-consistency",
    "governance-semantic-gate",
    "adr-coverage",
    "sweep-index-check",
    "state-freshness-check",
    "current-state-coherence",
    "check-dashboard-registry-consistency",
    "check-toolbox-ssot",
    "check-domain-m1-alignment",
    "test-gac-engine",
    "service-config-validate",
    "service-config-drift",
    "gac-consensus-inject-check",
    "gac-compute-onboard-check",
    "test-coverage-check",
    "debt-integrity-check",
    "omo-state-write-guard",
    "brief-protect",
    "check-severity-registry",
    "derived-only-fast-track",
    "auto-fix-loop",
    "command-discovery",
}


def _adaptive_threshold(metrics_file: Path, check: str, window: int = 50) -> int | None:
    try:
        proc = subprocess.run(
            [
                sys.executable,
                str(WORKSPACE / "bin" / "gac" / "adaptive-gate.py"),
                "--check",
                check,
                "--window",
                str(window),
                "--file",
                str(metrics_file),
            ],
            capture_output=True,
            text=True,
            cwd=WORKSPACE,
            timeout=10,
        )
        if proc.returncode != 0:
            return None
        data = json.loads(proc.stdout)
        return int(data.get("recommended_warn_threshold") or 0) or None
    except Exception:
        return None


def run_check(name: str, command: list[str]) -> dict[str, object]:
    # Gate commands are either bare script paths (legacy) or carry an explicit
    # interpreter token (new ecos sgf-policy gates, e.g. ["python3", "bin/..."]).
    # Strip a leading interpreter token so we don't double-invoke the interpreter
    # (sys.executable + "python3" -> python3: can't open file 'python3').
    cmd = list(command)
    if cmd and cmd[0] in {"python3", "python"}:
        cmd = cmd[1:]
        cmd = [sys.executable, *cmd] if cmd else [sys.executable]
    elif cmd and cmd[0] in {"bash", "sh"}:
        cmd = cmd[1:] or ["true"]
    else:
        cmd = [sys.executable, *cmd] if cmd else [sys.executable]
    timeout = _CHECK_TIMEOUTS.get(name, 15)
    started_ns = time.time_ns()
    try:
        result = subprocess.run(
            cmd,
            cwd=WORKSPACE,
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
        duration_ms = int((time.time_ns() - started_ns) / 1_000_000)
        return {
            "name": name,
            "command": " ".join(command),
            "ok": result.returncode == 0,
            "returncode": result.returncode,
            # CONDITIONAL SKIP (exit 78): 运行时产物缺失导致无法执行 —— 不是
            # 通过, 也不是失败. 不翻转 gate, 但必须以 [SKIP] 显形 (假绿防线).
            "skipped": result.returncode == CHECK_SKIP_EXIT_CODE,
            "stdout": result.stdout.strip(),
            "stderr": result.stderr.strip(),
            "duration_ms": duration_ms,
        }
    except subprocess.TimeoutExpired:
        duration_ms = int((time.time_ns() - started_ns) / 1_000_000)
        return {
            "name": name,
            "command": " ".join(command),
            "ok": False,
            "returncode": -1,
            "skipped": False,
            "stdout": "",
            "stderr": f"TIMEOUT after {timeout}s",
            "duration_ms": duration_ms,
        }


def run_checks(checks: Any) -> list[dict[str, object]]:
    """按 `checks` 原序返回 results; 无副作用 gate 并行, SERIAL_ONLY 串行。

    与串行实现**结果逐项等价**: results[i] 恒对应 checks[i]（按 index 归位），
    因此 stdout 行序 / finding_topics 序 / --metrics 记录序都与串行完全一致。

    串行项在池启动**之前**按序跑完（而非与池并发）—— 让写类 gate 独占时段，
    避免"写类正在写、读类同时读"的竞争。

    GAC_GATE_JOBS<=1 时完全回退串行（零成本回退开关）。
    """
    results: list[Any] = [None] * len(checks)
    parallel_idx: list[int] = []
    for i, (name, _command) in enumerate(checks):
        if name in SERIAL_ONLY:
            results[i] = run_check(*checks[i])
        else:
            parallel_idx.append(i)

    jobs = _gate_jobs()
    if parallel_idx and jobs > 1:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            futures = {pool.submit(run_check, *checks[i]): i for i in parallel_idx}
            for future in as_completed(futures):
                results[futures[future]] = future.result()
    else:
        for i in parallel_idx:
            results[i] = run_check(*checks[i])
    return results


# 「没测成」的原因词汇表 —— **显式集合**。任何新的原因必须在这里登记,
# 否则门禁会当场告警（防新原因无声漂移, 与 REQUIRED_SUBMODULES /
# REQUIRED_COMMAND_FLAGS 同一纪律）。截至 2026-11-26 的实际原因:
#   missing_input          —— check 自报输入缺失 (current-state-coherence)
#   entrypoint_missing     —— check 的入口脚本不在本树 (#5371)
#   dependencies_unchecked —— check 声明所需的子模块未检出 (#5588)
#   targets_absent         —— 断链目标全属输入没备齐 (doc-link-check #5579)
#   paths_absent           —— error 级目标全属输入没备齐 (capability/auto-fix #5582)
#   scan_incomplete        —— 推导基准的扫描面不完整 (dependency-baseline #5585)
#   generation_failed      —— 上游报告生成失败 (check-evidence-freshness #5557)
KNOWN_NOT_MEASURED_REASONS = frozenset(
    {
        "missing_input",
        "entrypoint_missing",
        "dependencies_unchecked",
        "targets_absent",
        "paths_absent",
        "scan_incomplete",
        "generation_failed",
        # 本机 ~/Library/LaunchAgents 缺席 ⇒ 没有可比对的已装 plist（见
        # OMO-DEBT-GATE-SERVICE-CONFIG-DRIFT-HOST-STATE-INPUT-NO-PROVENANCE）
        "launchd_observer_unavailable",
        # 注册表层没有 generate:true 的启用 launchd 服务 ⇒ 零比对（T393 下线潮后
        # 8 条启用 launchd 记录全部由 ~/local/bin/schedulers 维护）。零比对不是通过。
        "no_generator_owned_launchd_services",
        # 治理台账缺席 ⇒ 无从算占比（check-governance-ratio 自报）。不报的话 0/0
        # 会印成「恒 PASS 空绿」—— 与 OMO-DEBT-GOVERNANCE-RATIO-WAIVER-PLANE-MISMATCH
        # 记录的「waiver 两面永不同时成立」是同一处。
        "no_ledger",
        # agent-workflow 的 runs 目录缺席 ⇒ 无从比对落地情况（check-work-landed 自报;
        # 干净检出/CI 恒定缺席, 不是仓库缺陷）
        "no_runs_dir",
        # 参考面 sgf-policy.yaml 在未检出的 projects/ecos 里 ⇒ 零比对基准
        # （check-severity-registry 自报；旧实现拿空基准 {} 当全红, 见债
        # GATE-CLEAN-CHECKOUT-NOISE）
        "reference_absent",
    }
)

# 「缺输入」类未判定不构成仓库缺陷 —— 但必须显形为未判定 (docs/pitfalls.md:
# 「缺输入不是仓库缺陷，不该阻断；但它必须显形为未判定」)。它们是「没测成」而不是
# 「测了有问题」, 所以不计入 hard_fails (报告仍单列 not_measured 并打印「没测成」)。
# 唯一例外是 `entrypoint_missing`: 脚本本身缺席 = 幽灵登记 (命令/委派声明的目标不
# 存在), 那是真缺陷, 继续阻断 —— 否则删掉在册脚本就等于静默关掉一道闸。
# 但「脚本在**没检出的子模块**里」不是幽灵登记: 分类时先分流成 dependencies_unchecked
# (见 `_inside_unchecked_submodule`), 所以这条例外只对真·仓库内的入口生效 ——
# 否则干净检出会平白多 2 条硬红 (mof-schema-validate / mof-state-bridge)。
NOT_MEASURED_STILL_BLOCKING = frozenset({"entrypoint_missing"})


def warn_if_unknown_reason(name: str, reason: str) -> None:
    """未登记的原因立刻告警 —— 让「新增原因」成为一次显式动作。"""
    if reason not in KNOWN_NOT_MEASURED_REASONS:
        print(
            f"⚠️  `{name}` 自报了未登记的原因 `{reason}` —— "
            "请把它加进 KNOWN_NOT_MEASURED_REASONS",
            file=sys.stderr,
        )


def _json_payload(item: dict[str, object]) -> dict | None:
    """check 的 stdout 若是 JSON **对象**则返回, 否则 None。

    坏 JSON / 非 JSON / 数组都返回 None —— 与 `_declared_not_measured` 同一条
    「不猜」纪律 (纯文本报错不当作结构化读数)。
    """
    stdout = str(item.get("stdout") or "").lstrip()
    if not stdout.startswith("{"):
        return None
    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def _declared_not_measured(item: dict[str, object]) -> str | None:
    """check **自己**声明「我没测成」时返回原因, 否则 None。

    契约: check 在没能测量它该测的东西时, 输出 JSON
    `{"measured": false, "reason": "<kind>", ...}`。由 check 自己声明,
    **不让门禁去猜报错文本** —— 那是匹配拼写, 与本仓「判据与被检对象
    不共享失效模式」的纪律相反。

    典型: `current-state-coherence` 在输入 (.omo/state/system.yaml) 缺失时
    输出 `{"measured": false, "reason": "missing_input"}` —— 这不是发现,
    是「这棵树没备齐输入」。见债条目 GATE-CLEAN-CHECKOUT-NOISE。
    """
    payload = _json_payload(item)
    if payload is not None and payload.get("measured") is False:
        return str(payload.get("reason") or "unspecified")
    return None


def _missing_entrypoint(name: str, command: object, item: dict[str, object]) -> str | None:
    """check 的**入口本身**不在这棵树里 ⇒ 它根本没跑起来 (如子模块脚本未检出)。

    与 `_declared_not_measured` 互补: 那一类是「跑起来了但输入缺失」(由 check
    自报), 这一类是「连跑都没跑起来」—— 没有 check 代码可改, 只能由门禁按
    **命令自己的入口路径**判定 (结构性判据, 不是匹配报错文本)。

    实测 (2026-11-15, fresh worktree): 87 个 check 里 2 个属这一类 ——
    `mof-schema-validate` / `mof-state-bridge` (入口在 projects/ecos 子模块)。
    """
    if item.get("ok"):
        return None
    if _declared_not_measured(item):
        return None
    tokens = [str(t) for t in (command or [])]
    for token in tokens:
        if not token or token.startswith("-"):
            continue
        if not token.startswith(("bin/", "projects/", "tests/", "runtime/", "protocols/", "docs/", ".omo/", "lib/")):
            continue
        if not (WORKSPACE / token).exists():
            return token
    return None


def _inside_unchecked_submodule(entrypoint: str, unchecked: set[str]) -> str | None:
    """入口路径落在**未检出**子模块里 —— 那是输入没备齐, 不是幽灵登记。

    与 `_missing_entrypoint` 分工: 那一类只看「入口在不在」, 分不出
    「脚本被删了」(真缺陷) 与「脚本在没检出的子模块里」(输入缺席)。判据与
    `bin/lib/input_absence.py::unchecked_submodule` 同形 (声明的子模块 + `.git` 不在位)。

    实测 (2026-12-15, 真·干净检出 16 子模块未 init): `mof-schema-validate` /
    `mof-state-bridge` 的入口在 `projects/ecos` 里, 旧分类把它们当
    `entrypoint_missing` 保留阻断 ⇒ 干净检出平白多 2 条硬红。
    """
    rel = entrypoint.replace("\\", "/")
    for sub in sorted(unchecked, key=len, reverse=True):
        s = sub.replace("\\", "/").rstrip("/")
        if rel == s or rel.startswith(s + "/"):
            return sub
    return None


def extract_finding_topics(results: list[dict[str, object]]) -> list[dict[str, object]]:
    """Expand A6 checks into classified finding topics for agents/dashboards.

    Hard FAIL (returncode != 0) → severity error.
    Soft JSON findings with ok=false / non-empty findings → severity warn (does not
    flip gate ok by itself; the check's returncode still owns gate pass/fail).
    """
    topics: list[dict[str, object]] = []
    for item in results:
        name = str(item.get("name") or "")
        meta = FINDING_TOPIC_CHECKS.get(name)
        if not meta:
            continue
        base = {
            "check": name,
            "topic": meta["topic"],
            "label": meta["label"],
            "command": item.get("command"),
            "returncode": item.get("returncode"),
        }
        if not item.get("ok"):
            topics.append(
                {
                    **base,
                    "severity": "error",
                    "blocking": True,
                    "summary": (str(item.get("stderr") or item.get("stdout") or "")[:400] or "check failed"),
                }
            )
            continue
        # Soft findings from JSON-capable checks (e.g. governance-semantic-gate)
        stdout = str(item.get("stdout") or "")
        if not stdout.lstrip().startswith(("{", "[")):
            continue
        try:
            payload = json.loads(stdout)
        except json.JSONDecodeError:
            continue
        findings_raw: list[object] = []
        if isinstance(payload, dict):
            if payload.get("ok") is False:
                findings_raw.append(payload.get("summary") or payload.get("message") or "ok=false")
            nested = payload.get("findings") or payload.get("checks") or []
            if isinstance(nested, list):
                for row in nested:
                    if not isinstance(row, dict):
                        continue
                    if row.get("ok") is False or row.get("findings"):
                        findings_raw.append(
                            f"{row.get('id') or row.get('name') or 'item'}: "
                            f"{row.get('findings') or row.get('message') or 'not ok'}"
                        )
        if findings_raw:
            topics.append(
                {
                    **base,
                    "severity": "warn",
                    "blocking": False,
                    "summary": "; ".join(str(x) for x in findings_raw[:8]),
                    "finding_count": len(findings_raw),
                }
            )
    return topics


def _apply_adaptive_thresholds(
    checks: tuple[tuple[str, list[str]], ...],
    metrics_file: Path,
    window: int = 50,
) -> tuple[tuple[str, list[str]], ...]:
    result: list[tuple[str, list[str]]] = []
    for name, command in checks:
        if name not in ADAPTIVE_CHECKS:
            result.append((name, command))
            continue
        threshold = _adaptive_threshold(metrics_file, name, window=window)
        if threshold is None:
            result.append((name, command))
            continue
        new_command = [*command, "--warn-threshold", str(threshold)]
        result.append((name, new_command))
    return tuple(result)


GENERATED_INPUTS = (Path(".omo") / "state" / "system.yaml",)


def _uninitialized_submodules() -> list[str]:
    """未初始化的子模块名 (`git submodule status` 里 `-` 前缀那些)。"""
    try:
        proc = subprocess.run(
            ["git", "-C", str(WORKSPACE), "submodule", "status"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    names: list[str] = []
    for line in proc.stdout.splitlines():
        if not line.startswith("-"):
            continue
        parts = line[1:].strip().split()
        if len(parts) >= 2:
            names.append(parts[1])
    return names


def declared_source_preflight() -> dict[str, object]:
    """Observe declared source topology without asserting release pins or running gates.

    Detached declarations are not Gitlinks. A directory or cached .venv is not an
    observed repository. Reuse the existing source verifier's read-only identity
    and Git-root checks; preserve the existing hard/soft gate verdict separately.
    """
    verifier_path = Path(__file__).resolve().parents[2] / "scripts" / "verify_release_sources.py"
    try:
        spec = importlib.util.spec_from_file_location("_gac_release_source_verifier", verifier_path)
        if spec is None or spec.loader is None:
            raise ValueError("source verifier unavailable")
        verifier = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(verifier)
        declarations = verifier.declarations(WORKSPACE)
        links = verifier.gitlinks(WORKSPACE)
        if not declarations:
            raise ValueError("no declarations")
        if set(links) - set(declarations):
            raise ValueError("undeclared Gitlink")
        rows = []
        for rel, repo in sorted(declarations.items()):
            pin = links.get(rel)
            observed = verifier.observe(WORKSPACE, rel, repo, pin)
            rows.append({
                "path": rel,
                "layout": "GITLINK" if pin else "DETACHED_DECLARATION",
                "status": observed["status"],
            })
        counts = dict(sorted(Counter(row["status"] for row in rows).items()))
        incomplete = [row["path"] for row in rows if row["status"] not in {"PIN_MATCH", "OBSERVED_UNPINNED"}]
        return {
            "scope": "SOURCE_TOPOLOGY_ONLY",
            "status": "INCOMPLETE" if incomplete else "OBSERVED",
            "declared_count": len(rows),
            "gitlink_count": len(links),
            "detached_count": len(rows) - len(links),
            "status_counts": counts,
            "unverified_paths": incomplete,
            "projects": rows,
            "release_pin_verified": False,
            "runtime_verified": False,
        }
    except Exception as exc:
        # Malformed declarations, failed Git observation, or unavailable verifier is
        # not an empty successful inventory. No raw path/error text in evidence.
        return {
            "scope": "SOURCE_TOPOLOGY_ONLY",
            "status": "NOT_MEASURED",
            "reason": "DECLARED_SOURCE_TOPOLOGY_UNAVAILABLE",
            "error_type": type(exc).__name__,
            "declared_count": None,
            "gitlink_count": None,
            "detached_count": None,
            "status_counts": {},
            "unverified_paths": [],
            "projects": [],
            "release_pin_verified": False,
            "runtime_verified": False,
        }


def preflight_report() -> dict[str, object]:
    """这棵树的门禁输入是否备齐（子模块 / SGF policy / 生成态）。

    **这不是「跳过检查」**：所有 check 照跑、`hard_fails` 与退出码语义不变。
    它只把「检出未备齐」变成一个结构化字段，让那些**由缺输入造成的红**
    不再与真缺陷同形 —— 2026-11-15 实测（origin/main 的 fresh worktree）：
    `gac-local-gate --strict` 的 16/87 hard fail 全部由缺输入引起
    （子模块未初始化 15 + 生成态未物化 1），而 canonical 检出上是 0。
    没有这个字段时，agent 只能手工把 16 条红逐条定性，本轮被踩到三次。
    """
    reasons: list[str] = []
    sgf_loaded = SGF_POLICY_YAML.is_file()
    if not sgf_loaded:
        reasons.append(
            f"SGF policy 缺失: {SGF_POLICY_YAML.relative_to(WORKSPACE)}"
            "（projects/ecos 未初始化？gate 集合已退回 DEFAULT_POLICY）"
        )
    submodules = _uninitialized_submodules()
    if submodules:
        shown = ", ".join(submodules[:5]) + ("…" if len(submodules) > 5 else "")
        reasons.append(f"{len(submodules)} 个子模块未初始化: {shown}")
    declared_sources = declared_source_preflight()
    if declared_sources["status"] != "OBSERVED":
        if declared_sources["status"] == "NOT_MEASURED":
            reasons.append("declared source topology NOT_MEASURED")
        else:
            paths = declared_sources["unverified_paths"]
            reasons.append(f"declared source topology INCOMPLETE: {len(paths)} unverified checkout(s)")
    missing = [str(p) for p in GENERATED_INPUTS if not (WORKSPACE / p).is_file()]
    if missing:
        reasons.append(f"生成态缺失: {', '.join(missing)}（跑 make state-materialize 供一份）")
    return {
        "complete": not reasons,
        "sgf_policy_loaded": sgf_loaded,
        "uninitialized_submodules": submodules,
        "declared_sources": declared_sources,
        "missing_generated_inputs": missing,
        "reasons": reasons,
    }


IMPORT_PROBE_PACKAGES = ("omo", "cockpit", "ecos", "agora")


def interpreter_roots_report(
    packages: tuple[str, ...] = IMPORT_PROBE_PACKAGES,
) -> dict[str, object]:
    """当前解释器把各子模块包解析到哪棵树 —— 防「worktree 里的读数其实来自 canonical」。

    背景: 主检出 venv 装了指向 canonical 的 path hook (docs/pitfalls.md
    「canonical venv 的 path hook 把 worktree 里的 import omo 静默指向主检出」)。
    用该 venv 在 worktree 里跑门禁/测试时, 子模块代码其实来自 canonical ——
    读数看着正常, 量的却是另一棵树 (2026-11-18 本轮因此污染了 #5410 的验证读数)。
    本字段把「量的是哪棵树」写进报告, 与 `preflight` 同源: 只定性, 不改判定。
    """
    resolved: dict[str, str | None] = {}
    inside: dict[str, bool | None] = {}
    for name in packages:
        origin = None
        try:
            spec = importlib.util.find_spec(name)
        except (ImportError, ValueError):
            spec = None
        if spec is not None:
            origin = spec.origin
        resolved[name] = origin
        inside[name] = (
            None
            if origin is None
            else os.path.commonpath([origin, str(WORKSPACE)]) == str(WORKSPACE)
        )
    return {
        "workspace": str(WORKSPACE),
        "resolved": resolved,
        "inside_workspace": inside,
        "outside_workspace": sorted(n for n, ok in inside.items() if ok is False),
    }


# check **自己声明**它运行所需的子模块。未检出 ⇒ 该 check 不可能测出结论,
# 归 not_measured（reason=dependencies_unchecked）。
#
# 判据是**声明**而不是报错文本匹配（后者正是本仓禁止的形状）; 并且 CI 递归检出
# 全部子模块 ⇒ 这张表在 CI **永不触发**, 不改 CI 语义。见债条目 GATE-CLEAN-CHECKOUT-NOISE。
REQUIRED_SUBMODULES: dict[str, tuple[str, ...]] = {
    "agent-workflow-lint": ("projects/omo",),
    "agent-workflow-integrations": ("projects/omo",),
    "agent-workflow-adapters": ("projects/omo",),
    "agent-workflow-bootstrap": ("projects/omo",),
    "agent-workflow-verify-plan": ("projects/omo",),
    "agent-workflow-compliance": ("projects/omo",),
    "agent-workflow-doctor": ("projects/omo",),
    "agent-workflow-observe": ("projects/omo",),
    "test-gac-engine": ("projects/ecos",),
    "doc-ssot-lint": ("projects/ecos",),
    "governance-semantic-gate": ("projects/ecos",),
    "mof-capabilities-drift-check": ("projects/ecos",),
    "check-severity-registry": ("projects/ecos",),
    "m4-bootstrap-reflex": ("projects/ecos",),
    "governance-evolution": ("projects/agora", "projects/cockpit"),
    "check-cockpit-ui-dist": ("projects/cockpit-ui",),
    # 2026-12-10 补 10 条: 由 AST 枚举导出 —— 入口脚本的**非 docstring** 字符串常量里
    # 出现 `projects/<sub>` 路径 ⇒ 该子模块是它的输入, 缺席时必须归 not_measured
    # (否则 partial 检出下静默降级: 例 sfop-slots 直接 `warnings.append("skip slot scan")`
    # 就把主任务跳过了)。CI 递归检出全部子模块 ⇒ 本表在 CI 永不触发, 不改 CI 语义。
    "auto-fix-loop": ("projects/cockpit",),
    "bet-retro-due-check": ("projects/ecos", "projects/omo"),
    "check-governance-ratio": ("projects/ecos", "projects/metaos", "projects/omo"),
    "check-llm-gateway-only": ("projects/aetherforge", "projects/cockpit", "projects/omlxc"),
    "check-toolbox-ssot": ("projects/agora", "projects/ecos", "projects/knowledge/kairon"),
    "derived-only-fast-track": ("projects/cockpit",),
    "gac-compute-onboard-check": ("projects/aetherforge",),
    "m4-mcp-tool-integrity": ("projects/ecos",),
    "p74-silent-workflows": ("projects/omo",),
    "sfop-slots": ("projects/ecos", "projects/omo"),
    # 下面 2 条是 2026-12-10 用**实证**补的(非 AST): 在只 init 了 ecos 的 worktree 里跑
    # `--strict`, 这两个 gate 真的 FAIL —— `check-resident-mof-sync.py` 报
    # `roles.py not found: <ws>/projects/omo/...`、`check-resident-bos.py` 报
    # `bos-services.yaml 缺 8`。它们的子模块路径只写在 docstring 里, 上面那条 AST
    # 判据(有意剔除 docstring)看不见 —— 判据的盲区由这次实测补上。
    "resident-mof-sync-check": ("projects/omo", "projects/ecos"),
    "resident-bos-check": ("projects/agora",),
}


def _dependencies_unchecked(name: str, unchecked: set[str]) -> tuple[str | None, dict[str, object]]:
    """声明的子模块里有未检出的 ⇒ (reason, detail); 否则 (None, {})。"""
    required = REQUIRED_SUBMODULES.get(name)
    if not required:
        return None, {}
    missing = [rel for rel in required if rel in unchecked]
    if not missing:
        return None, {}
    return "dependencies_unchecked", {"required_submodules": list(required), "unchecked": missing}


def gate_coverage_report() -> dict[str, object]:
    """本树**实际生效**的 gate 集合与 DEFAULT_POLICY 的差异（只读, 不改判定）。

    策略来源是整体二选一（`POLICY = load_sgf_policy() or DEFAULT_POLICY`）, 所以
    「只在另一边存在的条目」会无声消失: 齐备树比 fallback 少 5 条（CI 从不执行它们),
    partial 树比齐备树少 28 条。方向都是反的 —— 见债条目 GATE-POLICY-SOURCE-COVERAGE-SKEW。
    """
    source = "sgf_policy" if POLICY is not DEFAULT_POLICY else "default_policy"
    effective_entries = [g["id"] for g in GATES_LIST]
    default_entries = [g["id"] for g in DEFAULT_POLICY["gates"]]
    effective = set(effective_entries)
    default_ids = set(default_entries)

    def _duplicates(ids: list[str]) -> list[str]:
        return sorted(i for i, n in Counter(ids).items() if n > 1)

    return {
        "source": source,
        "effective": len(effective),
        "default_total": len(default_ids),
        "only_in_default": sorted(default_ids - effective),
        "only_in_effective": sorted(effective - default_ids),
        # 同一策略内的 id 重复：集合口径会把它们折叠成一条, 于是「条目数」与「id 数」不等。
        # 2026-11-26 全靠「报告 74 / 手数 75」差 1 才偶然发现 DEFAULT_POLICY 里
        # state-freshness-check 重复 (债条目 GATE-DEFAULT-DUPLICATE-STATE-FRESHNESS) ——
        # 这种重复不会改变任何判定, 只会让覆盖读数少 1, 必须自己显形。
        "entries": {"effective": len(effective_entries), "default": len(default_entries)},
        "duplicate_ids": {
            "effective": _duplicates(effective_entries),
            "default": _duplicates(default_entries),
        },
    }


def run_gate(
    scope: str = "staged",
    files: list[str] | None = None,
    run_id: str = "",
    strict: bool = False,
    adaptive: bool = False,
    risk_profile: str | None = None,
) -> dict[str, object]:
    # Concurrent-write isolation snapshot (P79 治本).
    # 在所有 check 启动前拍下 read-side 状态指纹, 跑完后比对漂移.
    global _state_fingerprint_snapshot
    _state_fingerprint_snapshot = _read_state_fingerprint()
    change_lane_files = change_lane_files_for_scope(scope, files, run_id)
    checks = gate_checks(scope, files, run_id, strict, risk_profile=risk_profile)
    selected_check_count = len(checks)
    # Preserve coverage evidence for policy-selected checks omitted before execution.
    omitted_checks: list[dict[str, object]] = []
    # 子模块解耦后, 一批治理检查的输入在 projects/ecos 等子模块内。CI 干净检出不含子模块时
    # 这些检查无对象可校验 —— 统一跳过 (与子模块侧 CI 各司其职), 不误报。
    if not (WORKSPACE / "projects" / "ecos" / "pyproject.toml").is_file():
        _SUBMODULE_INPUT_GATES = {
            "governance-evolution", "mof-state-bridge", "m4-bootstrap-reflex",
            "dependency-baseline-drift", "governance-semantic-gate", "test-gac-engine",
            # Dual-track purity is root-local: tracked registry remains checkable even
            # when ecos is absent. Its own JSON reports a missing brief as partial.
            "error-knowledge-check", "check-evidence-freshness",
            "bus-usage-report", "check-index-drift", "mof-capabilities-drift-check",
        }
        runnable = []
        for name, command in checks:
            if name in _SUBMODULE_INPUT_GATES:
                omitted_checks.append({
                    "name": name,
                    "reason": "dependencies_unchecked",
                    "command": " ".join(command),
                    "required_submodules": ["projects/ecos"],
                    "unchecked": ["projects/ecos"],
                    "executed": False,
                })
            else:
                runnable.append((name, command))
        checks = runnable
    metrics_file = projection_read(
        WORKSPACE, "metrics_store", registry_root=WORKSPACE, state_root=runtime_state_root()
    )[0]
    if adaptive:
        checks = _apply_adaptive_thresholds(checks, metrics_file)
    results = run_checks(checks)
    finding_topics = extract_finding_topics(results)
    preflight = preflight_report()
    unchecked = set(preflight.get("uninitialized_submodules") or [])
    not_measured: list[dict[str, object]] = list(omitted_checks)
    partial_checks: list[dict[str, object]] = []
    for (name, command), result in zip(checks, results):
        if not isinstance(result, dict):
            continue
        reason = _declared_not_measured(result)
        detail: dict[str, object] = {}
        # 部分未测成: 子检查级的覆盖缺口 (如 check-dual-track-purity 的 brief 半边
        # 在 CI 按构造缺席)。不翻转总体红, 但必须显形 —— 否则读者会把
        # 「只查了一半」读成「全查过了」。与 not_measured 互斥分支无关, 故放在 continue 之前。
        payload = _json_payload(result)
        if payload is not None and payload.get("partial"):
            partial_checks.append({"name": name, "parts": payload.get("parts") or {}})
        if reason is None:
            entrypoint = _missing_entrypoint(name, command, result)
            if entrypoint is None:
                reason, detail = _dependencies_unchecked(name, unchecked)
            else:
                sub = _inside_unchecked_submodule(entrypoint, unchecked)
                if sub is not None:
                    # 入口在没检出的子模块里 ⇒ 输入没备齐 (不是「在册脚本被删」)。
                    reason = "dependencies_unchecked"
                    detail = {"required_submodules": [sub], "entrypoint": entrypoint}
                else:
                    reason = "entrypoint_missing"
                    detail = {"entrypoint": entrypoint}
        if reason is None:
            continue
        warn_if_unknown_reason(name, reason)
        not_measured.append(
            {"name": name, "reason": reason, "command": result.get("command"), **detail}
        )

    # HARD/SOFT 分离: soft checks 不翻转 gate. 条件性 SKIP (exit 78) 同样不阻断,
    # 但被归入 soft_warns —— 让它以 [SKIP]/SOFT WARN 显形, 而不是算作 PASS.
    # 「缺输入」类未判定同样不阻断 (见 NOT_MEASURED_STILL_BLOCKING): 它们自报
    # measured:false, 即「没测成」而非「测了有问题」; 把它们算成 hard fail 会让
    # 同一份报告里既「没测成」又「阻断」(债 GATE-NOT-MEASURED-STILL-BLOCKS:
    # 干净检出 11 条 hard fail 里 10 条同时被归 not_measured)。
    input_absent_names = {
        item["name"]
        for item in not_measured
        if item["reason"] not in NOT_MEASURED_STILL_BLOCKING
    }
    hard_fails = [
        r
        for r in results
        if not r["ok"]
        and r["name"] not in SOFT_CHECKS
        and not r.get("skipped")
        and r["name"] not in input_absent_names
    ]
    soft_warns = [
        r for r in results if not r["ok"] and (r["name"] in SOFT_CHECKS or r.get("skipped"))
    ]
    ok = len(hard_fails) == 0

    # Concurrent-write isolation: 比对所有 check 跑完后的 fingerprint
    drift = _check_drift(_state_fingerprint_snapshot)
    gate_coverage = gate_coverage_report()
    interpreter_roots = interpreter_roots_report()
    if not selected_check_count:
        coverage_status = "NO_CHECKS_SELECTED"
    elif (
        not_measured or partial_checks or not preflight.get("complete")
        or gate_coverage.get("source") == "default_policy"
        or interpreter_roots.get("outside_workspace")
        or any(r.get("skipped") for r in results)
        or len(results) != selected_check_count
    ):
        coverage_status = "INCOMPLETE"
    else:
        coverage_status = "SELECTED_CHECKS_MEASURED"
    # The existing blocking verdict is not a deployment readiness assertion.
    report = {
        "ok": ok,
        "coverage_status": coverage_status,
        "selected_check_count": selected_check_count,
        "executed_check_count": len(results),
        "preflight": preflight,
        "gate_coverage": gate_coverage,
        "interpreter_roots": interpreter_roots,
        "hard_fails": hard_fails,
        "soft_warns": soft_warns,
        "not_measured": not_measured,
        "partial_checks": partial_checks,
        "scope": scope,
        "run_id": run_id or None,
        "change_lane_files": change_lane_files,
        "checks": results,
        "finding_topics": finding_topics,
    }
    _update_drift_topic(report, drift)
    return report


def _print_broken_skips(checks_list: list[dict]) -> None:
    """只报**实际被跳过**的 broken 检查。

    旧实现无条件打印 `len(BROKEN_CHECKS)` —— 于是 `--strict` 下这 6 项明明
    已经执行 (实测 69 → 87 项), 提示却仍说它们被跳过, 且附一句
    「use --strict to include」(此时 --strict 已给)。读数与实现不符。
    改为拿实际执行的 check 名做差集, 并把名字列出来。
    """
    ran = {c.get("name") for c in checks_list}
    skipped = sorted(BROKEN_CHECKS - ran)
    if skipped:
        print(f"  ⚠️  {len(skipped)} broken/known-unavailable checks skipped (use --strict to include): {', '.join(skipped)}")


def _print_preflight(report: dict[str, object]) -> None:
    """检出未备齐时打出显式横幅 —— 让缺输入造成的红不被读成仓库缺陷。"""
    preflight = report.get("preflight")
    if not isinstance(preflight, dict) or preflight.get("complete"):
        return
    print(
        "⚠️  检出未备齐 —— 本次结果里的红**可能全部由缺输入造成**，不是仓库缺陷：",
        file=sys.stderr,
    )
    for reason in preflight.get("reasons") or []:
        print(f"    · {reason}", file=sys.stderr)
    print(
        "    备齐后再跑：git submodule update --init --recursive && make state-materialize",
        file=sys.stderr,
    )


def _print_interpreter_roots(report: dict[str, object]) -> None:
    """有子模块包解析到本树之外时打出横幅 —— 读数可能来自别的树。"""
    roots = report.get("interpreter_roots")
    if not isinstance(roots, dict):
        return
    outside = roots.get("outside_workspace") or []
    if not outside:
        return
    resolved = roots.get("resolved") or {}
    print(
        "⚠️  解释器把部分子模块包解析到**本工作区之外** —— 本次读数量的可能不是这棵树：",
        file=sys.stderr,
    )
    for name in outside:
        print(f"    · {name} → {resolved.get(name)}", file=sys.stderr)
    print(
        "    判据见 docs/pitfalls.md「canonical venv 的 path hook…」："
        "先 python -c \"import <包>; print(<包>.__file__)\" 确认指向哪棵树。",
        file=sys.stderr,
    )


def _print_gate_coverage(report: dict[str, object]) -> None:
    """打印本树**未执行**的 gate —— 策略来源差异是隐形的, 必须显形。"""
    cov = report.get("gate_coverage")
    if not isinstance(cov, dict):
        return
    missing = cov.get("only_in_default") or []
    duplicates = cov.get("duplicate_ids") or {}
    dup_default = duplicates.get("default") or []
    dup_effective = duplicates.get("effective") or []
    if not (missing or dup_default or dup_effective):
        return
    print(
        f"ℹ️  门禁策略来源 `{cov.get('source')}`: 生效 {cov.get('effective')} 条"
        f"（DEFAULT_POLICY {cov.get('default_total')} 条）",
        file=sys.stderr,
    )
    if missing:
        print(f"   有 {len(missing)} 条**在本树不执行**: {', '.join(str(m) for m in missing)}", file=sys.stderr)
    if dup_default or dup_effective:
        print(
            "   ⚠️ 策略内 id 重复（集合口径会折叠成一条，覆盖读数因此少算）: "
            f"DEFAULT={dup_default or '无'} / 生效={dup_effective or '无'}",
            file=sys.stderr,
        )


def _print_not_measured(report: dict[str, object]) -> None:
    """列出「自报没测成」的 check —— 它们不是发现, 别混进 findings。"""
    items = report.get("not_measured")
    if not isinstance(items, list) or not items:
        return
    print(
        f"⏸  {len(items)} 个 check **没测成**（缺输入或未执行, 不等于通过；阻断语义见 hard_fails）:",
        file=sys.stderr,
    )
    for item in items:
        if isinstance(item, dict):
            print(f"    · {item.get('name')}: {item.get('reason')}", file=sys.stderr)


def print_human(
    report: dict[str, object],
    verbose: bool = False,
    emit_events: bool = False,
) -> None:
    output_cfg = POLICY.get("settings", {}).get("output", {})
    terminal_mode = output_cfg.get("terminal_mode", "slim")

    checks_list: list[dict] = report["checks"]  # type: ignore[assignment]
    change_lane: list[dict] = report["change_lane_files"]  # type: ignore[assignment]
    is_ok: bool = report["ok"]  # type: ignore[assignment]
    checks_count = len(checks_list)
    soft_list: list[dict] = report.get("soft_warns") or []  # type: ignore[assignment]
    _print_preflight(report)
    _print_interpreter_roots(report)
    _print_gate_coverage(report)
    _print_not_measured(report)
    unmeasured = report.get("not_measured") or []
    partial = report.get("partial_checks") or []
    unmeasured_names = {
        item["name"] for item in unmeasured
        if item.get("reason") not in NOT_MEASURED_STILL_BLOCKING
    }
    coverage_status = report.get("coverage_status")
    coverage_gaps = bool(
        unmeasured or partial
        or coverage_status in {"INCOMPLETE", "NO_CHECKS_SELECTED"}
        or not (report.get("preflight") or {}).get("complete", True)
        or not checks_list
    )

    coverage_label = (
        "NO_CHECKS_SELECTED" if coverage_status == "NO_CHECKS_SELECTED" else "INCOMPLETE"
    )

    if is_ok and terminal_mode == "slim" and not verbose:
        print("═══ GaC local gate ═══")
        print(f"scope={report['scope']} change_lane_files={len(change_lane)}")
        if soft_list:
            # 跳过/软警告不能被 "ALL GREEN" 吞掉 (条件性 SKIP = 假绿).
            for item in soft_list:
                status = "SKIP" if item.get("skipped") else "WARN"
                print(f"[{status}] {item['name']} :: {item['command']}")
                if item.get("stdout"):
                    print(item["stdout"])
                if item.get("stderr"):
                    print(item["stderr"], file=sys.stderr)
        summary = []
        if soft_list:
            summary.append(f"{len(soft_list)} SOFT WARN")
        if unmeasured:
            summary.append(f"{len(unmeasured)} NOT_MEASURED")
        if partial:
            summary.append(f"{len(partial)} PARTIAL")
        if coverage_gaps:
            summary.append(coverage_label)
        tail = ", ".join(summary) if summary else "ALL GREEN"
        print(f"GaC local gate: PASS ({checks_count} checks executed, {tail})")
        partial_pass = report.get("partial_checks") or []
        if partial_pass:
            names = ", ".join(str(p.get("name")) for p in partial_pass)
            print(f"   ℹ️ 部分未测成 (只查了一半, 不进总体): {names}")
        _print_broken_skips(checks_list)
        if emit_events:
            _emit_gate_events(is_ok, report.get("hard_fails"), report.get("soft_warns"))
        return

    print("═══ GaC local gate ═══")
    print(f"scope={report['scope']} change_lane_files={len(change_lane)}")
    for item in checks_list:
        if item["name"] in unmeasured_names:
            status = "NOT_MEASURED"
        elif item["ok"]:
            status = "PASS"
        elif item.get("skipped"):
            status = "SKIP"
        elif item["name"] in SOFT_CHECKS:
            status = "WARN"
        else:
            status = "FAIL"
        print(f"[{status}] {item['name']} :: {item['command']}")
        if not item["ok"]:
            if item["stdout"]:
                print(item["stdout"])
            if item["stderr"]:
                print(item["stderr"], file=sys.stderr)
    topics_raw = report.get("finding_topics")
    topics: list[object] = topics_raw if isinstance(topics_raw, list) else []
    if topics:
        print(f"finding_topics={len(topics)}")
        for topic in topics:
            t = topic if isinstance(topic, dict) else {}
            print(f"  [{str(t.get('severity', 'info')).upper()}] {t.get('topic')}: {t.get('summary')}")
    _print_broken_skips(checks_list)
    hard_raw = report.get("hard_fails")
    hard_count = len(hard_raw) if isinstance(hard_raw, list) else 0
    soft_raw = report.get("soft_warns")
    soft_count = len(soft_raw) if isinstance(soft_raw, list) else 0
    parts = []
    if is_ok:
        parts.append("PASS")
    else:
        parts.append("FAIL")
    if soft_count:
        parts.append(f"{soft_count} SOFT WARN")
    if unmeasured:
        parts.append(f"{len(unmeasured)} NOT_MEASURED")
    if coverage_gaps:
        parts.append(coverage_label)
    print("GaC local gate: " + " | ".join(parts))
    partial = report.get("partial_checks") or []
    if partial:
        names = ", ".join(str(p.get("name")) for p in partial)
        print(f"   ℹ️ 部分未测成 (只查了一半, 不进总体): {names}")
    if emit_events:
        _emit_gate_events(is_ok, hard_raw, soft_raw)


def _emit_gate_events(is_ok: bool, hard_raw: Any, soft_raw: Any) -> None:
    """门禁结果 → 统一事件面 (governance:gate_failed / governance:gate_passed).

    非阻断: emit 失败不影响 gate 退出码. 事件面由 observability-events.py 提供.
    """
    if os.environ.get("OBSERVABILITY_EVENTS") == "0":
        return
    events_script = WORKSPACE / "bin" / "ssot" / "observability-events.py"
    if not events_script.exists():
        return
    import json as _json

    try:
        if not is_ok and isinstance(hard_raw, list):
            for r in hard_raw[:5]:
                name = r.get("name") if isinstance(r, dict) else str(r)
                payload = _json.dumps({"check": name, "gate": "gac-local-gate"}, ensure_ascii=False)
                subprocess.run(
                    [
                        sys.executable,
                        str(events_script),
                        "emit",
                        "--domain",
                        "governance",
                        "--type",
                        "governance:gate_failed",
                        "--severity",
                        "critical",
                        "--source",
                        "gac-local-gate",
                        "--payload",
                        payload,
                    ],
                    capture_output=True,
                    check=False,
                    timeout=30,
                )
        else:
            subprocess.run(
                [
                    sys.executable,
                    str(events_script),
                    "emit",
                    "--domain",
                    "governance",
                    "--type",
                    "governance:gate_passed",
                    "--severity",
                    "info",
                    "--source",
                    "gac-local-gate",
                    "--payload",
                    '{"gate": "gac-local-gate"}',
                ],
                capture_output=True,
                check=False,
                timeout=30,
            )
    except Exception:  # 非阻断
        pass


def _load_rule_vitality_tracker():
    """Lazy-load rule-vitality-tracker module (hyphenated filename needs importlib)."""
    import importlib.util

    tracker_path = WORKSPACE / "bin" / "gac" / "rule-vitality-tracker.py"
    if not tracker_path.exists():
        return None
    spec = importlib.util.spec_from_file_location("rule_vitality_tracker", str(tracker_path))
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _record_rule_vitality(report: dict[str, object]) -> None:
    """Record per-rule vitality entries from gate check results (BET-Y1Q2-T6-01)."""
    tracker = _load_rule_vitality_tracker()
    if tracker is None:
        return

    import yaml as _yaml

    mapping_path = WORKSPACE / ".omo" / "_truth" / "registry" / "rule-gate-mapping.yaml"
    if not mapping_path.exists():
        return
    try:
        mapping_data = _yaml.safe_load(mapping_path.read_text(encoding="utf-8")) or {}
    except Exception:
        return
    gate_to_rules = mapping_data.get("gate_to_rules", {})
    if not gate_to_rules:
        return

    enforcement_map: dict[str, str] = {}
    rules_path = WORKSPACE / ".omo" / "_truth" / "registry" / "governance-checks.yaml"
    if rules_path.exists():
        try:
            docs = [d for d in _yaml.safe_load_all(rules_path.read_text(encoding="utf-8")) if d]
            if docs:
                for r in docs[-1].get("gac", {}).get("rules", []):
                    enforcement_map[r["id"]] = r.get("enforcement", "required")
        except Exception:
            pass

    for item in report.get("checks", []):
        if not isinstance(item, dict):
            continue
        check_name = item.get("name", "")
        check_ok = bool(item.get("ok"))
        duration = int(item.get("duration_ms") or 0)
        for rule_id in gate_to_rules.get(check_name, []):
            try:
                tracker.record_vitality(
                    rule_id,
                    check_name,
                    violated=not check_ok,
                    enforcement=enforcement_map.get(rule_id, "required"),
                    duration_ms=duration,
                )
            except Exception:
                pass


def append_metrics(report: dict[str, object]) -> None:
    metrics_file = projection_write_path(
        WORKSPACE, "metrics_store", registry_root=WORKSPACE, state_root=runtime_state_root()
    )
    try:
        import yaml
    except Exception:
        yaml = None  # type: ignore[assignment]
    for item in report.get("checks", []):
        if not isinstance(item, dict):
            continue
        entry = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "check": item.get("name", ""),
            "ok": bool(item.get("ok")),
            "duration_ms": int(item.get("duration_ms") or 0),
        }
        if item.get("stderr"):
            entry["reason"] = item["stderr"][:200]
        elif item.get("stdout"):
            entry["reason"] = item["stdout"][:200]
        metrics_file.parent.mkdir(parents=True, exist_ok=True)
        with metrics_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    _record_rule_vitality(report)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the shared local GaC gate")
    parser.add_argument("--scope", choices=["staged", "files", "run"], default="staged")
    parser.add_argument("--file", action="append", default=[], help="Repo path for --scope files")
    parser.add_argument("--run-id", default="", help="Run id for --scope run")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON")
    parser.add_argument("--strict", action="store_true", help="跑全套 (CI 用)")
    parser.add_argument(
        "--emit-events",
        action="store_true",
        help="Explicitly append gate results to the shared observability event log",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print passing gate details under slim mode",
    )
    parser.add_argument(
        "--metrics",
        action="store_true",
        help="Record check results to metrics-store.jsonl",
    )
    parser.add_argument(
        "--adaptive",
        action="store_true",
        help="Enable adaptive threshold adjustment for supported checks",
    )
    parser.add_argument(
        "--risk-profile",
        choices=["low", "medium", "high"],
        help="Risk-aware gate filtering",
    )
    parser.add_argument(
        "--summarize",
        action="store_true",
        help="Generate Markdown summary of gate report",
    )
    parser.add_argument(
        "--alert",
        action="store_true",
        help="Run anomaly detection on metrics-store.jsonl after gate",
    )
    args = parser.parse_args()

    try:
        report = run_gate(
            args.scope,
            args.file,
            args.run_id,
            args.strict,
            args.adaptive,
            args.risk_profile,
        )
    except ValueError as exc:
        parser.error(str(exc))

    if args.summarize:
        try:
            import tempfile

            with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as tmp:
                json.dump(report, tmp, ensure_ascii=False, indent=2)
                tmp_path = tmp.name
            proc = subprocess.run(
                [
                    sys.executable,
                    str(WORKSPACE / "bin" / "gac" / "governance-summarizer.py"),
                    "--report",
                    tmp_path,
                ],
                capture_output=True,
                text=True,
                cwd=WORKSPACE,
            )
            if proc.returncode == 0:
                print(proc.stdout)
            else:
                print(f"[WARN] summarizer failed: {proc.stderr}", file=sys.stderr)
        except Exception as exc:
            print(f"[WARN] summarize failed: {exc}", file=sys.stderr)

    if args.metrics:
        try:
            append_metrics(report)
        except Exception as exc:
            print(f"[WARN] metrics append failed: {exc}", file=sys.stderr)

    if args.alert:
        try:
            anomaly_script = WORKSPACE / "bin" / "gac" / "anomaly-detector.py"
            proc = subprocess.run(
                [sys.executable, str(anomaly_script)],
                capture_output=True,
                text=True,
                cwd=WORKSPACE,
            )
            if proc.returncode == 0:
                print(proc.stdout)
            else:
                print(f"[WARN] anomaly detector failed: {proc.stderr}", file=sys.stderr)
        except Exception as exc:
            print(f"[WARN] alert run failed: {exc}", file=sys.stderr)

    if args.emit_events:
        _emit_gate_events(
            bool(report["ok"]),
            report.get("hard_fails"),
            report.get("soft_warns"),
        )

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_human(report, args.verbose)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
