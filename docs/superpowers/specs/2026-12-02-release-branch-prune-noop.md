---
schema_version: specification/v1
spec_version: 1.0.0
title: gac-worktree.sh release 的分支剪枝空转 —— 占用锁释放前解析分支名 + 真实入口回归判据
bet_id: BET-Y2Q4-T10-383
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-02
---

# 规格 — gac-worktree.sh release 的分支剪枝空转（BET-Y2Q4-T10-383）

## 背景

### 现象：每次 `release` 之后主仓都残留分支

`gac-worktree.sh release <session>` 的职责有两条：释放 worktree、剪掉对应分支。
实测（2026-12-02）第二条**从来没有生效过**——主仓 `git branch --list` 常年挂着
若干 `agent/governance-agent/*` 残枝。本轮清理前实测残留：

| 面 | 数量 | 说明 |
|---|---|---|
| 本地分支 | 6 | 全部为已 squash-merged PR 的分支，内容与 `origin/main` 等价 |
| 远端分支 | 3 | 其中 2 个上游已删除（本仓 `git config fetch.prune=true`，`git fetch` 时被自动剪掉），1 个确由本仓残留 |

### 根因：分支名在占用锁释放**之后**才解析

`release` 臂的原始顺序是：

```
① branch-release   →  swarm_discipline.release_branch_lock() → path.unlink()
                      删除 .omo/_delivery/branch-claims/<session>.json
② resolve_branch_for "$session"
                      → 读不到 claim JSON ⇒ 回退 "work/<session>"（该分支通常不存在）
③ prune_local_branch "$branch"
                      → git rev-parse --verify "${branch}^{commit}" 失败 ⇒ 直接 return 0（no-op）
```

即：**剪枝点需要的分支名，其唯一登记处恰好被上一步删掉了**。这是一个自指的空转——
不是「剪枝条件太严」，是「剪枝对象从来就是错的」。

`merge` 路径**不受影响**：`post_merge_release()` 在调用 `branch-release` **之前**
就解析好了分支名（`bin/gac/gac-worktree.sh` 的 `post_merge_release` 与 `merge` 臂）。
所以 `merge` 剪枝正常、`release` 剪枝空转——两条路径共用同一个 `prune_local_branch`
实现，却有不同的分支名解析时机。

### 为什么一直没被抓住：测试绕过了接线

仓内已有 `tests/unit/test_gac_guard_submodules.py` 这类「从生产脚本抽出函数体直接调用」
的用例。它能测函数逻辑，但**测不到调用顺序**：缺陷恰恰在「谁先谁后」上。

同类事故在本仓有先例（PR #4513，`23417b502`）：`gac-worktree.sh` 的派发 `case` 里
`guard-submodules)` 分支被**替换**成 `release-diagnose)`（diff 是 `-旧)` / `+新)` 相邻，
不是新增），而当时的用例从生产脚本抽函数体直接调，**派发死了它全程绿**——
空转 7 周，直到 PR #5373（2026-11-16）才修复。

⇒ 纪律：**这类守卫的回归用例必须走真实入口**（CLI / 钩子），不能抽函数体。

## 假设

- **H1**：把 `resolve_branch_for` 提到 `branch-release` **之前**，`release` 就能剪掉已登记分支。
- **H2**：worktree 已被 janitor 清掉、只剩分支残留时，`release` 仍应剪枝（原实现此路径 `exit 0` 提前返回）。
- **H3**：分支上有未推送提交时**必须保留**——`prune_local_branch` 的既有判据
  （`git rev-list --count "$branch" --not --remotes` ≠ 0 ⇒ 保留，「宁可留残枝，不冒丢工风险」）
  是有意的安全网，本轮不动它。
- **H4**：回归用例必须能**自证**：把修复回退（把分支名解析挪回剪枝点之后）后，用例必须变红。

## 验收

- **A1**：`release` 在已登记分支 + worktree 存在时，分支被删、worktree 被释放、claim JSON 被清。
- **A2**：`release` 在 worktree 已不存在时，分支仍被剪。
- **A3**：`release` 在分支有未推送提交时，分支**保留**（H3 的安全网不被绕过）。
- **A4**：变异自证 —— 把分支名解析挪回剪枝点之后 ⇒ A1/A2 变红；复原 ⇒ 绿。
- **A5**：`prune_local_branch "$branch" || true` 在脚本中仍**恰好两处**（`merge` + `release`）——
  既有契约 `tests/test_gac_worktree_merge_cleanup.sh:49-51` 不得被放宽。
- **A6**：`bash tests/run-shell-suites.sh` 全绿；新增回归用例走**真实 CLI 入口**（`bash gac-worktree.sh release <session>`），不抽函数体。

## 交付形态

| 面 | 内容 |
|---|---|
| `bin/gac/gac-worktree.sh` | `release` 臂：① 分支名解析提到占用锁释放之前；② worktree 存在/不存在两条路径收拢到同一个剪枝调用点 |
| `tests/test_gac_worktree_release_prune.py` | 真实入口回归用例（A1–A4），含变异体自证 |
| `.github/workflows/governance-check.yml` | 把上面这条用例接进顶层判据白名单（否则「本地可跑、CI 从不跑」＝判据不存在） |

## 不做（非目标）

- **不改** `prune_local_branch` 的「宁可留残枝，不冒丢工风险」判据。
- **不改** `merge` 路径（它本来就是对的）。
- **不改** `swarm_discipline.release_branch_lock` 的语义（删 claim JSON 是 D2 占用锁的正常收尾）。
- **不新增**第二个分支名来源（不从 worktree 的 `HEAD` 反推分支名——claim JSON 是唯一登记处，
  加第二个来源就是两个真相）。
- **不**为本次修复清理未获授权的分支（历史残枝的清理是独立的一次性授权动作）。
- **不**新增 CI workflow，**不**新增第二个 dispatcher。
- **不**改 `projects/omo` / `projects/ecos` 子模块，**不**动机器级 launchd / crontab，
  **不**执行任何真实发布或真实迁移。

## 规格修订记录

| 版本 | 日期 | 修订 |
|---|---|---|
| 1.0.0 | 2026-12-02 | 首版 |
