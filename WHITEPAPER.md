---
schema: md/v1
type: ssot
owner: governance-team
lifecycle: entry
status: active
last_updated: 2026-12-17
last-reviewed: 2026-12-17
---

# omostation · eCOS v6 体系白皮书

> 本文件是 omostation 体系的**叙事入口**：说明体系是什么、由什么组成、如何架构、如何治理、如何运行。
> 它不复制权威事实：所有计数、状态、清单、契约一律指向 SSOT 文件（见 §10）。
>
> 阅读顺序建议：§1 定位 → §3 架构 → §5 治理 → §8 仓库清单 → §10 SSOT 地图。

---

## 1. 定位

**omostation** 是 **eCOS v6** 的根工作区：一个多项目、多语言、多层次的单体仓库（monorepo），把**知识工程**、**Agent 治理**、**BOS 服务路由**、**运行时编排**与**个人/工作知识操作**整合在同一套架构契约下。

它解决的核心问题是：当 Agent、服务、知识库与治理流程同时增长时，如何避免出现「第二个操作系统」——即避免入口、路由、状态与门禁各自为政。体系用一条稳定的依赖方向和多条被门禁保护的不变量来约束这件事（§3）。

一句话概括体系的组织方式：

> **入口只有一个（cockpit），路由只有一张网（agora/BOS），状态只有一套（.omo + OMO），门禁只有一套（GaC）。**

---

## 2. 体系全景

### 2.1 分层：5+4+1+1

| 层 | 名称 | 代表项目 | 职责 |
|---|---|---|---|
| **L0** | Protocol | `ecos` | SSB 签名链、MOF 元模型、L0 约束 |
| **L1** | Runtime | `runtime`、`omlxc`、`surface`、`spine` | Matrix/Scheduler/KEI 沙箱、本地算力运行时、边缘具身协议、LECP 信号入口 |
| **L2** | Engine | `kairon`（含 `gbrain`）、`omo`、`metaos`、`family-hub`、`domain-cartridges` | 知识引擎、治理内核、编排引擎、知识存储、领域场景卡 |
| **L3** | Entry | `cockpit`、`cockpit-ui` | 统一 CLI / MCP / Web 入口与控制台 |
| **L4** | Self | `l4-kernel` | 自我层管理面、域统一注册、KEMS |
| **I0** | Weave | `agora` | MCP Hub、`bos://` URI 路由网格 |
| **M0** | Crosscut | `model-driven` | 生命周期横切框架（M3→M2→M1 桥接） |
| **X** | Extension | `aetherforge`、`bus-foundation`、`observability` | 推理网关、Omni-Bus、可观测性 |

> 层级名称与项目归属由 [`docs/project-registry.yaml`](docs/project-registry.yaml) 拥有，机器可读索引见 [`docs/generated/project-layer-index.md`](docs/generated/project-layer-index.md)。

### 2.2 规模形态

- 主仓 + **16 个 git 子模块**，加独立维护的关联仓，合计 **24 个仓库**（清单见 §8）。
- 主仓为**只读工作区**：所有变更从隔离 worktree 发起（§7）。
- 主仓 `.git` 经历史重写压缩至约 170MB（2026-12-17），历史中的虚拟环境、依赖缓存、二进制归档与运行日志已剔除。

---

## 3. 架构契约

完整契约见 [`ARCHITECTURE.md`](ARCHITECTURE.md)；本节只给稳定骨架。

### 3.1 依赖方向（唯一）

```text
entry surfaces -> routing mesh -> engines/runtime/protocol -> governed state and evidence
```

外部资源沿同一方向进入：

```text
external descriptor -> sandbox/admission -> Agora route -> Workflow Mesh execution
                    -> OMO evidence -> Kairon/KOS/gbrain derived memory
```

工作流执行只有**一个控制面事实源**：

```text
admission -> StepDispatched -> worker ACK/lease -> timeout/reclaim -> evidence/verification
                         \-> OMO append-only events and projections
```

> 纪律：Worker 的 YAML 派发工件、运行日志与交接说明都是**派生运行材料**，可以解释或恢复一次执行，但**不能**在没有对应 OMO 事件的情况下推进 WorkflowRun 状态。

### 3.2 入口架构

| 受众 | 入口 | 契约 |
|---|---|---|
| 人类 | `cockpit` CLI / Web | 唯一面向人的入口面 |
| AI Agent | `agora` MCP（`bos://` URI） | 跨层调用一律走网格 |
| 治理自动化 | `omo` CLI / MCP broker | 受治理的状态变更必须留痕 |
| Web/API | cockpit 挂载的 HTTP 面 | 公共 Web 入口收敛在 L3 |
| 知识写入 | `cockpit /api/knowledge/put` → EventBus → `KnowledgeIndexer` | L3 网络优先解析 + 写后事件广播 |
| 记忆读写 | `bos://memory/mos/*`（ADR-0372） | Memory OS 控制面 |

**不允许**在更新对应 registry / 边界文档 / 治理门禁之前引入新的一级入口。

### 3.3 BOS URI 域

| 域 | 前缀 | 角色 |
|---|---|---|
| Memory | `bos://memory/` | 知识、事实、检索、存储；控制面 `bos://memory/mos/*` |
| Governance | `bos://governance/` | OMO、策略、任务/债务/审计流 |
| Analysis | `bos://analysis/` | 研究、本体推导、代码分析 |
| Persona | `bos://persona/` | 人格与个人知识桥 |
| Capability | `bos://capability/` | 工具、运行时能力、执行面 |

服务清单的机器可读地图：[`projects/agora/etc/bos-services.yaml`](projects/agora/etc/bos-services.yaml)（按发布锁 materialize 后可读）。文档**不复制**服务计数与路由清单。

### 3.4 信息.flow 角色与「道法术器 / 脊面运行模式」

感知、认知、脊、结果四类信息流角色，以及 AGE-v2 / resident / BCOS 如何作为**后端、投影仪或仪表**嵌套（而不是第二个操作系统），由两份专门文档拥有：

- [`docs/architecture/os-operating-pattern-v1.md`](docs/architecture/os-operating-pattern-v1.md) —— 脊面运行模式（SFOP）
- [`docs/architecture/dao-fa-shu-qi.md`](docs/architecture/dao-fa-shu-qi.md) —— 道法术器（对 MOF M3–M0 的读法，不是第五个本体）

本地门禁 `sfop-slots` 检查槽位硬约束。**不要**再写第三种运行时叙事。

### 3.5 端口与传输

- 权威端口注册表：[`protocols/port-registry.yaml`](protocols/port-registry.yaml)（I0 SSOT）；L0 镜像在 `projects/ecos/port-registry.yaml`。
- 每个端口必须登记 `name` / `transport`（stdio|http|sse|udp）/ `status`（active|deprecated|reserved）。
- 端口一律通过 `{SERVICE}_PORT` 环境变量引用，不写字面量。
- 废弃端口（8765/9090）保留条目用于历史解析，状态为 `deprecated`。

---

## 4. 核心流水线

### 4.1 单操作者的脊值流水线（ADR-0439）

```text
入口信号 → 分诊 → 主权草拟生成 → Cockpit 复核与 HITL 签署 → Diff 抽取 → 闲时 LoRA 自适应
```

- 路由：`bos://cockpit/spine/sign`、`bos://cockpit/spine/distill`、`bos://cockpit/spine/replay`
- Persona LoRA 适配器在闲时算力节点训练，动态挂载到主权模型（`bos://compute/aetherforge/infer`）。

### 4.2 外部连接织物（External Connection Fabric）

外部知识、数据、资源、方法、工具、模型与通道共用**一个描述符与生命周期契约**。它是横切能力，不是新的顶层项目：

| 职责 | 归属 |
|---|---|
| 描述符与协议契约 | ECOS |
| 场景绑定准入、审批与证据 | OMO |
| 发现与能力路由 | Agora |
| 知识源适配器 | Kairon / Iris |
| 方法编译与评估 | Kairon / Sophia |
| 执行、交付回执与恢复 | Runtime / Workflow Mesh |
| 模型、凭证、配额与成本 | AetherForge |
| 人的连接目录与可见性 | Cockpit |

契约文件：[`.omo/_truth/registry/external-connection-fabric.yaml`](.omo/_truth/registry/external-connection-fabric.yaml)。

**红线**：凭证只被引用、不写入描述符；不可用或过期的资源必须保持可见为不可用，不得投影成成功的运行态。

### 4.3 五条端到端流

```text
user/agent → cockpit|agora → bos:// route → target service → audited response / state transition
external/local source → kairon ingestion/schema/search → gbrain|local substrate → retrieval
intent|pitch → c2g|OMO broker → task/debt/audit registry → validation → evidence
service definition → runtime scheduler/matrix/sandbox → health observation → governance alert|recovery
external resource → descriptor → scene-bound admission → capability route → receipt/evidence → derived memory
```

---

## 5. 治理体系

### 5.1 三个治理平面

```text
.omo/          → 状态平面：目标、状态、证据、任务、审计
projects/omo/  → 内核平面：schema、broker、审计/lint/sync 逻辑（含 c2g 内包）
projects/ecos/ → 协议平面：MOF 与 L0 约束
```

规则要点：

1. `.omo/` 是数据与证据，**不是**新增长期执行逻辑的地方。
2. 状态变更走 OMO CLI/MCP、c2g ingress 或注册 broker。
3. 新的治理面必须同时具备运行时行为、registry 条目与验证门禁——**只有文档不算实现**。
4. 外部能力必须先发描述符、绑定场景、给出健康证据与可逆生命周期，才可激活。
5. Worker 执行必须有 durable dispatch context、ACK/lease 证据与显式回收路径；生成了 packet 不等于完成证据。
6. 直接写 `.omo/` 或 `spaces/` 属违规，必须走批准的审计路径。

### 5.2 GaC 门禁

- 规则清单 SSOT：[`.omo/_truth/registry/governance-checks.yaml`](.omo/_truth/registry/governance-checks.yaml)
- 本地全量门禁：`make gac-local-gate`（strict）；CI 对应 `gac-gate` 工作流。
- 门禁覆盖：身份/边界、派生文档漂移、SSOT 一致性、脚本注册表、端口硬编码、证据新鲜度、lane/提交面等。
- 生成物：`docs/generated/agent-gac-rules.md`（由 export 脚本产出，不手改）。

### 5.3 决策与证据

- **ADR** 索引：[`.omo/_knowledge/decisions/INDEX.md`](.omo/_knowledge/decisions/INDEX.md)
- **BET/ledger**：见主仓计划账本（`docs/plans/`）与 `bin/plan/bet-ledger.py`。
- **证据纪律**：结论必须可追溯；无法复算的条目登记为 UNKNOWN，不猜、不补。

---

## 6. 运行态

- **状态物化**：`.omo/state/system.yaml` 是未入库的生成文件；在干净检出上用 `python3 bin/gac/materialize-system-state.py` 物化。
- **定时平面**：cron 注册表与解释器可执行性有专门门禁；周期任务经 `~/.local/bin/schedulers/` 执行并留痕。
- **Agent 工作流**：`bin/agent-workflow.py` 统一入口（bootstrap → start → claim → verify → closeout）。
- **BOS**：声明式服务经 `bos-services.yaml` 注册；运行态发现走 `external.resources` 入口组。

---

## 7. 工程约定

| 约定 | 内容 |
|---|---|
| 工作区隔离 | 主工作区只读；每次变更从 `bin/gac/gac-worktree.sh claim` 起的隔离 worktree 发起 |
| 提交分道 | 每个 commit 只落一个 lane；跨 lane 分批提交（`bin/change-lane-check.py`） |
| 子模块指针 | 走 `bin/ssot/submodule-pointer-transaction.sh`，校验 fast-forward 与可达性 |
| CI | 每仓 CI 必须真实执行测试（不允许用 `\|\| true` 掩盖失败）；主仓另设级联拓扑测试 |
| 文档 SSOT | 不硬编码当前状态值（健康数值、计数、端口）；一律指向 SSOT |
| 变更留痕 | 过程文档标注生成命令、范围与时间戳 |

### 7.1 脱敏策略（对外发布）

仓库按公开开源标准维护，发布面遵守：

- 真名/账号/绝对本机路径不以字面量出现（历史上出现的，已在历史重写中剔除）。
- 路径类一律用 `~` 或环境变量表达。
- 凭证只引用、不入库；发现明文密钥按泄漏处理并轮换。
- 验证方式：对跟踪文件做 raw 与 Unicode 转义两种形式的扫描（仅 raw 会漏掉 `\uXXXX` 形式）。

---

## 8. 仓库清单与职责

> 下表为叙事性职责摘要；层归属、状态与计数的权威来源是 [`docs/project-registry.yaml`](docs/project-registry.yaml)。

### 8.1 主仓

| 仓库 | 职责 |
|---|---|
| `omostation` | 根工作区：架构契约、治理状态、路由注册表、横切工具与工作区规则 |

### 8.2 协议与运行时（L0 / L1）

| 仓库 | 职责 |
|---|---|
| `omostation-ecos` | SSB 签名链、MOF 元模型、L0 约束 |
| `omostation-runtime` | Matrix / Scheduler / KEI 沙箱 |
| `omostation-omlxc` | 本地算力运行时（守护进程、物理放置、算力驾驶舱） |
| `omostation-bus-foundation` | Omni-Bus（Data / Event / Control） |

### 8.3 引擎与知识（L2）

| 仓库 | 职责 |
|---|---|
| `kairon` | 知识引擎 monorepo（含 KOS、Minerva、Eidos、Sophia 等包） |
| `omostation-gbrain` | Postgres 知识库 / RAG（第三方 fork 演进而来） |
| `omostation-omo` | 治理内核：Phase/Task/Debt/Audit 生命周期 |
| `omostation-metaos` | 编排引擎：决策门控、免疫、路由 |
| `omostation-family-hub` | 家庭数字枢纽 |
| `omostation-model-driven` | 生命周期横切框架（M0） |

### 8.4 入口（L3）

| 仓库 | 职责 |
|---|---|
| `omostation-cockpit` | 统一入口：CLI + MCP + Web |
| `omostation-cockpit-ui` | Web 控制台前端 |

### 8.5 自我层与横切（L4 / I0 / X）

| 仓库 | 职责 |
|---|---|
| `omostation-l4-kernel` | 自我层管理面、域统一注册、KEMS |
| `omostation-agora` | MCP Hub 与 `bos://` 路由网格 |
| `omostation-aetherforge` | LLM 推理网关（本地/边缘） |
| `omostation-observability` | Langfuse 可观测性 |

### 8.6 独立维护的关联仓

`zhixing-dashboard`（本地只读驾驶舱）、`omostation-scripts`、`omo-debt`（债务评分 CLI）、`omostation-compute-mesh`、`omostation-llm-gateway`、`omostation-c2g`、`omostation-swarm-engine`、`omostation-aetherforge-swarm-ext`、`omostation-hermes-console` 等。

---

## 9. 现状与度量

**纪律**：本节不写死任何当前数值。需要当前读数时，读以下 SSOT：

| 想知道 | 读 |
|---|---|
| 阶段 / 健康 / 活跃任务 | `.omo/state/system.yaml`（需物化） |
| 项目元数据与计数 | [`docs/project-registry.yaml`](docs/project-registry.yaml) |
| 能力域与能力项 | [`docs/FUNCTIONAL-CAPABILITY-MAP.md`](docs/FUNCTIONAL-CAPABILITY-MAP.md) |
| BOS 服务与路由 | [`projects/agora/etc/bos-services.yaml`](projects/agora/etc/bos-services.yaml)（按发布锁 materialize 后可读） |
| 端口 | [`protocols/port-registry.yaml`](protocols/port-registry.yaml) |
| 治理规则 | [`.omo/_truth/registry/governance-checks.yaml`](.omo/_truth/registry/governance-checks.yaml) |
| 决策 | [`.omo/_knowledge/decisions/INDEX.md`](.omo/_knowledge/decisions/INDEX.md) |

**工程健康度**（结构性事实，非快照）：

- 24 个仓库均具备开源标准件（LICENSE / README / CONTRIBUTING / SECURITY / CODE_OF_CONDUCT / CHANGELOG / MAINTAINERS / GOVERNANCE / SUPPORT / RELEASE / AGENTS / CLAUDE / ARCHITECTURE / Issue & PR 模板 / CODEOWNERS）。
- 各仓 CI 真实执行测试；主仓另有治理门禁、级联拓扑测试与子模块新鲜度门禁。
- 主仓历史经重写压缩，发布面无真名、本机绝对路径、凭证字面量（raw 与 Unicode 转义两种形式均验证为 0）。

---

## 10. SSOT 地图

| 需要 | 文件 |
|---|---|
| 架构契约 | [`ARCHITECTURE.md`](ARCHITECTURE.md) |
| 分层索引 | [`LAYER-INDEX.md`](LAYER-INDEX.md) |
| 项目元数据 | [`docs/project-registry.yaml`](docs/project-registry.yaml) |
| 工作区规则 | [`AGENTS.md`](AGENTS.md) |
| 治理规则 | [`.omo/_truth/registry/governance-checks.yaml`](.omo/_truth/registry/governance-checks.yaml) |
| 架构决策 | [`.omo/_knowledge/decisions/INDEX.md`](.omo/_knowledge/decisions/INDEX.md) |
| 能力地图 | [`docs/FUNCTIONAL-CAPABILITY-MAP.md`](docs/FUNCTIONAL-CAPABILITY-MAP.md) |
| 层契约 | [`docs/layer-contract.yaml`](docs/layer-contract.yaml) |
| 边界文档 | [`spaces/BOUNDARY.md`](spaces/BOUNDARY.md) |

---

## 11. 边界与不做的事

- **不引入第二个操作系统**：resident / BCOS / AGE-v2 只能作为后端、投影仪或仪表嵌套进唯一控制面。
- **不加第三个运行时叙事**：架构叙事只有 `ARCHITECTURE.md`（契约）、`os-operating-pattern-v1`（脊面）、`dao-fa-shu-qi`（道法术器）三份。
- **文档不等于实现**：新治理面必须带运行时行为与门禁。
- **不硬编码状态**：任何易变数值进 SSOT，文档只放指针。

---

## 12. 路线与演进

- 演进以 **ADR** 为单位落地；结构性变化先立契约再动代码。
- 门禁驱动收敛：派生文档漂移、SSOT 不一致、端口硬编码、证据过期等都有对应检查。
- 对外发布面持续按 §7.1 的脱敏策略维护。

> 具体在途工作以 `.omo/state/system.yaml` 与 ADR 索引为准；本文件不提供滚动状态。
