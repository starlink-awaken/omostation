---
schema: md/v1
status: active
lifecycle: history
owner: governance-agent
last-reviewed: 2026-12-03
type: report
bet_id: BET-Y2Q4-T10-386
title: BET-Y2Q4-T10-386 收口收据 —— 孤儿锁判据只对「可证明已死」的锁动手
---

# BET-Y2Q4-T10-386 收口收据

本文件是 completion-evidence-matrix/v1 的 diff / rollback / tests / fresh_receipt /
live_canary / replay / cleanup 七项载体。

**两条腿**：

- 子模块腿（`projects/omo`，独立仓 `starlink-awaken/omostation-omo`）：PR **#267** squash
  合并为 `5e53ac3f8342894fbfb1906fcf7a7594fa598ff4`（= omo `origin/main` tip）。
- 主仓腿（`starlink-awaken/omostation`）：PR **#5746** squash 合并为
  `39b6e169a936c8d6fb9bb4254e1513dfd7044d49`（合并时刻 `2026-12-03T02:38:23Z`），
  含 4 个 lane 单交的 commit：

  | commit | 类型 | 内容 |
  |---|---|---|
  | `658b4baa4` | `fix(governance)` | 孤儿锁判据收紧（清扫器 + 其登记面） |
  | `e56e26438` | `test(governance)` | 9 条回归用例（A3–A6 + 两条变异对照） |
  | `78ed5dd38` | `docs(plans)` | 规格 v1.0.1 + 台账条目 |
  | `ecf7090cf` | `chore(gitlink)` | `projects/omo` 指针 `522764f` → `5e53ac3` |

**闭包权限声明**：本轮**没有闭任何在册债条**，未改动任何他人在册债条的 `lifecycle_state` /
`gate_level` / `severity` / `weight` / `evidence_refs`；未改门禁阈值；**未新增/删除任何
GaC 规则**（`gac_required` 26 → 26）；未新增 ADR；未新增脚本；**未新增** CI workflow
（只新增了既有 `tests/unit` 目录下一份用例，CI 既有批量目标 `python3 -m pytest tests/unit -q`
已覆盖它）；未改 `start` 的写序；未改 `acquire_locks` 的活锁判定 / 僵尸接管 / 续期语义；
未做 run 记录的原子写改造；未清理 `.archive/` 里的 12 把历史归档锁（历史证据，不在本 BET
写面）；**未 force-take 他人活锁**；不动 `projects/ecos` 子模块；不动机器级 launchd /
crontab；本轮**未执行任何真实发布或真实迁移**。

## 交付面

| 件 | 仓 | 内容 |
|---|---|---|
| `src/omo/workflow/lifecycle_locks.py` | omo | 回滚集合在**任何**失败路径上统一回收本次**新建**的锁（去掉 `except WorkflowError: raise` 这条跳过回滚的分支）；续期分支不在回滚集合内 |
| `tests/test_workflow_locks.py` | omo | A1 真实入口回归用例（含「对方锁不受影响」断言）+ A2 既有契约保持绿 |
| `bin/gac/fix-orphan-locks.py` | 主仓 | 孤儿判据收紧：文件名主干回退 + 活性判据（`--heartbeat-stale-seconds` 默认 14400） |
| `tests/unit/test_fix_orphan_locks.py` | 主仓 | 9 条：A3 半写保护 / A4 活锁保护 / A4b TTL 过期≠已死 / A5 真孤儿 + 不可归属 / A6 幂等与 JSON 兼容 / A7 两条变异对照 |
| `bin/_registry/scripts/governance/fix-orphan-locks.yaml` | 主仓 | 登记面描述与复核日期同步新判据 |
| `projects/omo`（gitlink） | 主仓 | `522764f` → `5e53ac3`（reachability gate PASS：1 gitlink, changed-from origin/main） |
| `docs/superpowers/specs/2026-12-03-lock-lifecycle-convergence.md` | 主仓 | 规格 v1.0.1（H1–H5 / A1–A9 / 取舍小节） |
| `docs/plans/3y-bet-ledger.yaml` | 主仓 | 台账条目 `BET-Y2Q4-T10-386`（`accepted_specifications` 绑定 + 8 条写面 claim + `completion_evidence`） |
| `.omo/_knowledge/retros/BET-Y2Q4-T10-386.md` | 主仓 | 复盘（五问 + D2 净增减表） |
| 本文件 | 主仓 | 收据（evidence matrix 载体） |

## 口径 —— 「把别人的锁撤走」的错误代价是不对称的

清扫器的动作 = 接管 scope。漏清只是让 scope 被挡久一点；误清是**两条 run 同域并行**。
所以判据必须是 `lock_scopes_past_expiry()` 的镜像：那边「不能证明过期就不放行别人接管」，
这边「不能证明死亡就不归档别人的锁」。

| 判据 | 内容 | 依据 |
|---|---|---|
| run 记录不可见 | `lock.run_id` ∉ (可解析 run_id 集合 ∪ run 记录**文件名主干**集合) | 规格 H2 —— run 记录文件名就是 `<run_id>.yaml`，文件名主干是不依赖解析的持有者证据 |
| 锁可证明已死 | `expires_at` 已过期 **且**（心跳缺失 **或** 心跳 > 4h 陈旧阈值） | 规格 H3 —— TTL 过期 ≠ 持有者已死；对齐 omo 侧 `_HEARTBEAT_STALE_SECONDS = 14400` |
| 不可归属（无 `run_id`） | 一律归档 | 规格 H4 —— 活的持有者必带 `run_id`，且 `release_locks` 按 `run_id` 匹配 ⇒ 这种锁永远不会被正常释放 |

## tests —— 用例与变异对照

**主仓新用例**（CI 调用方式复现）：

```
$ uv run --with pyyaml --with pytest --with pytest-timeout \
    python -m pytest tests/unit/test_fix_orphan_locks.py -q
→ 9 passed in 0.07s
```

**子模块锁套件**：

```
$ cd projects/omo && PYTHONPATH="$PWD/src:$PWD" uv run --no-project \
    --with pytest --with pyyaml --with pydantic pytest tests/test_workflow_locks.py -q
→ 69 passed, 2 warnings in 1.55s
```

**变异对照**（判据对自己的有效性有牙齿）：

| 变异体 | 实测 | 被谁抓住 |
|---|---|---|
| 去掉活性判据（只看 run 记录可见性） | 变异体把活锁判成孤儿，生产实现不判 | `test_mutation_removing_liveness_guard_is_detected` |
| 去掉文件名主干回退 | 变异体把半写 run 记录的锁判成孤儿，生产实现不判 | `test_mutation_removing_filename_stem_fallback_is_detected` |
| 复原 | 9 passed | — |

**台账闸门**：

```
$ python3 bin/plan/bet-ledger.py lint
→ OK -- 632 bets, 17 tracks, no errors

$ python3 bin/plan/bet-ledger.py verify BET-Y2Q4-T10-386 --execute
→ 两条 verify 命令全绿（69 passed / 9 passed）
→ D0: 6 条写面 [OK]（root index），2 条（retro / 收据）当时尚未入库 → 本 PR 补齐
```

**CI 读数（PR #5746）**：**20 passed / 2 skipped / 0 failed**。其中
`Root judge batch (shadow tier)` 实跑 `python3 -m pytest tests/unit -q --timeout=600`
⇒ **3240 passed / 51 failed / 66 skipped**；本轮新增的
`tests/unit/test_fix_orphan_locks.py` **不在失败名单里** ⇒ 9 条新用例在 CI 上通过。
（保留：该步是 shadow 档 `continue-on-error: true` ⇒ 新用例在 CI 上**跑但不阻断**。）

## live_canary —— 旧清扫器 vs 新清扫器，同一棵 fixture 树

用**两份真实生产脚本**（旧 = canonical 的 pre-fix 版，新 = PR #5746 的版）跑同一棵
fixture 树（`.omo/_delivery/agent-workflows/{locks,runs}` 三种形态）：

| 形态 | 锁状态 | 旧判据 | 新判据 |
|---|---|---|---|
| `beta_window.lock.yaml` | 未过期 + 心跳新鲜，**run 记录还不存在**（`start` 写序窗口） | **判成孤儿 ⇒ 会被归档** | 不是孤儿 ✅ |
| `beta_halfwritten.lock.yaml` | TTL 过期 + 心跳陈旧，但 run 记录**半写损坏** | **判成孤儿 ⇒ 会被归档** | 不是孤儿 ✅（文件名主干回退） |
| `beta_dead.lock.yaml` | TTL 过期 + 心跳陈旧 + 无 run 记录 | 判成孤儿 ✅ | 判成孤儿 ✅（`reason=run_record_absent`） |

实测读数：

```
=== OLD sweeper (canonical, pre-fix) ===
orphan_count = 3
  - beta_dead.lock.yaml
  - beta_halfwritten.lock.yaml
  - beta_window.lock.yaml
=== NEW sweeper (PR #5746) ===
orphan_count = 1
  - beta_dead.lock.yaml run_record_absent
```

**旧判据会归档两把活锁，新判据只归档那把真正死掉的锁。** 这就是本 BET 的核心读数，
也是「归档 = 接管 scope，所以只能对可证明的事实动手」这条口径的实证。

## fresh_receipt —— 本轮新生成的面

| 面 | 读数 |
|---|---|
| affected-graph 收据 | `receipt_hash = 2812d0d7687d4269e525aa555764bc5f2b45fb67b9ffa89cbce8fc2107b02fa7`，`changed_projects = [omo, workspace-root]`，`layer_contract_digest = 39440a4cf42563c093164c1686733fcd893eead4f0734318d6c7d8a23110b3b8`；本轮在交付面重跑，hash 与交付时**逐字节一致**（可复现） |
| 子模块指针可达性 | `submodule-reachability: PASS (1 gitlinks, source=worktree, mode=changed-from origin/main)`；omo `origin/main` = `5e53ac3`，旧 pin `522764f` 是其祖先 |
| lane 隔离 | 4 个 commit 各自单 lane：`governance_code` / `code` / `docs+docs_data` / `submodule_pointer`；`change-lane-check --staged` 逐次 PASS |

## replay —— 复盘

`.omo/_knowledge/retros/BET-Y2Q4-T10-386.md`（五问齐全 + D2 净增减表）。

## cleanup —— 残留处置

| 项 | 处置 |
|---|---|
| 主仓 worktree `/Users/xiamingxing/ws-bet-y2q4-t10-386-lock-lifecycle` | 合并后由 `gac-worktree.sh merge` 释放（目录已删） |
| 主仓分支 `agent/governance-agent/bet-y2q4-t10-386-lock-lifecycle` | 已删（`Deleted branch ... (was ecf7090cf)`，无未推送提交） |
| claim `bet-y2q4-t10-386-lock-lifecycle.json` | 已清 |
| 收据腿 worktree `bet-y2q4-t10-386-evidence` | 本 PR 合并后释放 |
| `.omo/_delivery/agent-workflows/locks/.archive/` 里的 12 把历史归档锁 | **不动** —— 历史证据，不在本 BET 写面（规格「不做」条目） |
| 本轮持有的工作流锁（`bet:BET-Y2Q4-T10-386`、`root-gate`、8 条 `path:*`） | 由 `agent-workflow.py closeout` 释放 |

## 预存失败与归属判据（本地门禁读数）

`make gac-local-gate` 在**本轮 worktree**里报 `FAIL | 2 SOFT WARN`
（`agent-workflow-status: active_runs=1` 与
`concurrent-write-drift: .omo/state/system.yaml`），在 **canonical 工作区**同一命令同样
报 `FAIL`（`agent-workflow-status: active_runs=1` 与
`governance-evolution-packages: packages ok=false`）。⇒ 本地门禁红**不是本轮引入**的；
判据是「同一命令在 canonical 上取基线」，不是「本分支红就算我的锅」。

`ssot-guardian` 在 worktree 里额外报 `task_count_drift`：它读 system.yaml 走 state 根、
数任务却数 worktree 的 `.omo/tasks` 检出快照 ⇒ 两侧不同根必然漂移；canonical 同一命令
**PASS** ⇒ worktree 测量装置的口径问题，与本 diff 无关。

`submodule-pointer-transaction.sh` 在「正要 bump」这个时刻必然中止（它内部 `set -e` 调
`ssot-guardian`，而 `submodule_pointer_drift` 比的是物理检出 HEAD 而非 index pin）⇒ 本轮
按该脚本**自己文档化的手动 bump 路径**（`git add projects/omo` + commit）执行，
**未绕任何钩子**：pre-commit 的 `change-lane-check` 实跑并 PASS。
