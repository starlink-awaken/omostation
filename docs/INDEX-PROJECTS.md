---
status: active
lifecycle: generated
owner: governance-team
last-reviewed: 2026-12-18
---

# INDEX-PROJECTS.md — 项目索引

> **维护规则**
> - owner: governance-team
> - trigger: 新项目加入 / 项目归档 / 层级变更
> - method: 脚本生成 (bin/ssot/gen-projects-index.py)
> - validation: 与 project-registry.yaml 项目数一致
> - status: active
> - created_at: 2026-07-14
> - generated_at: 2026-12-18T06:31:55.680227+00:00

---

## 按层分类

| 层 | 项目 | 栈 | 入口文档 |
|----|------|-----|---------|
| I0 | agora | Python (uv, pytest) | 各项目 `AGENTS.md` |
| L0 | ecos | Python (uv, pytest) | 各项目 `AGENTS.md` |
| L1 | omlxc, runtime, spine, surface | Python (>=3.13) + Python (uv, pytest) + Python (uv, pytest, Textual) + Rust | 各项目 `AGENTS.md` |
| L1-L3 | toolbox | Multi (TypeScript MCP / JS Skills / Python CLI / Pipeline) | 各项目 `AGENTS.md` |
| L2 | domain-cartridges, family-hub, knowledge, metaos, omo | ? + Python (FastMCP) + Python (stdlib only) + Python (uv, pytest) | 各项目 `AGENTS.md` |
| L3 | cockpit, cockpit-ui | Python (uv, pytest) + TypeScript (Vite, React) | 各项目 `AGENTS.md` |
| L4 | l4-kernel | Python (uv, pytest) | 各项目 `AGENTS.md` |
| M0 | model-driven | Python (uv, pytest) | 各项目 `AGENTS.md` |
| X | aetherforge, bus-foundation, magpie-fleet, observability | Docker + Python (stdlib-first, pytest) + Python (uv, pytest) | 各项目 `AGENTS.md` |

---

## 按栈分类

| 栈 | 项目 |
|----|------|
| ? | knowledge |
| Docker | observability |
| Multi (TypeScript MCP / JS Skills / Python CLI / Pipeline) | toolbox |
| Python (>=3.13) | spine |
| Python (FastMCP) | family-hub |
| Python (stdlib only) | domain-cartridges |
| Python (stdlib-first, pytest) | magpie-fleet |
| Python (uv, pytest) | aetherforge, agora, bus-foundation, cockpit, ecos, l4-kernel, metaos, model-driven, omo, runtime |
| Python (uv, pytest, Textual) | omlxc |
| Rust | surface |
| TypeScript (Vite, React) | cockpit-ui |

---

## 项目清单

### Python (uv) 项目

| 项目 | 层 | 角色 | AGENTS.md |
|------|----|------|-----------|
| aetherforge | X | LLM 推理网关 · AetherForge (本地/边缘 LLM 推理) | ✅ |
| agora | I0 | MCP Hub · BOS URI 路由 | ✅ |
| bus-foundation | X | Omni-Bus (Data/Event/Control) | ✅ |
| cockpit | L3 | 统一入口 (CLI + MCP + Web) | ✅ |
| domain-cartridges | L2 | 领域场景卡内容包 · research 精读 pipeline (sources/filter/synthesis/pipeline) (BET-Y2Q4-T7-01) | ✅ |
| ecos | L0 | SSB 签名链 + MOF 元模型 + L0 约束 | ✅ |
| family-hub | L2 | 家庭数字枢纽 | ✅ |
| l4-kernel | L4 | 自我层管理面 · 域统一注册 · KEMS | ✅ |
| magpie-fleet | X | Magpie multi-host deployment metadata, secret-free preflight, and rollback-aware local planning; does not own Magpie or OMLXC runtime state. | ✅ |
| metaos | L2 | 编排引擎 · 决策门控/免疫/路由 | ✅ |
| model-driven | M0 | 生命周期横切框架 · M3→M2→M1 桥接 | ✅ |
| omlxc | L1 | 本地算力运行时 · omlxcd 守护进程、物理放置与算力驾驶舱 | ✅ |
| omo | L2 | 治理中枢 · Agent OS 内核 | ✅ |
| runtime | L1 | 运行时 · Matrix/Scheduler/KEI 沙箱 | ✅ |
| spine | L1 | LECP 邮件/日历信号入口管道 — 解析原始邮件与日历事件, 经 LECP 分诊引擎写入系统信号流 (BET-Y2Q1-T2-06) | ✅ |
| toolbox | L1-L3 | 本地服务入口 — L1 寻址 / L2 分区 / L3 实例 (MCP×4 / Skill×4 / CLI×1 / Pipeline×2) | ✅ |

### TypeScript (bun) 项目

| 项目 | 层 | 角色 | AGENTS.md |
|------|----|------|-----------|
| cockpit-ui | L3 | Web 控制台 UI (作为 cockpit 前端表现层挂载至/) | ✅ |

### Docker 项目

| 项目 | 层 | 角色 | AGENTS.md |
|------|----|------|-----------|
| observability | X | Langfuse 可观测性 | ✅ |

---

## 归档项目参考

| 项目 | 合并到 | 说明 |
|------|--------|------|
| compute-mesh | aetherforge/packages/mesh |  |
| swarm-engine | aetherforge/packages/swarm |  |
| hermes-console | cockpit-ui |  |
| agora-dashboard | cockpit HTTP :8090 |  |

---

## 说明

> 数据来源: `docs/project-registry.yaml` + 扫描 `projects/*/` 目录
> 
> 本索引文件只包含指针，不持有任何硬编码数值（数值以 `project-registry.yaml` 为准）
> 
> 完整的项目元数据请见: `docs/project-registry.yaml`
