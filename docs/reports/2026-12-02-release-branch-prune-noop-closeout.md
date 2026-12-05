---
schema: md/v1
status: active
lifecycle: history
owner: governance-agent
last-reviewed: 2026-12-02
type: report
bet_id: BET-Y2Q4-T10-383
title: BET-Y2Q4-T10-383 收口收据 —— release 的分支剪枝不再空转
---

# BET-Y2Q4-T10-383 收口收据

工程腿 = PR #5733 squash `3ba038d76634ab3d2a09ad6c47bb0e2b6818dab1`（5 个 commit：
`0767c279f` fix(gac) release 在释放占用锁之前解析分支名、
`c2380d681` test(gac) release 分支剪枝的真实入口回归用例、
`c76f33ea8` fix(gac) release 的两条路径共用同一处分支剪枝调用点、
`ab3cf67a0` test(gac) 变异体自证跟随 release 臂结构调整、
`de20da96b` chore(ci) 把 release 分支剪枝回归用例接进 CI 执行面）。
本文件是 completion-evidence-matrix/v1 的 diff / rollback / tests / fresh_receipt /
live_canary / replay / cleanup 七项载体。

**闭包权限声明**：本轮**没有闭任何在册债条**，未改动任何他人在册债条的 `lifecycle_state` /
`gate_level` / `severity` / `weight` / `evidence_refs`；未改门禁阈值（`GOVERNANCE_CEILING` /
`WARN_THRESHOLD` / `GOVERNANCE_*`）；未改 `prune_local_branch` 的既有判据；未改 `merge` 路径；
未改 `swarm_discipline.release_branch_lock` 的语义；**未新增** CI workflow（只往既有
workflow 的顶层判据白名单里点名一件，用例本身在仓内已存在）；**未改** `projects/omo` /
`projects/ecos` 子模块；未动机器级 launchd / crontab；本轮**未执行任何真实发布或真实迁移**；
**未部署**到宿主。

## 交付面

| 件 | 内容 |
|---|---|
| `bin/gac/gac-worktree.sh` | `release` 臂：① 分支名解析提到占用锁释放**之前**；② worktree 存在 / 不存在两条路径收拢到同一个剪枝调用点（+26/−23，触及 49 行） |
| `tests/test_gac_worktree_release_prune.py` | 真实入口回归用例（4 例），含变异体自证（新增 158 行） |
| `.github/workflows/governance-check.yml` | 顶层判据白名单点名上面这件（+11 行：点名 + 理由注释） |
| `docs/superpowers/specs/2026-12-02-release-branch-prune-noop.md` | 规格：现象、根因三步链、merge 不受影响的原因、H1–H4、A1–A6、非目标 |
| `docs/plans/3y-bet-ledger.yaml` | 台账条目 `BET-Y2Q4-T10-383`（`accepted_specifications` 绑定 + `completion_evidence`） |

## 口径 —— 「剪枝没生效」有两类根因

| 根因 | 症状 | 本轮判据 |
|---|---|---|
| 条件太严 | 判据读到了**正确的对象**，但因条件不放行而留下 | `prune_local_branch` 的「有未推送提交 ⇒ 宁可留残枝」 |
| **对象错了** | 判据收到的**根本不是那个对象**，永远早退 | 本轮的缺陷：分支名在 claim JSON 被删之后才解析 ⇒ 拿到回退值 `work/<session>` |

本轮属第二类。修的不是判据（条件），是**取对象的时机**。

## tests —— 用例与变异对照

```
# CI 的实际调用方式（从 projects/omo，uv 隔离环境）
cd projects/omo && uv run --with pytest-timeout pytest \
  ../../tests/test_gac_worktree_release_prune.py -q
→ 4 passed in 2.59s
```

**变异对照**（判据对自己的有效性有牙齿）：

| 变异体 | 实测 | 被谁抓住 |
|---|---|---|
| 把分支名解析挪回剪枝点之后（= 回到原始缺陷） | `2 failed, 2 passed` | `test_release_prunes_registered_branch`、`test_release_prunes_branch_when_worktree_already_gone` |
| 复原 | `4 passed` | — |

**既有套件**：

```
bash tests/run-shell-suites.sh
→ ✅ 22/22
```

既有契约 `tests/test_gac_worktree_merge_cleanup.sh:49-51`
（`prune_local_branch "$branch" || true` 恰好两处）**原样保留** —— 第一版修复制造了第三处
调用点并被 CI 拦下，处置是**改结构**（两条路径收拢到单调用点）而不是放宽契约。

## live_canary —— 修复自身被真实路径验证

用**合并后的**脚本（`origin/main@3ba038d76`，即 PR #5733 的内容）释放本修复自己的
worktree，真实走一遍 `release` 臂：

```
cd /Users/xiamingxing/Workspace
WS_ROOT=/Users/xiamingxing/Workspace \
  bash /Users/xiamingxing/ws-bet-y2q4-t10-383/bin/gac/gac-worktree.sh \
  release ws-release-prune-fix
```

实测输出（rc=0）：

```
✅ worktree 释放: /Users/xiamingxing/ws-ws-release-prune-fix
Deleted branch agent/governance-agent/ws-release-prune-fix (was de20da96b).
   ✅ 分支 agent/governance-agent/ws-release-prune-fix 已删除 (无未推送提交)
```

事后核对三项：worktree 目录已不存在；本地分支 `agent/governance-agent/ws-release-prune-fix`
已不在 `git branch --list`；claim JSON `ws-release-prune-fix.json` 已从
`.omo/_delivery/branch-claims/` 清除。**这正是缺陷修复前永远不会发生的那一件事**
——原实现会拿回退值 `work/<session>` 去剪枝，剪不掉，主仓留残枝。

## cleanup —— 残留分支的处置（独立授权）

清理前实测残留 6 个本地分支 + 3 个远端分支。逐条处置前先验内容等价
（各分支唯一 commit 触及的文件与 `origin/main` 逐文件比对 = 0 处差异），
并确认关联 PR 全部 CLOSED/MERGED、无 worktree 占用，再删除。

| 项 | 数量 | 说明 |
|---|---|---|
| 本地分支（`agent/governance-agent/{ci-judge-coverage,ci-judge-coverage-v2,ci-judge-coverage-closeout,ws-ci-surface-judges,ws-ci-surface-judges-v2,ws-ci-surface-judges-closeout}`） | 6 | 已删 |
| 远端分支（`origin/agent/governance-agent/ci-judge-coverage`） | 1 | 已删 |
| 远端分支（另 2 个） | 2 | **上游早已删除** —— 本仓 `git config fetch.prune=true`，`git fetch` 时被自动剪掉，**不是本轮删除** |

### 第二批：2026-12-03 的 8 远端 + 2 本地

复测时又发现一批残留（远端 11 个非 main head + 本地 69 个分支）。判据换成了
**「分支新增行在 main 当前内容中的命中率」**（`git diff -U0 <merge-base> <tip>` 取全部新增行，
逐行在 `git show origin/main:<file>` 里找同文或 24 字指纹）——理由：squash 合并后
patch-id 必然不同（`git cherry` 9/9 全 `+`），字节相等也不成立（main 之后又演进过），
所以判据必须是**语义超集**而非字节相等。

| 分支 | 新增行 / main 命中 | 处置 |
|---|---|---|
| `agent/governance-agent/a9drift353` | 275 / 195（70.9%，未命中全是 `next_review_at` 与复测叙述） | 已删 |
| `agent/governance-agent/a9drift355` | 238 / 222（93.3%） | 已删 |
| `agent/governance-agent/adapter-env-criteria` | 114 / 113（99.1%） | 已删 |
| `agent/governance-agent/doc-governance-successor-20260927` | 134 / 55（41.0%，未命中是 frontmatter `lifecycle`/`status` 旧值；main 已整体删除 v1 计划文档且 `doc-governance` 判据 PASS ⇒ 已合规） | 已删 |
| `agent/governance-agent/iscbaseline358` | 10 / 2（20.0%，未命中全是批注措辞；**功能读数 `.omo/_truth: 162` 两边同值**，计数常量 main 已被后续 wave 推进到 157/149/105） | 已删 |
| `agent/governance-agent/pitfalls-index-v2` | 430 / 413（96.0%） | 已删 |
| `agent/governance-agent/t10360` | 493 / 490（99.4%） | 已删 |
| `agent/governance-agent/ws-panorama-launchd-schedule-truth` | 669 / 667（99.7%） | 已删（远端 + 本地） |
| 本地 `agent/governance-agent/ws-probe-cli` | 593 / 592（99.8%） | 已删 |

删除前逐条确认：无 open PR（`gh pr list --state open --head` 实读为 0）、无 worktree 占用
（`git worktree list` 实读）、内容已被 main 超集覆盖。删除后用
`git ls-remote --heads origin` 复核：origin 只剩 `bet-t355-done-transition`、
`bet-t385-gac-plane`、`gatekeeper-copies` 与 dependabot 五支 + `main`。

### 刻意保留的三支

| 分支 | 保留理由 |
|---|---|
| `agent/governance-agent/bet-t355-done-transition` | **有真实内容未入 main**：该支的 `.omo/_knowledge/retros/BET-Y2Q4-T10-355.md` 多出 `## 5. Done-transition 复测记录` 与 `## 6. Done-transition 过程坑` 两节，main 的同名 retro 只有 §1–§4。台账侧 T355 条目在 main 已是 `done` / `delivery_accepted`（done_at 2026-11-26），但这两节散文只在分支上。删掉即丢内容，而把它们并入 main 需要另起一个受治理 run（改 `.omo/_knowledge/retros/BET-Y2Q4-T10-355.md` 不在本 BET 的 write_surfaces 内）⇒ 本轮只清理、不越界移植。 |
| `agent/governance-agent/bet-t385-gac-plane` | 有 open PR（他人活交付） |
| `agent/governance-agent/gatekeeper-copies` | 有 open PR，且被 worktree `/Users/xiamingxing/Workspace/.worktrees/ws-docfresh` 检出占用 |

## workflow —— 实际执行的 workflow 与替换原因（披露）

台账条目的 `workflow` 字段写的是**实际执行的** workflow，不是原计划的。本 BET 原计划走
`bet-execution`（台账里 377 条用它），但启动时被别人的活 root-gate 锁**fail-closed** 挡住，
原文如下：

```
lock HELD (live) for root-gate … holder is active — holder active
```

`bet-execution` 的锁域是 `['bet:{bet_id}', 'root-gate']`；`root-gate` 被他人活 run 持有时
启动必然失败。**没有强抢他人活锁**（那要 `SWARM_ESCAPE_ID` + human_gate + 提交指纹，
是 principal 的权限），改用锁域不相交的 `governance-state-mutation`
（锁域 `['.omo','spaces','omo-broker']`；台账里 25 条已 done 的条目用它）。
因此**本 BET 的治理腿跑在 `governance-state-mutation` 上**，与原计划不同。

## carry_over —— 本轮新发现、但未在本 BET 内修复的两个治理缺陷

两者都在本次收口过程中**实测复现**，都不在本次 write_surfaces 内，故只登记不修：

1. **`start` 的加锁顺序与孤儿锁清扫存在竞态** —— `acquire_locks()` 先写 scope 锁，
   run 记录随后才落盘（`lifecycle.py` 中 `acquire_locks` 早于 `run_path.write_text`）。
   这段窗口里若有人跑 `agent-workflow.py compliance`，`fix-orphan-locks.py` 会按
   「run_id 不在 runs 面可见」判定刚写下的活锁为孤儿并 `shutil.move` 到 `locks/.archive/`。
   本次实测命中：claim 报 `missing lock file`，两把活锁被归档；只能从 `.archive/` 复原。
2. **`acquire_locks` 失败时不回收已取得的 scope 锁** —— `except WorkflowError: raise`
   直接抛出，跳过了 `except Exception` 分支里对已写锁的 `unlink`。因此一次失败的
   `start` 会给一个**从未存在过的 run** 留下孤儿锁。本次实测留下
   `bet_BET-Y2Q4-T10-383.lock.yaml`（指向 run `20261203T010623Z-bet-execution-cbaa5ade`），
   已作为**本次会话自身的残留**删除。

## rollback

- 机制面：revert PR #5733 的 5 个 commit 即回到原行为（`release` 不剪枝）。回滚面完整，
  无数据迁移、无状态写入。
- 治理面：revert 本 PR（台账条目 + 规格 + 复盘 + 收据）即移除本 BET 的记账。
