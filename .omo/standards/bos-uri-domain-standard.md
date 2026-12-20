---
schema: md/v1
status: draft
lifecycle: contract
owner: governance-team
last-reviewed: 2026-10-29
type: ssot
review-state: reconciled
metadata-migrated-at: 2026-07-31
reconciled-at: 2026-10-29
---


# BOS URI Domain Standard (5 域锁定 + 命名规范)

> SSOT: `projects/agora/etc/bos-services.yaml` 是运行时注册表.
> 本标准定义 5 域职责边界 + kind 标签 + 跨仓 rename 流程.
> 决策: ADR 待登记 (BOS-URI-DOMAIN-NORM).

## 5 域职责 (eCOS v6 锁定)

| Domain | 前缀 | 职责 | 边界 |
|--------|------|------|------|
| `memory` | `bos://memory/` | 知识与事实源 (摄取/存储/检索) | 摄取连接器, RAG 检索, 知识图谱 |
| `governance` | `bos://governance/` | 治理与律法 (任务/审计/状态) | OMO 状态, metaos 决策, agent-workflow |
| `analysis` | `bos://analysis/` | 认知与推演 (研究/推导/代码分析) | 深度研究, 本体推导, 代码智能 |
| `persona` | `bos://persona/` | 人格与心智 | runtime agent, 个人知识桥接 |
| `capability` | `bos://capability/` | 能力与生态 (工具/执行) | LLM 网关, 算力网格, 第三方工具 |

扩展域 (`meta` / `omo` / `swarm` / `system` / `toolbox`) 走 `kind: bridge | facet` 标签,
不与 5 主域混淆.

> **2026-10-29 对账注记**：本节「扩展域」清单此前只列了 5 个名字，实际注册表
> （`projects/agora/etc/bos-services.yaml`，325 条）里除 5 主域外还有 18 个扩展前缀，
> 已在下方「扩展域实测清单」补齐。同时实测发现：**注册表 service 条目目前没有
> `kind` 字段**（schema 为 `uri/domain/package/action/transport/module_path/func_name/
> description/status`）—— 即「kind 标签」一节是标准先行、实现未跟。补 `kind` 进
> schema 是待办，不是已完成事实；本节如实标注，不把设计当现状抄。

### 扩展域实测清单 (2026-10-29 从注册表导出)

按 `bos-services.yaml` 的 `domain` 字段统计（仅列 5 主域之外的扩展前缀）：

| 前缀 | 条数 | 归属注记 |
|------|------|----------|
| `agent-cell` | 20 | 代理单元运行时，扩展域 |
| `compute` | 16 | 本地/边缘 LLM 推理（见下方正式登记） |
| `system` | 14 | 协议/系统面，facet |
| `ecos` | 10 | L0 协议生态，bridge |
| `cockpit` | 9 | 入口面，facet |
| `harness` | 9 | 执行框架面，facet |
| `resident` | 8 | 常驻代理，bridge |
| `agora` | 6 | 总线本体，facet |
| `omo` | 4 | 治理内核面，facet |
| `documents` | 4 | 文档摄取面，bridge |
| `gbrain` | 2 | 知识工程子项目 (Postgres RAG)，facet —— 路由表 `BOSROUTE-GBRAIN-MEMORY.yaml` / `BOSROUTE-MEMORY-GBRAIN.yaml` 在 `projects/ecos` 子模块内, CI 干净检出读不到, 故在此登记 |
| `bcos` | 3 | 演化引擎，facet |
| `perception` | 3 | 感知摄取，bridge |
| `runtime` | 2 | 运行态面，facet |
| `l4-kernel` | 1 | L4 内核面，facet |
| `meta` | 1 | 元面，facet |
| `swarm` | 1 | 群体面，facet |
| `forge` | 1 | 锻造/工具面，facet |
| `fabric` | 1 | 织网面，facet |
| `kairon` | 1 | 知识库服务面，bridge |
| `personal` | 1 | 个人面，facet |
| `shareddisk` | 1 | 共享盘，facet |
| `vault` | 1 | 保险库面，facet |

> 以上归属是按命名与消费方推断的**建议归类**，尚未逐条核 `kind`（因 schema 里还没有
> `kind` 字段）。补 `kind` 到 schema 后应以注册表值为准回填本表。

### 扩展域登记: compute (本地/边缘 LLM 推理)

`bos://compute/` 为扩展域 (走 `kind: bridge`), 不与 5 主域混淆:

| 字段 | 值 |
|------|-----|
| Domain | `bos://compute/` |
| Purpose | 本地/边缘 LLM 推理路由 (AetherForge + omlxc) |
| Canonical service path | `bos://compute/aetherforge/infer` |
| Governance | AGENTS.md §1: 所有本地/边缘 LLM 推理 MUST 经 **AetherForge + omlxc (`bos://compute/aetherforge/infer`)** 路由 |
| Status | registered |
| kind | `bridge` (跨域/单点入口, 扩展域内) |

## kind 标签 (schema v2 引入, 2026-07-02)

每个 service 必须带 `kind` 字段:

- `kind: service` — 正常服务 (默认, 5 主域内)
- `kind: bridge` — 桥接器 (跨域/单点入口, 扩展域内)
- `kind: facet` — 协议面 (meta/swarm/system, 协议/资源类, 非业务能力)

## 跨域越界检查 (已知违规, 待跨仓 rename)

以下 URI 域归属不匹配, 需多仓协调 rename (P2-2 计划)。**2026-10-29 复核**：
`brain/events` 已清零（迁往 `memory/events`， Resolved ✓）；`persona/health-profile`
从 4 条增至 5 条（新增速度快于迁移）；其余未动。

| 当前 URI | 越界 | 建议新 URI | 影响 | 2026-10-29 状态 |
|----------|------|------------|------|------------------|
| `bos://analysis/iris/*` (6 条) | iris 是摄取连接器, 应在 memory | `bos://memory/iris/*` | 45 处引用 (含 agora consumers + tests) | 未迁（memory/iris 已出现 1 条，迁移进行中） |
| `bos://ecos/workflow/*` (8 条) | workflow 不属 L0 协议, 应在 system | `bos://system/workflow/*` | 86 处引用 (含 agora + metaos consumers) | 未迁（system/workflow 仍 0 条） |
| `bos://persona/health-profile/*` (**5** 条，2026-09 为 4) | health-profile 是 L4 域元数据, 不属人格 | `bos://capability/health-profile/*` | 27 处引用 (含 omo consumers) | 未迁，且新增 1 条 |
| `bos://brain/events/card_updated` (~~1~~ **0** 条) | `brain` 非 5 主域, 应在 memory 域 | `bos://memory/events/card_updated` | cockpit api_knowledge.py + knowledge_indexer.py (ADR-0294, PR #740) | **Resolved ✓**（2026-10-29 复核 0 条残留） |


### Rename 流程 (跨仓破坏性变更)

1. **Phase 1 (本标准发布)**: 把 `kind:` 标签和 `deprecated_uri:` 字段加进 `bos-services.yaml` schema
2. **Phase 2 (agora PR)**: 改 `bos-services.yaml` 加新 URI + `deprecated_uri:` 旧 URI redirect 钩子
3. **Phase 3 (consumer PR)**: agora/metaos/omo 各 submodule 起 PR 切到新 URI
4. **Phase 4 (主仓 bump)**: 根仓 bump submodule 指针, 验证 gac-local-gate + tests
5. **Phase 5 (gc)**: radar_cron 跑 gac-gc 确认 0 consumer 引用旧 URI 后, 删除 deprecated 字段

## 遗留域 (legacy — 只允许出现在历史文档/旧名引用中, 禁止用于新 URI)

这些域名仍出现在仓内文档或代码旧名里, `bin/gac/check-mcp-bos-uri-completeness.py` 以本节为合法来源
(2026-09-28 前它把 `bos-pending-registrations.yaml` 当域白名单, 待登记清单因此无法清理)。
新增 URI 一律用上文的主域/扩展域; 本节只减不增。

**代码旧名** — agora 解析器 `_LEGACY_BOS_URI_ALIASES` 把旧名映射到规范名, 新代码应直接写规范名:

| 旧域 | 规范名 (示例) |
|------|---------------|
| `bos://brain/` | `bos://memory/events/card_updated` |
| `bos://voice/` | `bos://perception/voice-memo/ingest` |
| `bos://scene/` | `bos://perception/scene/anchor` |
| `bos://im/` | `bos://system/im-session/triage` |
| `bos://inbox/` | `bos://documents/inbox-mail/draft` |
| `bos://execution/` | `bos://system/runtime/workers/status` |

**非服务命名空间** — 注册表里用作事件/连接标识, 不对应 BOS 服务:
`bos://observability/` (observability-events.yaml 事件名), `bos://knowledge/` (external-connection-fabric.yaml 连接标识)。

**历史规划/设想** — ADR、复盘、设计稿里出现过但未落地的域:
`bos://asset/`, `bos://bus/`, `bos://connectors/`, `bos://decision/`, `bos://gateway/`, `bos://graph/`,
`bos://ingress/`, `bos://mail/`, `bos://metaos/`, `bos://mof/`, `bos://ontology/`, `bos://ops/`,
`bos://product/`, `bos://service/`, `bos://shadow/`, `bos://spine/`, `bos://tool/`, `bos://work/`。

## 5 域守护规则 (CR-L0-BOS-DOMAIN-NORM, 计划)

`executor: [ci_gate]`, `check_type: bos_resolve`, 守:

- 5 主域边界 (memory/governance/analysis/persona/capability) 不混用
- 扩展域 URI 必须带 `kind: bridge | facet`
- 跨域越界需在 standards 文档先登记 (如本文件), 不能直接 commit

## 反模式

- ❌ 在 5 主域内放协议/桥接器 (走 `kind: bridge` + 扩展域)
- ❌ 改 BOS URI 不更新 standards 文档
- ❌ 消费者硬编码 URI 字符串 (应走 `bos_resolver` 查询)
