---
schema: md/v1
schema_version: specification/v1
spec_version: 1.0.0
status: accepted
lifecycle: spec
owner: governance-team
last-reviewed: 2026-12-04
type: ssot
created: 2026-12-04
last_updated: 2026-12-04
bet_id: BET-Y2Q4-T10-394
title: OMO workflow clone-local spec claims and unclaimed-run recovery
---

# OMO workflow：clone-local spec 认领与 misbound run 恢复

> 日期：2026-12-04  
> 状态：accepted；用户已审阅并接受本 spec，下一步先审阅实施计划  
> 拟绑定 Bet：BET-Y2Q4-T10-394

## 背景与问题

现有 claims authority 在验证 `repo://...` accepted spec 时使用共享 integration root，而不是已验证 managed-clone identity 的 `canonical_root`。本次原 Bet 的 spec 与 ledger 变更只存在于 managed clone；共享 `~/Workspace` 中没有该 spec。因而即使修复 run actor 不匹配，后续 claim 仍会因 spec 路径不在共享 root 而失败。当前共享 Workspace 有与本任务无关的未提交修改，本方案不直接写入或覆盖它们。

另有 active workflow run 的历史 `actor` 与当前 clone identity 的 `actor_id` 不一致。现有 close 流程将该 mismatch 交给 claims authority 校验并拒绝；目前没有受支持的安全恢复操作。相关 run 没有声明 claims，但仍占有 run-owned locks。原 Bet 明确不允许把 OMO runtime 修改混入 eCOS 实施，因此本工作必须是独立 Bet。

## 目标

1. 让 managed clone 内的 accepted spec 可被对应 clone 的 claims broker 安全校验，包括 staged、unstaged 或 untracked 的工作树文件；绑定精确内容，不依赖共享 main 的副本。
2. 为 actor-misbound 且无 claim 的 active run 提供一次性、可审计、fail-closed 的 `blocked` 收束；不改写历史 actor，不触碰其他 run 的锁。
3. 使修复后新 run 使用 clone identity 对应的 actor（本次为 `governance-agent`），再按正常 claim 流程接续原 Bet/MOF 工作。

## 架构选择

### A. Spec binding 以已验证的 managed clone 为根

- `repo://` spec 路径只允许解析到该请求所绑定 identity 的 `canonical_root` 内；拒绝绝对路径、`..`、路径规范化后越界及 symlink escape。
- 对工作树中解析到的 spec 原始字节计算 SHA-256，并与 run/WorkPacket 的 accepted-spec `content_digest` 精确比较；不回退到共享 integration root，也不把“文件不存在”解释为“无 spec 限制”。Git index/worktree 状态不改变被校验的路径或摘要来源。
- 保留现有 actor、attempt、clone root、Bet/WorkPacket 与 digest 绑定；此变更只修正 spec 的解析根，不放宽可写 surface 或 claim scope。

### B. 两阶段 unclaimed-run recovery broker

- 增加只读 `preflight-recovery`，返回目标 run/identity、actor mismatch、claims 成员数、未决 authority mutation、完整锁所有权、run/lock 摘要及 `preflight_digest`。任一读数不可得或状态不一致时返回不可执行理由，不写任何状态。
- 增加 `recover-unclaimed-run`，仅接受仍与批准的 `preflight_digest` 完全一致的单个目标。执行前再次读取并在 broker 事务边界内核对状态；需要绑定该 run 与 digest 的一次性 principal 确认，不接受裸 `approved=true` 或 agent 自填的 `approver` 字段作为授权。
- 仅当 run 为 `active`、历史 actor 与 clone identity 不匹配、run claims 为空、authority 中无该 run 的 claim members/未决或 operator-required mutation，且所有拟释放锁都明确归该 run 所有时才可执行。
- 执行后把 run 置为 `blocked`，保留原 `actor` 与完整历史；只释放该 run 实际拥有的锁；追加 claims-authority recovery receipt 与 workflow recovery event，记录审批引用、原/当前 actor、run/lock 前后摘要和原因。不授予 claims、不改 authority activation/epoch/instruction capability。
- 任何 claim、未决 mutation、锁归属不清、run 状态变化、审批缺失或 digest 漂移均拒绝且不自动清理。begin/settle 之间发生不确定结果时沿用 operator-required/unknown 语义，不重试、不做 raw state repair。

## 验收标准

1. **Clone-local accepted spec 可认领且摘要绑定准确**
   - 验证方式：claims-authority 合同测试覆盖 staged、unstaged、untracked spec；并覆盖缺失、错误 digest、path traversal、symlink escape、错误 clone identity/attempt；确认不读共享 `~/Workspace` fallback。
   - 证据类型：隔离 fixture 测试结果及 broker 返回的拒绝码。
2. **Preflight 只读且结果可复现**
   - 验证方式：同一状态两次读取产生相同绑定字段/digest；预检前后 run、locks 与 authority store 摘要不变；任一读不到状态都不能输出 eligible。
   - 证据类型：hermetic 合同测试与只读摘要对比。
3. **合格 recovery 保留历史并精确释放锁**
   - 验证方式：active + actor mismatch + empty claims + no pending mutation + 全部锁归属目标 run 的 fixture，经匹配的一次性 principal 确认后成为 `blocked`；原 actor 不变；仅目标 run 的锁释放；receipt/event 可追溯到 preflight digest。
   - 证据类型：workflow lifecycle/claims authority 集成测试及 recovery receipt。
4. **危险状态 fail-closed**
   - 验证方式：分别注入非 active、actor 相同、任何 claim member、reserved/unknown/operator-required mutation、第三方或混合所有权锁、缺少/错误/过期确认、digest 漂移；每种情况均无部分状态写入。
   - 证据类型：参数化合同测试与前后摘要相同证明。
5. **既有 authority 边界不变**
   - 验证方式：现有 claim、close、heartbeat、takeover、unknown-settlement 测试通过；recovery 不改变 `effective_claim_authority=v1`、`instruction_capable=false`、activation state 或 authority epoch。
   - 证据类型：`tests/test_workflow_claims_authority_bridge.py` 等聚焦测试与状态读数。

## 明确不做

- 不原地重写、转交或伪造任何 run 的历史 actor；不做通用 stale-lock sweeper。
- 不触碰原 eCOS Bet 的源码范围，不把 OMO 变更塞回该 Bet；新 Bet 与其分离。
- 不直接编辑 `.omo` run、locks 或 claims-authority SQLite；不激活/回滚 claims authority，不提升 instruction capability。
- 不改共享 canonical Workspace 的既有脏文件，不部署、不写用户运行态。
- 本工作未获单独授权前不 commit、push、创建 PR 或 merge；broker 未集成前，现有 misbound runs 仍保持原状。

## Bootstrap waiver（限本 Bet）

用户已批准一次性 waiver：由于现有 broker 将 clone-local accepted spec 错误地绑定到共享 root，本 Bet 的 broker 修复在独立 managed clone 中先以无 path claim 方式开发；waiver 只覆盖本 Bet 的 spec/plan、OMO workflow/claims-authority 实现及其合同测试。不得借此修改现有 run/lock/authority 状态、扩大 write surface 或绕过后续验证。该 waiver 与 claims-authority activation/ratification 无关，也不是提交、发布或合并授权。

## Decision Log

| # | 分叉 | 裁定 | 理由 |
|---|---|---|---|
| 1 | 原地改写 actor vs 专用 blocked cleanup | 专用 blocked cleanup，actor 永不改写 | 保留历史真实性，避免把身份异常伪装成正常认领 |
| 2 | 从共享 main 或 managed clone 解析 spec | 从经验证的 clone `canonical_root` 解析 | spec/Bet 变更可处于隔离 clone；当前共享 root 不含该 spec |
| 3 | 手工清理 run/locks vs OMO broker | 新增只读 preflight + 一次性恢复 broker | 符合 `.omo` 状态必须经 broker 写入的约束 |
| 4 | 通用 agent 授权 vs run/digest 绑定的人类确认 | 后者 | 操作需绑定精确 run 与预检状态，不复用泛化授权 |

## 变更历史

| 日期 | 变更内容 | 变更人 |
|---|---|---|
| 2026-12-04 | 用户审阅并接受 spec，转入计划阶段 | governance-agent |
