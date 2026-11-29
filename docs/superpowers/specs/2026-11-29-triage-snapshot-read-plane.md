---
schema_version: specification/v1
spec_version: 1.0.0
title: 差异分诊器的快照读面修正 —— 默认解析到活的物化 brief
bet_id: BET-Y2Q4-T10-375
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-11-29
---

# 差异分诊器的快照读面修正

台账：`docs/plans/3y-bet-ledger.yaml` `BET-Y2Q4-T10-375`

## 背景

### 写方带 profile env，读方不带

物化 agent-brief 的写方与读方用**同一条路径表达式**，但运行环境的 env 不同：

| 角色 | 解析式 | 实测落点（2026-11-29） |
|------|--------|------------------------|
| 写方（`bin/panorama/materialize-agent-brief.py`，由 launchd `com.omostation.agent-brief-materialize` 拉起） | `state_root()/runtime/dashboard/agent-brief.json`，且进程带 `OMOSTATION_STATE_ROOT` | `~/.local/state/omostation/prod/runtime/dashboard/agent-brief.json`（当日 14:55 刷新） |
| 读方（`bin/gac/gate-disparity-triage.py` 的 `default_brief_path()`） | 同一表达式，但交互 shell **没有**导出 `OMOSTATION_STATE_ROOT` | `<当前检出>/runtime/dashboard/agent-brief.json` |

`state_root()` 的口径是「`$OMOSTATION_STATE_ROOT` 优先，未声明时等于 `code_root()`」
（`bin/lib/repo_root.py:106-111`）。仓根副本没有排班写方 —— `AGENTS.md` §1.8 明写
「仓根 `runtime/dashboard/agent-brief.json` 没有排班写方，会冻结」。

### 实测读数

| 场景 | 读到的文件 | 快照读数 | 工具退出码 |
|------|-----------|---------|-----------|
| 交付 worktree `/Users/xiamingxing/ws-ws-probe-cli` | 文件不存在 | `brief_unreadable:FileNotFoundError` | **2** |
| 规范检出 `/Users/xiamingxing/Workspace` | 仓根副本 | `snapshot_at = 2026-11-23T07:45:03Z`（落后 6 天） | 0（但读数是陈旧的） |
| 显式 `--brief ~/.local/state/omostation/prod/...` | profile 根那份 | `snapshot_at = 2026-11-29T06:55:02Z` | 0 |

### 后果

1. 工具的招牌能力 —— 「快照 vs 物理实测」差异分诊（`self_healed` / `real_failing` /
   `precondition_blocked` 三分）在**交付工作树里默认不可用**（exit 2）；
2. 即便在规范检出里读到文件，读的是仓根冻结副本 ⇒ 用 6 天前的读数当当前读数，
   正是本仓「陈旧检出会伪造结论」族；
3. 既有测试全部显式传 `--brief`，**默认解析路径零覆盖** —— 缺陷不会被任何用例发现。

## 硬不变量

1. **读面必须解析到活的物化 brief。** 解析不到就如实报「不可用」，不得把冻结副本
   当成当前读数（源没有排班写方时必须标出来）。
2. **源与时效随结果一起报出。** 结果里必须能看到：读到的是哪一份（`source_kind`）、
   这份有没有排班写方（`source_has_scheduled_writer`）、另外有没有更新的候选读数
   （`newer_candidate_exists`）、以及候选面各自的读数时间。
3. **显式 `--brief` 优先且不被改写。** 人给了路径就照读。

## 设计

### 候选链（调用时刻解析，import 时不冻结）

| 优先级 | 来源种类 | 路径 | 有排班写方 |
|--------|---------|------|-----------|
| 1 | `profile_env` | `$OMOSTATION_STATE_ROOT/runtime/dashboard/agent-brief.json` | 是 |
| 2 | `profile_registry` | `.omo/_truth/registry/services.yaml` 声明的 `OMOSTATION_STATE_ROOT` 同上相对路径 | 是 |
| 3 | `code_root` | `<code_root>/runtime/dashboard/agent-brief.json` | **否**（仓根冻结副本） |

- **按声明优先级取第一个可读的候选。** env 是运行者的显式指定，优先于注册表的推断；
  仓根副本没有排班写方，只在前两者都读不到时兜底。
- 若另有候选的读数更新，如实报 `newer_candidate_exists = true`（并给出是哪一份）——
  **不把按优先级选中的旧读数当成最新读数**。
- 读数时间取 brief 内嵌的 `health.snapshot.snapshot_at` / `health.generated_at` /
  `generated_at`（不用文件 mtime）。
- `services.yaml` 里出现**多个不同**的 `OMOSTATION_STATE_ROOT` 值时不猜 —— 跳过该候选。

### 为什么不改 `state_root()` 本身

`state_root()` 的「未声明 profile 时等于 `code_root()`」是 ADR-0456 的既定口径，
43 个 launchd plist 与服务注册表都依赖现状；把它改道等于让所有写机器级配置的工具
在同一次提交后静默换目标 —— 那是 ADR-0456 B4b 的机器级切换，不属于本轮。
本轮只让**这一个读方**把 profile 声明读出来。

## 明确不做

- 不改 `bin/lib/repo_root.py` 的 `state_root()` 语义与任何机器级配置；
- 不改物化机制，不改 brief 的内容语义（`health.snapshot` 结构不动）；
- 不下发到宿主：不执行真实发布/迁移，不动 launchd；
- 不动其他工具的读面（本轮全仓扫描确认只有本工具有这个默认读面）；
- 不碰宿主态（Orca App 等）来让门禁变绿。

## 验收

1. 默认调用（不传 `--brief`）在交付 worktree 里能读到 profile 根那份物化 brief，
   `snapshot.available = true` 且 `source_kind = profile_registry`；
2. 结果里同时报出 `source_kind` / `source_has_scheduled_writer` /
   `newer_candidate_exists` / 候选面清单；
3. 只有仓根副本可读时，如实标 `source_kind = code_root` 且
   `source_has_scheduled_writer = false`（不冒充活读数）；
4. `services.yaml` 出现多个不同 `OMOSTATION_STATE_ROOT` 值时不做猜测；
5. 显式 `--brief` 优先于候选链；
6. env 显式指定优先于注册表推断，且当另有候选读数更新时如实报
   `newer_candidate_exists = true`；
7. 变异验证：把候选链的 `profile_registry` 分支去掉，用例必须变红
   （实测 3 failed）。
