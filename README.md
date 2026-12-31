---
type: ssot
owner: governance-team
last_updated: 2026-12-31
last-reviewed: 2026-12-16
lifecycle: entry
status: active
---

# omostation · eCOS v6

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![CI](https://github.com/starlink-awaken/omostation/actions/workflows/gac-gate.yml/badge.svg)](https://github.com/starlink-awaken/omostation/actions)
[![Contributing](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)
[![Security](https://img.shields.io/badge/security-policy-blue.svg)](SECURITY.md)
[![Python](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/)
[![uv](https://img.shields.io/badge/uv-package%20manager-purple.svg)](https://docs.astral.sh/uv/)

> 知识工程与 AI 操作系统工作区 — 多项目、多语言、多层次。

[English](#english) | [中文](#中文)

---

<a name="english"></a>

## English

### Overview

**omostation** is the root workspace of **eCOS v6**, a polyglot monorepo that integrates knowledge engineering, agent governance, BOS service routing, runtime orchestration, and personal/work knowledge operations.

It is organized as a **5+4+1+1 layered architecture**:

| Layer | Name | Projects | Role |
|-------|------|----------|------|
| **L0** | Protocol | `ecos` | SSB signature chain, MOF metamodel, L0 constraints |
| **L1** | Runtime | `runtime` | Matrix/Scheduler/KEI sandbox |
| **L2** | Engine | `kairon`, `gbrain`, `omo`, `metaos`, `family-hub` | Knowledge engine, governance kernel, knowledge store |
| **L3** | Entry | `cockpit`, `cockpit-ui` | Unified CLI/Web dashboard |
| **L4** | Self | `l4-kernel` | Self-management domain |
| **I0** | Weave | `agora` | MCP Hub, BOS URI routing mesh |
| **M0** | Crosscut | `model-driven` | Lifecycle meta-framework |
| **X** | Extension | `aetherforge`, `bus-foundation`, `observability` | Compute, strategy, bus, observability |

> Architecture contracts: [`ARCHITECTURE.md`](ARCHITECTURE.md)
> Project layer index: [`docs/generated/project-layer-index.md`](docs/generated/project-layer-index.md)
> Layer dependency rules: [`docs/layer-contract.yaml`](docs/layer-contract.yaml)
> Unified entrypoint decision: [`.omo/_knowledge/decisions/0428-single-human-entrypoint-convergence-to-cockpit.md`](.omo/_knowledge/decisions/0428-single-human-entrypoint-convergence-to-cockpit.md)

### Entry Points

| Audience | Entry | Source of Truth |
|----------|-------|-----------------|
| Human CLI/Web | `cockpit` | [`protocols/port-registry.yaml`](protocols/port-registry.yaml) |
| AI Agent | `agora` MCP with `bos://` URIs | [`projects/agora/etc/bos-services.yaml`](projects/agora/etc/bos-services.yaml) (materialize locked sources first) |
| Agent workflow | `bin/agent-workflow.py` | [`.omo/_truth/registry/agent-workflows/`](.omo/_truth/registry/agent-workflows/) |
| Runtime state | `omo state sync` | `.omo/state/system.yaml` (untracked generated file — materialize with `python3 bin/gac/materialize-system-state.py` on a clean checkout) |
| Governance | `omo` CLI/MCP | [`.omo/_truth/registry/governance-checks.yaml`](.omo/_truth/registry/governance-checks.yaml) |

### Quick Start

On a new Linux/macOS machine, install Git, Python 3.13 and uv; TypeScript
projects also require Bun. A root Git clone is not a complete installation:
check the committed `.gitmodules` and actual gitlinks. Detached declarations
need reviewed exact commit pins, not a recursive clone or unreviewed latest branches.

```bash
# Optional alternative: limited governance source bundle (different fresh destination)
# python3 bin/gac/agent-clone.py source-bundle --profile governance \
#   --pins /absolute/review-pins.json --destination /absolute/governance-bundle --json
# Full declared source closure from this root commit's reviewed lock:
python3 scripts/materialize_release_sources.py --lock-preflight
python3 scripts/materialize_release_sources.py --release-lock \
  --destination /absolute/new-bundle
```

When the source bundle is transported as an archive, preflight it **without extraction**
against the expected externally recorded digest and root commit:

```bash
python3 scripts/audit_release_transport.py --archive /absolute/source-bundle.tar.gz \
  --expected-sha256 "$EXPECTED_TRANSPORT_SHA256" --expected-root "$EXPECTED_ROOT_SHA"
```

`ARCHIVE_REVIEWED` is structural transport evidence, not a Git identity or safe extraction
claim. A linked source tree can contain site-bound symbolic links; never follow them or
restore automatically based on the audit. After a separately controlled restoration, use
`verify_release_sources.py` against the reviewed pins before dependency staging.

For transport to an offline machine, prefer the minimal verified local Git object package:

```bash
python3 scripts/source_object_transport.py pack --bundle /absolute/new-bundle \
  --destination /absolute/source-objects.tar.gz
# On the destination machine, run the trusted release tool from the reviewed root:
python3 scripts/source_object_transport.py restore --archive /absolute/source-objects.tar.gz \
  --expected-sha256 "$EXPECTED_TRANSPORT_SHA256" --expected-root "$EXPECTED_ROOT_SHA" \
  --destination /absolute/new-restored-bundle
```

It archives only reviewed pack/index data and a hash-bound manifest, not archived Git
configuration, hooks or working-tree links. Restore uses local-only Git and reuses the
existing source materializer/verifier/READY receipt; no runtime or service is started.
The exact checkout may still contain tracked symbolic link declarations that must not
be followed automatically. Use the restored bundle for independent dependency staging.

`SOURCE_READY` is exact source identity and selected dependency closure only,
not an installed product or dispatch-ready worker. Try the Cockpit front door
using a fresh local state root:

```bash
cd /absolute/new-bundle/workspace
export OMOSTATION_STATE_ROOT=/absolute/new-local-state
python3 scripts/prepare_cockpit_release_dependencies.py --bundle /absolute/new-bundle --stage
uv sync --project projects/cockpit --locked --no-dev
(cd projects/cockpit-ui && bun install --frozen-lockfile && bun run build)
bash bin/runtime/start-cockpit-dashboard.sh start --json
bash bin/runtime/start-cockpit-dashboard.sh status --json
# Open the reported loopback URL.
bash bin/runtime/start-cockpit-dashboard.sh stop --json
```

Cockpit dependency staging is separate from source closure: the root-owned lock and
manifest bind the exact source lock, and staging refuses a stale or different lock.
The version-bound Linux wheelhouse has passed a cold offline dependency install; the
build toolchain, macOS and runtime service acceptance remain separate evidence.
See [release dependency contract](scripts/release-dependencies/README.md). Set `PORT` to
choose a local port. Start never installs dependencies or overwrites legacy PID
records; status requires the true Cockpit JSON health identity, not just a PID
or HTML response. Product mode also checks the built UI asset references and a
typed response of the principal JavaScript module; missing assets fail closed.
Use `COCKPIT_BACKEND_ONLY=1` only for an intentional API-only instance, not UI
readiness. The log and lifecycle receipt live below the state root.
Stop only requests shutdown of the owned instance. Its receipt describes
`termination_outcome`, observed exit code and requested TERM/kill. A stop
returns zero for no instance or an observed exit within the TERM window;
forced, failed or unmeasured outcomes return nonzero even if `STOPPED`.
`drain_verified: false` means the supervisor cannot attest to request completion.
Inspect legacy/ownership conflicts before migration. For development use `make check-layers`,
`make gac-local-gate`, and project-specific tests. Front-door liveness is not
proof of knowledge, compute, agent dispatch or other backend readiness.

### Governance Tools

| Tool | Command | Purpose |
|------|---------|---------|
| Layer dependency check | `make check-layers` | Validates cross-layer imports against [`docs/layer-contract.yaml`](docs/layer-contract.yaml) |
| SSOT watcher | `make ssot-{status,log,sync}` | SHA-256 change tracking for every registered SSOT file, audit log in `.omo/ssot-audit-log.jsonl` |
| GaC local gate | `make gac-local-gate` | Full governance gate (validate, drift, lint, AGCP, MOF, SSOT) |
| Agent workflow | `bin/agent-workflow.py` | Workflow lifecycle: bootstrap, start, claim, verify, closeout, compliance |
| API versioning | `/api/version`, `/api/version/history` | Cockpit API version management with FastAPI middleware |

### Navigation

| Document | Purpose |
|----------|---------|
| [`docs/SYSTEM-INDEX.md`](docs/SYSTEM-INDEX.md) | **Start here** — unified navigation hub |
| [`docs/PROJECT-COMPLETE-GUIDE.md`](docs/PROJECT-COMPLETE-GUIDE.md) | Project-wide architecture, usage, operations, and delivery guide |
| [`docs/INDEX-PROJECTS.md`](docs/INDEX-PROJECTS.md) | Projects by layer and stack |
| [`docs/INDEX-TOOLS.md`](docs/INDEX-TOOLS.md) | Tools and scripts |
| [`docs/INDEX-KNOWLEDGE.md`](docs/INDEX-KNOWLEDGE.md) | ADRs, audits, patterns |
| [`docs/INDEX-AGENTS.md`](docs/INDEX-AGENTS.md) | Agent skills and setup |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | Stable architecture contracts |
| [`AGENTS.md`](AGENTS.md) | Agent/developer operating guide |
| [`CLAUDE.md`](CLAUDE.md) | AI session context loader |
| [`GOVERNANCE.md`](GOVERNANCE.md) | Governance source map and delivery entry points |
| [`docs/PANORAMA.md`](docs/PANORAMA.md) | BOS routing and system panorama |
| [`docs/project-registry.yaml`](docs/project-registry.yaml) | Project metadata SSOT |

### Project Status

Project status is a runtime fact — run `uv run --with pyyaml python bin/plan/bet-ledger.py status` for the current state.

### Project Governance

- [Contributing](CONTRIBUTING.md) · [Security Policy](SECURITY.md) · [Changelog](CHANGELOG.md)
- [License](LICENSE) · [Code of Conduct](CODE_OF_CONDUCT.md) · [Governance Map](GOVERNANCE.md)

### License

MIT © [starlink-awaken](https://github.com/starlink-awaken)

---

<a name="中文"></a>

## 中文

### 概述

**omostation** 是 **eCOS v6** 的根工作区，一个多语言、多项目的知识工程与 AI 操作系统工作区。

采用 **5+4+1+1 分层架构**：

| 层 | 名称 | 项目 | 职责 |
|----|------|------|------|
| **L0** | 协议层 | `ecos` | SSB 签名链、MOF 元模型、L0 约束 |
| **L1** | 运行时层 | `runtime` | Matrix/Scheduler/KEI 沙箱 |
| **L2** | 引擎层 | `kairon`, `gbrain`, `omo`, `metaos`, `family-hub` | 知识引擎、治理中枢、知识库 |
| **L3** | 入口层 | `cockpit`, `cockpit-ui` | 统一 CLI/Web 仪表盘 |
| **L4** | 自我层 | `l4-kernel` | 自我管理面 |
| **I0** | 织层 | `agora` | MCP Hub、BOS URI 路由网 |
| **M0** | 横切框架 | `model-driven` | 生命周期元框架 |
| **X** | 扩展层 | `aetherforge`, `bus-foundation`, `observability` | 算力、战略、总线、可观测性 |

> 架构契约: [`ARCHITECTURE.md`](ARCHITECTURE.md)
> 项目分层索引: [`docs/generated/project-layer-index.md`](docs/generated/project-layer-index.md)
> 分层依赖规则: [`docs/layer-contract.yaml`](docs/layer-contract.yaml)
> 统一入口决策: [`.omo/_knowledge/decisions/0428-single-human-entrypoint-convergence-to-cockpit.md`](.omo/_knowledge/decisions/0428-single-human-entrypoint-convergence-to-cockpit.md)

### 入口

| 受众 | 入口 | 权威来源 |
|------|------|----------|
| 人类 CLI/Web | `cockpit` | [`protocols/port-registry.yaml`](protocols/port-registry.yaml) |
| AI Agent | `agora` MCP + `bos://` URI | [`projects/agora/etc/bos-services.yaml`](projects/agora/etc/bos-services.yaml) (materialize locked sources first) |
| Agent 工作流 | `bin/agent-workflow.py` | [`.omo/_truth/registry/agent-workflows/`](.omo/_truth/registry/agent-workflows/) |
| 运行态状态 | `omo state sync` | `.omo/state/system.yaml`（未跟踪的生成文件 —— 干净检出上先用 `python3 bin/gac/materialize-system-state.py` 物化） |
| 治理操作 | `omo` CLI/MCP | [`.omo/_truth/registry/governance-checks.yaml`](.omo/_truth/registry/governance-checks.yaml) |

### 快速开始

新 Linux/macOS 机器先安装 Git、Python 3.13 和 uv，TypeScript 项目另需 Bun。
根仓克隆不等于完整安装：以已提交的 `.gitmodules` 和实际 Git gitlink 为准；独立声明
的子仓须使用已审查的固定提交清单，不要把递归克隆或未经审查的最新分支当成发布包。

```bash
# 可选替代：仅治理源码包，使用不同的全新目录
# python3 bin/gac/agent-clone.py source-bundle --profile governance \
#   --pins /absolute/review-pins.json --destination /absolute/governance-bundle --json
# 从当前根仓提交的已审查发布锁物化完整声明源码闭包：
python3 scripts/materialize_release_sources.py --lock-preflight
python3 scripts/materialize_release_sources.py --release-lock \
  --destination /absolute/new-bundle
```

源码包跨机器运输时，从受信任的独立记录取得压缩包 SHA-256 与根仓 SHA，先做只读结构审计：

```bash
python3 scripts/audit_release_transport.py --archive /absolute/source-bundle.tar.gz \
  --expected-sha256 "$EXPECTED_TRANSPORT_SHA256" --expected-root "$EXPECTED_ROOT_SHA"
```

`ARCHIVE_REVIEWED` 不代表安全解压或 Git 身份复验；构建源码可能含站点绑定符号链接，不自动跟随或还原。受控还原后仍需用 `verify_release_sources.py` 复核精确源码身份。

向离线机器运输时，优先使用固定 Git 对象最小包：

```bash
python3 scripts/source_object_transport.py pack --bundle /absolute/new-bundle \
  --destination /absolute/source-objects.tar.gz
# 目标机器使用已审阅的还原工具：
python3 scripts/source_object_transport.py restore --archive /absolute/source-objects.tar.gz \
  --expected-sha256 "$EXPECTED_TRANSPORT_SHA256" --expected-root "$EXPECTED_ROOT_SHA" \
  --destination /absolute/new-restored-bundle
```

归档只携带已验证的 pack/index 数据及哈希绑定清单，不归档 Git 配置、钩子或工作树链接。还原仅使用本地 Git，复用既有源码物化器、独立验证器与 READY 回执，不启动运行服务。精确检出仍可能包含受版本控制的符号链接声明，不自动跟随；还原后再独立进行依赖 staging。

`SOURCE_READY` 只证明精确源码身份与所选依赖闭包，不等于安装、原生 worker 或运行态就绪。
首次试用统一人类入口 Cockpit，请与现有环境隔离：

```bash
cd /absolute/new-bundle/workspace
export OMOSTATION_STATE_ROOT=/absolute/new-local-state
python3 scripts/prepare_cockpit_release_dependencies.py --bundle /absolute/new-bundle --stage
uv sync --project projects/cockpit --locked --no-dev
(cd projects/cockpit-ui && bun install --frozen-lockfile && bun run build)
bash bin/runtime/start-cockpit-dashboard.sh start --json
bash bin/runtime/start-cockpit-dashboard.sh status --json
# 打开命令实际报告的本机回环 URL。
bash bin/runtime/start-cockpit-dashboard.sh stop --json
```

Cockpit 依赖锁由根仓维护，并绑定精确源码发布锁；独立源码包验证后才允许写入未跟踪的匹配依赖锁。Linux wheelhouse 已通过冷缓存离线依赖安装，构建工具链、macOS 和运行态服务验收仍需独立证据。详见[发布依赖契约](scripts/release-dependencies/README.md)。可通过 `PORT` 指定本地端口；启动不会隐式安装依赖、
覆盖旧 PID 或开放公网监听。状态依赖真实 Cockpit JSON 健康身份，而非 PID/HTML 响应；
产品模式还要求 UI 构建资源完整且主 JavaScript 模块返回正确类型，资源缺失会明确拒绝启动。
仅需 API 时可显式设置 `COCKPIT_BACKEND_ONLY=1`，不能据此宣称网页可用。日志和生命周期回执
位于 state root。停止只请求受管实例退出，回执包含 `termination_outcome`、观察到的退出码
与 TERM/kill 请求。无实例或 TERM 等待窗口内退出时 stop 返回零；强杀、失败或未测量
即使状态为 `STOPPED` 也返回非零。 `drain_verified: false` 不证明在途请求全部完成。
旧实例及所有权冲突需先核验。
知识、算力和 Agent 派发等后端须独立验收，不能由前端健康推导。开发检查使用
`make check-layers`、`make gac-local-gate` 和各项目自身测试。

### 治理工具

| 工具 | 命令 | 用途 |
|------|------|------|
| 分层依赖检查 | `make check-layers` | 验证跨层导入是否符合 [`docs/layer-contract.yaml`](docs/layer-contract.yaml) |
| SSOT 追踪 | `make ssot-{status,log,sync}` | 全部 SSOT 文件的 SHA-256 变更追踪，审计日志在 `.omo/ssot-audit-log.jsonl` |
| GaC 本地门禁 | `make gac-local-gate` | 全量治理门禁 (validate, drift, lint, AGCP, MOF, SSOT) |
| Agent 工作流 | `bin/agent-workflow.py` | 工作流生命周期: bootstrap, start, claim, verify, closeout, compliance |
| API 版本管理 | `/api/version`, `/api/version/history` | Cockpit API 版本管理，FastAPI 中间件 |

### 项目状态

项目状态为运行时事实 — 运行 `uv run --with pyyaml python bin/plan/bet-ledger.py status` 查看当前状态。

### 治理

- [贡献指南](CONTRIBUTING.md) · [安全策略](SECURITY.md) · [变更记录](CHANGELOG.md)
- [许可证](LICENSE) · [行为准则](CODE_OF_CONDUCT.md) · [治理地图](GOVERNANCE.md)

### 文档导航

| 文档 | 用途 |
|------|------|
| [`docs/SYSTEM-INDEX.md`](docs/SYSTEM-INDEX.md) | **从这里开始** — 统一导航中心 |
| [`docs/PROJECT-COMPLETE-GUIDE.md`](docs/PROJECT-COMPLETE-GUIDE.md) | 项目架构、使用、运维和交付全景手册 |
| [`docs/INDEX-PROJECTS.md`](docs/INDEX-PROJECTS.md) | 按层/栈的项目索引 |
| [`docs/INDEX-TOOLS.md`](docs/INDEX-TOOLS.md) | 工具和脚本索引 |
| [`docs/INDEX-KNOWLEDGE.md`](docs/INDEX-KNOWLEDGE.md) | ADR、审计、模式索引 |
| [`docs/INDEX-AGENTS.md`](docs/INDEX-AGENTS.md) | Agent 技能和设置索引 |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | 稳定架构契约 |
| [`AGENTS.md`](AGENTS.md) | Agent / 开发者操作指南 |
| [`CLAUDE.md`](CLAUDE.md) | AI 会话上下文加载器 |
| [`docs/PANORAMA.md`](docs/PANORAMA.md) | BOS 路由与系统全景 |
| [`docs/project-registry.yaml`](docs/project-registry.yaml) | 项目元数据 SSOT |

### 许可证

MIT © [starlink-awaken](https://github.com/starlink-awaken)
