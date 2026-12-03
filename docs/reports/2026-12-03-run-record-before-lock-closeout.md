---
schema: md/v1
status: active
lifecycle: history
owner: governance-agent
last-reviewed: 2026-12-03
type: report
bet_id: BET-Y2Q4-T10-388
title: BET-Y2Q4-T10-388 收口收据 —— 「锁存在 ⇒ 持有者可见」成为生产者不变量
---

# BET-Y2Q4-T10-388 收口收据

本文件是 completion-evidence-matrix/v1 的 diff / rollback / tests / fresh_receipt /
live_canary / replay / cleanup 七项载体。

**两条腿**：

- 子模块腿（`projects/omo`，独立仓 `starlink-awaken/omostation-omo`）：PR **#269** squash
  合并为 `397992471e24e7381c271a02ca075838aa83618b`（合并时刻 `2026-12-03T04:08:26Z`），
  CI `lint` / `test` / `test-cov` 三 job 全绿。
- 主仓腿（`starlink-awaken/omostation`）：PR **#5754** squash 合并为
  `14b7f0dda36863500cc6167bbe9760673b8a8b1b`（合并时刻 `2026-12-03T04:24:46Z`），含 6 个 lane 单交的 commit：

  | commit | 类型 | 内容 |
  |---|---|---|
  | `999500c05` | `fix(governance)` | 清扫器增量职责：误归档检测（只读报告）+ 显式恢复开关 |
  | `a15f5fa9a` | `test(governance)` | 8 条新用例（含 1 条变异对照），17 条全绿 |
  | `b6d15422e` | `docs(spec)` | 规格 v1.0.0（`docs/superpowers/specs/2026-12-03-run-record-before-lock.md`） |
  | `0ef33787a` | `chore(ledger)` | 台账条目 `BET-Y2Q4-T10-388`（`accepted_specifications` 绑定 + 8 条写面 claim + `completion_evidence` 骨架） |
  | `47b6fcbb4` | `chore(state)` | affected-graph receipt + 2 条运行时派发记录 |
  | `af3ea529c` | `chore(submodule)` | `projects/omo` 指针 `5e53ac3f8` → `397992471e` |

**闭包权限声明**：本轮**没有闭任何在册债条**，未改动任何他人在册债条的 `lifecycle_state` /
`gate_level` / `severity` / `weight` / `evidence_refs`；未改门禁阈值；**未新增/删除任何
GaC 规则**（`gac_required` 26 → 26）；未新增 ADR；未新增脚本；**未新增** CI workflow
（只新增了既有 `tests/unit` 目录下一份用例，CI 既有批量目标 `python3 -m pytest tests/unit -q`
已覆盖它）；未改 claim 路径（`claim_run`）的写序；未改 `acquire_locks` 的活锁判定 / 僵尸接管 /
续期语义；**未改 386 已落地的孤儿判据**（只做增量职责）；未清理 `.archive/` 里的历史归档锁
（历史证据，不在本 BET 写面）；**未写并发会话的工作树**；**未 force-take 他人活锁**；不动
`projects/ecos` 子模块；不动机器级 launchd / crontab；本轮**未执行任何真实发布或真实迁移**。

## 交付面

| 件 | 仓 | 内容 |
|---|---|---|
| `src/omo/workflow/lifecycle.py` | omo | `start`：run 记录**先于**锁**原子**落盘；加锁失败 ⇒ 回收刚落盘的记录；`write_run` 改原子写（临时文件 + `os.replace`） |
| `tests/test_workflow_start_publication.py` | omo | A1–A3 的 5 条回归用例（在 `acquire_locks` **调用点**当场断言盘面；原子性用「patch `os.replace` 抛错 ⇒ 原内容存活」作行为断言） |
| `bin/gac/fix-orphan-locks.py` | 主仓 | 增量职责：`scan_misarchived_locks()`（只读检测）+ `restore_misarchived_locks()` + `--restore-misarchived [--apply]`（两道护栏：只恢复 TTL 仍有效的锁、不覆盖已被他人占用的 scope 路径）。**386 的孤儿判据一字未动** |
| `tests/unit/test_fix_orphan_locks.py` | 主仓 | 17 条（新增 8 条，含 1 条恢复护栏的变异对照） |
| `bin/_registry/scripts/governance/fix-orphan-locks.yaml` | 主仓 | 登记面描述与复核日期同步新职责与判据出处 |
| `projects/omo`（gitlink） | 主仓 | `5e53ac3f8` → `397992471e`（omo PR #269 的合并 commit） |
| `docs/superpowers/specs/2026-12-03-run-record-before-lock.md` | 主仓 | 规格 v1.0.0（H1–H5 / A1–A10 / 取舍小节） |
| `docs/plans/3y-bet-ledger.yaml` | 主仓 | 台账条目 `BET-Y2Q4-T10-388`（`accepted_specifications` 绑定 + 8 条写面 claim + `completion_evidence`） |
| `.omo/_knowledge/retros/BET-Y2Q4-T10-388.md` | 主仓 | 复盘（五问 + D2 净增减表） |
| 本文件 | 主仓 | 收据（evidence matrix 载体） |

## 口径 —— 收敛点在生产者，不在判据

清扫器的动作 = **把别人的锁撤走 = 接管 scope**。错误代价不对称：漏清只是让 scope 被挡久一点，
误清是**两条 run 同域并行**。386 因此把判据收紧成「只能对可证明已死的事实动手」。

但**判据只能猜窗口**。只要生产侧还是「先建锁、后写记录」，任何判据都只能猜：那把锁到底是
「持有者已死」还是「持有者还没被写出来」？⇒ 收敛点必须落在**生产者**：让
**「锁存在 ⇒ 持有者可见」**成为不变量。

| 判据 | 内容 | 依据 |
|---|---|---|
| 锁存在 ⇒ 持有者可见 | `start` 先**原子**发布 run 记录，再加锁 | 规格 H1 —— 一旦成立，**新旧两种孤儿判据**都判不出活锁 |
| 失败不留残迹 | 加锁失败 ⇒ 回收刚落盘的 run 记录 | 规格 H2 —— 否则留下「active 却无锁」的幽灵 run |
| 原子写 | `write_yaml_atomic`（临时文件 + `os.replace`） | 规格 H3 —— 读侧永远看到完整记录 |
| 既有不变量不破 | `lock_scope_object_present` 依赖的是 **claim 路径**（`claim_run`：先加锁、后写记录）的顺序，**不是** `start` 的 scope 锁顺序 ⇒ 本轮不动 claim 路径 | 规格 H4 |
| 误归档判定（增量） | 归档面里有锁 **且** 其 run 记录存在 **且** `status == active` ⇒ 才算误归档；证明不了就不认 | 规格 A6 —— fail-closed |
| 恢复护栏 | 只恢复 TTL 仍有效的锁；**不覆盖**已被他人占用的 scope 路径 | 规格 A6 —— 恢复动作不得制造第二次误伤 |

## diff —— 净增减

| 口径 | 数值 |
|---|---|
| 主仓 PR #5754（`git diff --stat 26954c601...af3ea529c`） | 9 个文件，**+658 / −5** |
| 子模块腿（omo `5e53ac3f8 → 397992471e`） | 2 个文件，**+224 / −7** |
| GaC 规则 | **+0**（`gac_required` 26 → 26） |
| ADR | **+0** |
| 脚本 | **+0**（改的是既有 `bin/gac/fix-orphan-locks.py`） |
| 代码行净值 | +882 / −12 ⇒ **净 +870** |

净增行里 **72% 在测试与文档**（+637），生产代码净增 **+245** 行（主仓 +125 / 子模块 +20），
其中主仓那 +125 行是**增量职责**，386 的孤儿判据**未改一行**。

## rollback —— 怎么退回去

| 面 | 回退方式 |
|---|---|
| omo 腿 | `git revert 397992471e`（子模块仓）⇒ 恢复「先锁后记录 + 非原子写」的旧序。**注意**：回退会重新打开「活锁无主」窗口（判据侧已 fail-closed，但旧判据仍会误伤） |
| 主仓腿 | `git revert 14b7f0dda36863500cc6167bbe9760673b8a8b1b` ⇒ 清扫器回到「只有孤儿判据」的状态（386 的判据仍在，误归档检测/恢复消失）。**不影响生产侧不变量**（那在 omo 仓） |
| 指针 | 主仓 revert 时 `projects/omo` 一并回到 `5e53ac3f8`；若只想退指针不退代码，可单独 revert gitlink 那一个 commit |
| 台账 | `docs/plans/3y-bet-ledger.yaml` 里把 `BET-Y2Q4-T10-388` 的 `status` 改回 `in_progress` 并清 `completion_evidence` |

回退的**影响面**：恢复旧序后，「活锁被误归档 ⇒ 两 run 同域并行」的风险重新出现，
但**本轮不产生任何数据迁移**，没有需要回滚的运行态数据面。

## tests —— 用例与变异对照

**主仓新用例**（CI 调用方式复现）：

```
$ uv run --with pyyaml --with pytest --with pytest-timeout \
    python -m pytest tests/unit/test_fix_orphan_locks.py -q
→ 17 passed in 0.08s
```

**子模块腿**：

```
$ cd projects/omo && PYTHONPATH="$PWD/src:$PWD" uv run --no-project \
    --with pytest --with pyyaml --with pydantic pytest \
    tests/test_workflow_start_publication.py tests/test_workflow_locks.py -q
→ 74 passed, 2 warnings in 1.56s   （69 条既有 + 5 条新增）
```

**变异对照**（判据对自己的有效性有牙齿）：

| 变异体 | 实测 | 被谁抓住 |
|---|---|---|
| 去掉活性判据（只看 run 记录可见性） | 变异体把活锁判成孤儿，生产实现不判 | `test_mutation_removing_liveness_guard_is_detected`（386） |
| 去掉文件名主干回退 | 变异体把半写 run 记录的锁判成孤儿，生产实现不判 | `test_mutation_removing_filename_stem_fallback_is_detected`（386） |
| 去掉恢复的两道护栏（TTL + 占用路径） | 变异体把过期锁恢复回去、覆盖别人已占用的 scope 路径，生产实现不恢复 | `test_mutation_removing_restore_guards_is_detected`（388） |

**台账闸门**：

```
$ python3 bin/plan/bet-ledger.py lint
→ OK -- 634 bets, 17 tracks, no errors

$ python3 bin/plan/bet-ledger.py verify BET-Y2Q4-T10-388 --execute
→ 两条 verify 命令全绿（74 passed / 17 passed）
```

## live_canary —— 同一测量点，新旧生产者对照

测量点 = **`acquire_locks` 返回的那一刻**（锁已在盘上；旧生产者此时记录还没写）。
在那一刻分别用**旧清扫器**（pre-386，90 行，唯一依据 = 「run 记录不可见 ⇒ 孤儿」）与
**新清扫器**（T388）扫同一棵 fixture 树。

复现命令（产物落在 `/tmp/t388-canary/`，非交付物）：

```
$ python3 /tmp/t388-canary/canary_ab.py
```

实测读数：

```
=== 旧生产者 (omo 388 合并前, 先锁后记录) ===
  锁创建那一刻 run 记录已发布? False
  old_pre_386  orphan_count = 1        ← 活锁被误判成孤儿
  new_t388     orphan_count = 0
=== 新生产者 (omo 388 合并后, 先记录后锁) ===
  锁创建那一刻 run 记录已发布? True
  old_pre_386  orphan_count = 0        ← 误伤通道被生产者不变量关掉
  new_t388     orphan_count = 0
```

**这是本 BET 的核心读数**：

1. 旧生产者 + 旧清扫器 = **活锁被误判成孤儿**（这正是 386 要防的伤害）；
2. 新生产者 + **旧清扫器** = 0 ⇒ 生产侧不变量一旦成立，**连尚未收敛到新清扫器的并发会话
   工作树也不会再误伤活锁** ⇒ 本 BET 的价值**不依赖对方工作树的收敛速度**；
3. 新生产者 + 新清扫器 = 0 ⇒ 两道防线叠加后仍然无孤儿。

## fresh_receipt —— 本轮新生成的面

| 面 | 读数 |
|---|---|
| affected-graph 收据 | `receipt_hash = 2812d0d7687d4269e525aa555764bc5f2b45fb67b9ffa89cbce8fc2107b02fa7`，`changed_projects = [omo, workspace-root]`，`layer_contract_digest = 39440a4cf42563c093164c1686733fcd893eead4f0734318d6c7d8a23110b3b8`；本轮在交付面**重跑**（`--output .omo/receipts/recheck-…json`），`receipt_hash` 与交付时**逐字节一致**（可复现），重跑产物已删除 |
| 子模块指针可达性 | pre-push 的 `submodule-reachability` gate 实跑 PASS（121s，自报「slow, 建议下沉 CI」）；omo `origin/main` = `397992471e` |
| lane 隔离 | 6 个 commit 各自单 lane：`governance_code` / `code` / `docs` / `docs_data` / `governance_state` / `submodule_pointer`；`change-lane-check` 逐次 PASS |

## replay —— 复盘

`.omo/_knowledge/retros/BET-Y2Q4-T10-388.md`（五问齐全 + D2 净增减表）。

## cleanup —— 残留处置

| 项 | 处置 |
|---|---|
| 主仓 worktree `/Users/xiamingxing/ws-bet-y2q4-t10-388-lock-publication` | 合并后由 `gac-worktree.sh release` 释放 |
| 主仓分支 `agent/governance-agent/bet-y2q4-t10-388-lock-publication` | 合并后删除（无未推送提交） |
| claim `bet-y2q4-t10-388-lock-publication.json` | 已清 |
| `.omo/_delivery/agent-workflows/locks/.archive/` 里的历史归档锁（复盘时刻 20 把） | **不动** —— 历史证据，不在本 BET 写面（规格「不做」条目） |
| 本轮持有的工作流锁（`bet:BET-Y2Q4-T10-388`、`root-gate`、8 条 `path:*`） | 由 `agent-workflow.py closeout` 释放 |
| canonical 的 `projects/omo` 检出 | **已对齐**：canonical `main` 快进到 `14b7f0dda`，`projects/omo` 检出 `397992471e`（= 合并后的生产者）；`git submodule update --init --no-fetch projects/omo` 实跑，随后 `git status --short -- projects/omo` 为空（检出与 pin 一致） |

## 残留（不在本 BET 写面内，如实披露）

收口时刻（合并后）对全部工作树**重新实测**（`wc -l bin/gac/fix-orphan-locks.py` +
`git ls-tree HEAD projects/omo` + 子模块检出 HEAD）：

| 工作树 | 清扫器行数 | omo pin（HEAD gitlink） | omo 实际检出 | 判读 |
|---|---|---|---|---|
| `studio-address-reconcile` | 90 | `522764f4` | `522764f` | 旧生产者 + 旧判据 |
| `ws-bet-y2q4-t10-382` | 90 | `522764f4` | `522764f` | 旧生产者 + 旧判据 |
| `ws-bet-y2q4-t10-384` | 90 | `522764f4` | `522764f` | 旧生产者 + 旧判据 |
| `ws-bet-t384-gac-plane` | 90 | `522764f4` | `522764f` | 旧生产者 + 旧判据 |
| `ws-a9-run-budget` | 90 | `c11b6dbb` | `c11b6db` | 旧生产者 + 旧判据 |
| `ws-docfresh` | 186 | `5e53ac3f` | `522764f` | 386 判据 + **检出比自身 pin 还旧** |
| `ws-bet-y2q4-t10-388-lock-publication`（本轮） | 311 | `39799247` | `3979924` | 新判据 + 新生产者 |

1. **5 棵并发会话的工作树仍带 90 行 pre-386 清扫器**（复盘稿记的是 4 棵 —— 收口时刻多出
   `ws-bet-y2q4-t10-384`；工作树集合在复盘与收口之间被并发会话各自合并/释放，**以收口时刻的
   实测为准**）。复盘稿「2 棵工作树根本没有这个脚本」的说法**在收口时刻已被推翻**：逐棵
   `wc -l` 实测，6 棵并发树**都有**脚本（5×90 行 + `ws-docfresh` 186 行），差别只在行数。
   本轮**不写它们**（会把 `bin/**` / `projects/**` 的 required 判据拉进对方的
   `verify --from-diff`，打断其 closeout）。live_canary 第 2 条读数说明：**只要它们的
   `projects/omo` 更新到 `397992471e`，旧清扫器也不会再误伤** ⇒ 收敛只需它们各自合并 main。
2. **`ws-docfresh` 的检出比它自己的 pin 还旧**（pin `5e53ac3f` / 检出 `522764f`）⇒ 它执行的是
   pre-386 生产者；同样只需各自合并 main 即可收敛。
3. **归档面 4 把 TTL 仍有效的锁是失败 start 的无主锁**（run 记录与 start 事件双双不存在），
   **不是误归档** ⇒ 归档它们是对的；本轮新增的「误归档检测」对它们**不会**误报
   （判据要求持有者 run 仍 `active`）。
4. **canonical 运行时已收敛并实测**：新清扫器对 canonical 活锁面实跑（只读 dry-run，
   `python3 bin/gac/fix-orphan-locks.py --registry "$PWD/.omo"`）：
   `orphan_count = 0`、`misarchived_count = 0` ⇒ 运行时侧既无残留孤儿，也无「持有者仍 active
   却被归档」的锁。

## 预存失败与归属判据（本地门禁读数）

`tests/test_sovereignty_replay.py` 的 15 条失败是**预存**：把 `lifecycle.py` 还原成
`git show HEAD:src/omo/workflow/lifecycle.py`（未改动的版本）重跑，**同样 15 failed /
10 passed** ⇒ 成因是本地 ecos pin（`0785cc59`）与 CI 固定的 ecos（`e3a14731c40c`）不同，
与本改动无关。

`make gac-local-gate` 在本机 canonical 上同样 FAIL ⇒ 本地门禁红**不是本轮引入**；
判据是「同一命令在 canonical 上取基线」，不是「本分支红就算我的锅」。

收口时刻逐项归属（两侧同一命令、同一时刻）：

| 检查项 | canonical | 本轮 worktree | 归属 |
|---|---|---|---|
| `check-work-landed` | FAIL | FAIL | **预存** —— 报的是 `sha:aa58486cb` / `sha:ead9c1fe6` 两条未落地 ref（age 7.9 天），与 T382 收口时记的是同两条；对应 run 记录早于本 BET |
| `check-governance-ratio` | FAIL | FAIL | **预存** —— 读 `.omo/_delivery` 运行台账（ratio 超 0.4 上限、`has_human_approval=false`）；脚本不引用本轮改动的任何文件 |
| `check-evidence-freshness` | FAIL | FAIL | **预存** —— 读 `.omo/_delivery/evidence-smoke`（2026-12-01 分 74.0 < 90 下限）；与本 diff 无关 |
| `omo-state-write-guard` | PASS | FAIL | **测量装置缺失** —— 本 worktree 的 `projects/runtime` 子模块**未初始化**，`write-owners.yaml` 声明的写者 `projects/runtime/src/runtime/scheduler.py` 读不到 ⇒ 判据在 worktree 面失效；canonical 同一子模块已检出故 PASS |
| `agent-workflow-status` / `governance-evolution-packages` | WARN | WARN | **共享状态面** —— 读 `.omo/_delivery` 运行态，与本 diff 无关；本 run 收口后 `active_runs` 回落 |

⇒ 4 个 FAIL 项里 3 个在 canonical 上同样红（预存），第 4 个是 worktree 子模块未初始化造成的
测量装置缺失；**没有一项由本轮改动引入**。CI 侧同一套治理检查在完整检出环境
（`submodules: recursive`）下由 `governance-verify` job 实跑，PR #5754 全绿。

**收口腿的 verify 读数**（`agent-workflow.py verify <run-id> --file <8 条交付面> --execute`）：

```
[PASS] doc-ssot-lint
[PASS] ssot-guardian
[FAIL] gac-local-gate              ← 上表已逐项归属
[PASS] doc-claims-check
[PASS] project-code-and-submodule-coverage
```
