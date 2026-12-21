---
schema: md/v1
status: active
lifecycle: entry
owner: governance-team
last-reviewed: 2026-12-17
type: ssot
---

# omostation 引导与使用手册

> eCOS v6 根工作区的使用入口：先读这份，再读 [`../WHITEPAPER.md`](../WHITEPAPER.md) 与 [`../ARCHITECTURE.md`](../ARCHITECTURE.md)。

## 这是什么

omostation 是 **eCOS v6** 的根工作区：一个多项目、多语言、多层次的 monorepo，
把知识工程、Agent 治理、BOS 服务路由、运行时编排与个人/工作知识操作整合在同一套契约下。

体系叙事见 [`../WHITEPAPER.md`](../WHITEPAPER.md)；本手册只讲**怎么用**。

## 第一次进入

```bash
# 0. 确认根（不要硬编码路径）
python3 bin/lib/repo_root.py --json

# 1. 物化运行态（干净检出必做）
python3 bin/gac/materialize-system-state.py

# 2. 跑本地治理门禁
make gac-local-gate

# 3. 看全景
cockpit help
```

## 日常工作流（ADR-0203）

```bash
uv run --with pyyaml python bin/agent-workflow.py bootstrap
uv run --with pyyaml python bin/agent-workflow.py start <workflow-id> --profile <agent> --bet <BET> --objective "<目标>"
uv run --with pyyaml python bin/agent-workflow.py claim <run-id> --path <path>
uv run --with pyyaml python bin/agent-workflow.py compliance
```

## 变更纪律（硬性）

| 约定 | 说明 |
|---|---|
| 主工作区只读 | 变更从 `bash bin/gac/gac-worktree.sh claim <session>` 起的隔离 worktree 发起 |
| 提交分道 | 每个 commit 只落一个 lane（`bin/change-lane-check.py`） |
| 子模块 | 指针更新走 `bin/ssot/submodule-pointer-transaction.sh` |
| 治理状态 | 走 OMO/C2G broker，不手写 `.omo/` |
| CI | 每仓真实执行测试；主仓另有治理门禁与级联拓扑测试 |
| 文档 | 不硬编码易变数值，一律指向 SSOT |

## 入口速查

| 想做 | 走 |
|---|---|
| 统一 CLI/Web | `cockpit`（见 `projects/cockpit/docs/GUIDE.md`） |
| Agent 调用 | `agora` MCP + `bos://` URI（见 `projects/agora/docs/GUIDE.md`） |
| 治理变更 | `omo` CLI/MCP（见 `projects/omo/docs/GUIDE.md`） |
| 架构约束 | `ecos-constraint`（见 `projects/ecos/docs/GUIDE.md`） |
| 各仓详细引导 | `<repo>/docs/GUIDE.md` + `<repo>/examples/` |

## 子模块

```bash
git submodule status          # 查看；`+` 前缀表示待 bump
bash bin/ssot/submodule-pointer-transaction.sh --message "..."
```

## 延伸阅读

- 体系白皮书：[`../WHITEPAPER.md`](../WHITEPAPER.md)
- 架构契约：[`../ARCHITECTURE.md`](../ARCHITECTURE.md)
- 分层索引：[`../LAYER-INDEX.md`](../LAYER-INDEX.md)
- 项目元数据：[`project-registry.yaml`](project-registry.yaml)
- 治理规则：[`.omo/_truth/registry/governance-checks.yaml`](.omo/_truth/registry/governance-checks.yaml)
