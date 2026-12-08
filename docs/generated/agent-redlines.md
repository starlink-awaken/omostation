---
schema: md/v1
status: active
lifecycle: history
owner: governance-team
last-reviewed: 2026-12-08
type: derived
source: bin/mof/gen-agent-redlines.py → .omo/_truth/registry/governance-checks.yaml::gac.rules
---

# Agent 红线/灰线清单 (宪法 Wave 1)

> 自动生成 from `governance-checks.yaml::gac.rules` (90 rules). **不要手编辑**.
> severity 推导: executor ∈ {hook_pre_edit, ci_gate} → 🔴 red (阻塞); 否则 → 🟡 gray (warn).
> 重新生成: `python3 bin/mof/gen-agent-redlines.py`

## 🔴 红线 (78 条 — 阻塞 merge, agent 必须遵守)

### X1 (21)

| ID | Name | check_type | executor |
|----|------|-----------|----------|
| `CR-L0-BOS-RESOLVE` | BOS 声明/执行一致 | bos_resolve | mof_validate,evidence_smoke,ci_gate |
| `CR-X1-AGENT-AUDIT` | agent 操作审计链 | audit_chain | ci_gate,mcp_tool,omo_audit,evidence_smoke |
| `CR-L2-DIRECT-IO` | .omo 直写拦截 (走 omo ingress, 禁原生 write_text/mkdir) | direct_io_gate | ci_gate,omo_audit |
| `CR-X1-GOD-MODULE-LIMIT` | god-module 文件行数上限 (新代码 > 1500L 阻塞) | god_module | ci_gate,radar_cron |
| `CR-M4-BOOTSTRAP-REFLEX` | M4 自反校验门禁 (5-check) | audit_chain | hook_pre_edit,ci_gate,gac_local_gate |
| `CR-M4-SUBMODULE-HYGIENE` | 子模块卫生守门 | audit_chain | radar_cron,gac_local_gate,ci_gate |
| `CR-PRINCIPLE-FOLLOWED` | P76 沉淀原则 catalog 引用 | ssot_pointer | omo_audit,gac_local_gate,ci_gate |
| `CR-SEC-YAML-BYPASS` | yaml safe_load 强制 (禁止 yaml.load) | yaml_bypass | hook_pre_edit,ci_gate |
| `CR-SEC-SENSITIVE-WRITE` | 敏感信息硬编码禁止 | sensitive_write | hook_pre_edit,ci_gate |
| `CR-X2-GOD-MODULE-EDIT` | God Module 编辑门禁 (>800L) | god_module | hook_pre_edit,ci_gate |
| `CR-SEC-EVAL-EXEC` | eval/exec 禁止 (用 ast.literal_eval) | eval_exec | hook_pre_edit,ci_gate |
| `CR-PY-MUTABLE-DEFAULT` | 函数默认参数禁用 mutable | mutable_default | hook_pre_edit,ci_gate |
| `CR-PRINCIPLE-ENFORCEMENT` | 原则执行化 | audit_chain | omo_audit,ci_gate,evidence_smoke |
| `CR-SUBMODULE-REWIND` | 子模块指针回退检测 | audit_chain | ci_gate,gac_local_gate |
| `CR-P79-4-CATALOG-HEALTH-METRIC` | Catalog 健康指标 | audit_chain | ci_gate,omo_audit,evidence_smoke |
| `CR-X1-POLICIES-SSOT` | X1 治理策略 SSOT (GaC 索引) | legacy_index | omo_audit,ci_gate |
| `CR-X1-EXTERNAL-AGENT-AUDIT` | 外部 agent 接入审计 | audit_chain | ci_gate,evidence_smoke |
| `CR-CI-SURFACE-SSOT` | CI 平面检查登记 SSOT (ADR-0379 E-1) | legacy_index | ci_gate,omo_audit |
| `CR-RESIDENT-BOS-01` | resident 接口 BOS 路由 | bos_resolve | ci_gate,gac_local_gate,evidence_smoke |
| `CR-AGE-BOS-01` | AGE-v2 Cell 核心链路 BOS 路由 | bos_resolve | ci_gate,gac_local_gate |
| `CR-AGE-POLICY-01` | AGE-v2 Cell PDP/PEP 策略执行 | ssot_lint | ci_gate,gac_local_gate |

### X2 (19)

| ID | Name | check_type | executor |
|----|------|-----------|----------|
| `CR-X2-GAC-DRIFT` | GaC drift 自检 (注册表 vs 实际执行) | drift_audit | ci_gate,radar_cron |
| `CR-L1-RUNTIME-HEALTH` | 运行时健康监控新鲜 | freshness | omo_audit,ci_gate |
| `CR-X2-GAC-BOOTSTRAP` | GaC 自举递归 (工具活/indexed 完整/exec 有效/schema 自洽) | drift_audit | ci_gate,radar_cron |
| `CR-X2-GOVERNANCE-SEMANTIC-GATE` | 治理语义门禁统一契约 | schema_integrity | ci_gate,gac_local_gate |
| `CR-L4-DOMAIN-REGISTRY-FRESHNESS` | L4 域注册表新鲜度 | freshness | omo_audit,ci_gate |
| `CR-FOUNDRY-MONITOR` | Knowledge Foundry cron 监控 | drift_audit | radar_cron,omo_audit,gac_local_gate,ci_gate |
| `CR-COMMIT-LLM-ASSIST` | LLM-assisted commit (advisory 硬门) | drift_audit | omo_audit,gac_local_gate,ci_gate |
| `CR-EVIDENCE-DECLARED` | ADR closeout 引用 ≥1 evidence path | drift_audit | omo_audit,ci_gate |
| `CR-P77-6-2-TIER-FALLBACK-TEST` | 层级 fallback 测试 | schema_integrity | ci_gate,omo_audit |
| `CR-X2-FRESHNESS-SSOT` | X2 新鲜度规则 SSOT (GaC 索引) | legacy_index | omo_audit,ci_gate |
| `CR-X2-PROJECT-HEALTH-FRESHNESS` | 项目健康分新鲜度 | freshness | ci_gate |
| `CR-X2-DOC-FRESHNESS-GATE` | 文档新鲜度门禁 | freshness | ci_gate |
| `CR-X2-METRIC-TREND` | 治理指标趋势 | freshness | ci_gate |
| `CR-LLM-GATEWAY-ONLY` | LLM 推理统一接入层 | drift_audit | ci_gate |
| `CR-RESIDENT-STATUS-01` | resident daemon 水位活性 | freshness | ci_gate,gac_local_gate,omo_audit |
| `CR-AGE-MEMORY-01` | AGE-v2 Cell 记忆管道活性 | file_exists | ci_gate,gac_local_gate |
| `CR-X2-CRON-INTERP-EXECUTABILITY` | cron 解释器可执行性 | consistency_drift | ci_gate,gac_local_gate |
| `CR-X2-GATE-DETAIL-CONTRACT` | A 系门禁 detail 一致性 | consistency_drift | ci_gate,gac_local_gate |
| `CR-X2-PITFALLS-INDEX-INTEGRITY` | AGENTS.md §7 索引条首短语字面可命中 | consistency_drift | ci_gate,gac_local_gate |

### X3 (5)

| ID | Name | check_type | executor |
|----|------|-----------|----------|
| `CR-X3-DEBT-TIER` | 债务 X3 tier 必声明 | value_roi | omo_audit,ci_gate |
| `CR-X4-TEST-COVERAGE` | 测试覆盖检查 | test_coverage | omo_audit,ci_gate |
| `CR-X4-ADR-LINKS` | ADR 链接完整性 | doc_lifecycle | omo_audit,ci_gate |
| `CR-X3-DELIVERY-VALUE-GATE` | 交付 X3 价值门禁 | value_roi | ci_gate |
| `CR-AGE-EVENT-01` | AGE-v2 Cell 事件驱动路由 | ssot_lint | ci_gate,gac_local_gate |

### X4 (33)

| ID | Name | check_type | executor |
|----|------|-----------|----------|
| `CR-X4-HEALTH-SSOT` | 健康分 SSOT | ssot_pointer | hook_pre_edit,ci_gate,omo_audit |
| `CR-M0-STAGE-GATE` | M0 7 阶段 Stage/Gate 派生一致 | mof_stage_gate | mof_validate,mof_audit,ci_gate |
| `CR-L2-TASK-DELIVERABLE` | 任务 deliverable 文件路径必填 | task_field | omo_audit,ci_gate |
| `CR-L3-COCKPIT-ENTRY` | cockpit 唯一人类 CLI 入口 | ssot_pointer | omo_audit,ci_gate |
| `CR-X4-DOC-SSOT` | 文档 SSOT (markdown 禁硬编码项目元数据, 引用 project-registry) | ssot_pointer | ci_gate |
| `CR-L2-SURFACES-INTEGRITY` | governance surfaces 面定义完整 (state/kernel/ingress plane) | ssot_pointer | omo_audit,ci_gate |
| `CR-L0-PROTOCOLS-SSOT` | protocols 注册表 SSOT (端口/vault/x-axis 禁硬编码) | ssot_pointer | mof_validate,ci_gate |
| `CR-L0-MATRIX-PORT-CONSISTENCY` | matrix.yaml port 与 port-registry.yaml 一致性 | ssot_lint | ci_gate,gac_local_gate |
| `CR-L0-SSOT-PATH-NORM` | SSOT 路径与 broker 写入路径一致 | ssot_lint | ci_gate,radar_cron |
| `CR-X4-MOF-CAPABILITIES-DRIFT` | ? | consistency_drift | ci_gate |
| `CR-X4-DOC-CLAIMS` | ? | consistency_drift | ci_gate |
| `CR-M4-MCPTOOL-INTEGRITY` | MCPTOOL 数据完整性守门 | consistency_drift | ci_gate,gac_local_gate |
| `CR-CROSS-REPO-CONSISTENT` | 跨仓 BOS URI / port-registry 一致性 (hard, P77 Phase 3 治本后) | consistency_drift | radar_cron,omo_audit,ci_gate,gac_local_gate |
| `CR-COMMIT-ASSIST-E2E` | commit-assist E2E 测试 (19/19, P77-6-1 e2e-test-for-advisory-tool) | consistency_drift | ci_gate,gac_local_gate |
| `CR-P77-3-2-PREFIX-PATTERN` | URI 前缀模式 | consistency_drift | ci_gate,omo_audit |
| `CR-RUFF-SCOPE-STABLE` | Ruff Scope 稳定 | schema_integrity | ci_gate |
| `CR-L0-CONSTRAINTS-SSOT` | L0 约束集 SSOT (GaC 索引) | legacy_index | omo_audit,ci_gate,mof_validate |
| `CR-X4-CONSISTENCY-SSOT` | X4 一致性规则 SSOT (GaC 索引) | legacy_index | mof_validate,omo_audit,ci_gate |
| `CR-X4-MCPTOOL-IMPL-DRIFT` | ? | consistency_drift | mof_validate,ci_gate |
| `CR-X4-SUBMODULE-POINTER-INTEGRITY` | 子模块指针完整性 | hygiene_case | ci_gate |
| `CR-X4-MESH-EXECUTOR-RELIABILITY` | Mesh executor 可靠性 | hygiene_case | ci_gate |
| `CR-X4-MEMORY-OS-SURFACE-INTEGRITY` | Memory-OS surface 一致性 | hygiene_case | ci_gate |
| `CR-X4-SWEEP-TOOL-INTEGRITY` | Sweep 工具完整性 | hygiene_case | ci_gate |
| `CR-X4-MESH-ROUTING-CONSISTENCY` | Mesh 路由一致性 | mesh_routing | ci_gate |
| `CR-SWEEP-INDEX-AUTO` | Sweep 历史索引自动维护 (C5, ADR-0373) | consistency_drift | sweep_index_cli,ci_gate,gac_local_gate |
| `CR-L4-DOCUMENTS-MIGRATION-COVERAGE` | Documents 内容面迁移覆盖 | registry_integrity | ci_gate |
| `CR-RESIDENT-MOF-SYNC-01` | resident 角色双份对齐 | drift_audit | ci_gate,gac_local_gate,mof_validate |
| `CR-AGE-REPLAY-01` | AGE-v2 Cell 回放框架完整性 | ssot_lint | ci_gate,gac_local_gate |
| `CR-GIT-STAGE-SUBMODULE-PIN` | 子模块指针暂存纪律 | audit_chain | gac_local_gate,hook_pre_edit |
| `CR-HARNESS-STRUCTURE` | Harness 结构完整性 (章节 + 维度 + 实现率) | schema_integrity | gac_local_gate,ci_gate |
| `CR-HARNESS-MOF-INTEGRATION` | Harness MOF 集成 (S 槽位 + MOF 约束) | mof_stage_gate | gac_local_gate,ci_gate,hook_pre_edit |
| `CR-GAC-TIMEOUT-AUDIT` | 治理脚本无界网络调用审计 | consistency_drift | ci_gate |
| `CR-CHANGE-LANE-RANGE` | 变更 lane 隔离 (per-commit) | consistency_drift | ci_gate,hook_pre_edit |

## 🟡 灰线 (12 条 — warn/审计, 不阻塞 merge)

### X1 (8)

- `CR-P76-6-5-LLM-DEFERRAL`: LLM commit 推迟 (hygiene_case)
- `CR-P77-2-1-PRINCIPLE-FORMALIZATION`: 原则形式化 (audit_chain)
- `CR-P77-2-2-CATALOG-SSOT`: 原则 catalog SSOT (audit_chain)
- `CR-P79-3-FOUNDRY-DECK`: 治理轴 Foundry Deck (audit_chain)
- `CR-GITLINK-BUMP-SQUASH-MAIN`: 子模块指针 bump 必须锚定子仓 origin/main (audit_chain)
- `CR-EVIDENCE-SHA-FRESHNESS`: completion_evidence 锚新鲜度 (freshness)
- `CR-HARNESS-OPERATIONS`: Harness 运营 (Probe + 价值循环) (audit_chain)
- `CR-HARNESS-GOVERNANCE`: Harness 治理 (已知债 + OMO 同步 + 防腐) (audit_chain)

### X2 (3)

- `CR-P77-6-3-GATEWAY-STATUS-DOC`: Gateway 状态文档化 (schema_integrity)
- `CR-X2-EVIDENCE-FRESHNESS`: 证据新鲜度检查 (freshness)
- `CR-X2-GOVERNANCE-TREND`: 治理指标趋势检查 (freshness)

### X4 (1)

- `CR-BIN-RETIREMENT-CHECKLIST`: bin 脚本退役六层登记面 (registry_integrity)

## 📎 链红线 (`redlines.yaml::enforced_red_lines` — 非 GaC required 规则)

> 与上表 GaC 规则同源 digest，避免 agent 只读本文件时看不见愿景→复盘硬门。

| ID | severity | executor |
|----|----------|----------|
| `governance-ratio-40pct` | highest | `bin/gac/check-governance-ratio.py` |
| `work-landed` | violation | `bin/gac/check-work-landed.py` |
| `severity-decl-exec` | violation | `bin/gac/check-severity-registry.py` |
| `redline-coverage` | warn | `bin/gac/check-redline-coverage.py` |
| `workorder-schema` | warn | `bin/gac/check-workorder-schema.py` |
| `scenario-track-purity` | violation | `bin/gac/check-dual-track-purity.py` |
| `silently-lost-zero` | violation | `bin/gac/check-silent-loss.py` |
| `adversarial-effectiveness` | warn | `bin/gac/check-adversarial-effectiveness.py` |
| `vision-to-retro-chain` | violation | `bin/plan/chain-bind-check.py` |
