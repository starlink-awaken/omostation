---
schema_version: specification/v1
spec_version: 1.0.1
title: 锁生命周期收敛 —— start 写序竞态 + acquire_locks 失败泄漏（活锁被误归档 / 无主锁残留）
bet_id: BET-Y2Q4-T10-386
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-03
---

# 规格 — 锁生命周期收敛（BET-Y2Q4-T10-386）

## 背景

上一轮 `BET-Y2Q4-T10-383` 收口时实测到两个治理缺陷，只登记未修（见该 BET 收据
`docs/reports/2026-12-02-release-branch-prune-noop-closeout.md` §carry_over）。两者都落在
「工作流锁」这一层，且互相耦合：**一个制造无主锁，一个让清扫器误伤活锁**。

### 缺陷 1：`start` 先写锁、后写 run 记录 ⇒ 活锁可能被归档

`projects/omo/src/omo/workflow/lifecycle.py`：

```
:1202   record["locks"] = acquire_locks(registry, plan["lock_scopes"], run_id, ...)
:1203-1205   run_dir = run_state_dir(registry); run_dir.mkdir(...)
:1206   run_path.write_text(yaml.safe_dump(record, ...))   # 注释自称 non-atomic-write / audit-exempt
```

锁文件在 `:1202` 就落盘，run 记录在 `:1206` 才落盘。中间这段窗口里，锁是活的，
但**读侧看不到它的持有者**。读侧的孤儿判据是：

```
bin/gac/fix-orphan-locks.py:47    if lock_run_id and lock_run_id in run_ids: continue
```

`run_ids` 来自 `_load_run_ids()`（`:17-29`），它对**解析失败**的 run 文件 `except: continue`
—— 而 `:1206` 的写入是非原子的，半写的 run 文件解析失败 ⇒ 该 run 的 id 不在可见集合里
⇒ 它的锁被判成孤儿。

而这个清扫器是**自动带 `--apply` 跑的**：

```
projects/omo/src/omo/workflow/diagnostics.py:460  _auto_fix_orphan_locks(registry)
:468      [sys.executable, str(fix_script), "--apply", "--registry", ...]
:482      compliance_report() 的第一行就调它
```

即：**任何一次 `agent-workflow.py compliance` 都会把「它认为的孤儿锁」`shutil.move` 到
`locks/.archive/`**（`fix-orphan-locks.py:62`）。活锁被归档 ⇒ 同 scope 的第二个 run 得以
进入 ⇒ 两条 run 同时在同一路径上工作（隔离失效），持锁方后续 claim 报「missing lock file」。

上一轮实测命中过这个形状（两把活锁被归档，只能从 `.archive/` 复原）。

### 缺陷 2：`acquire_locks` 在 `WorkflowError` 上跳过回滚 ⇒ 无主锁残留

`projects/omo/src/omo/workflow/lifecycle_locks.py`（修复前的原始形态）：

```python
    except WorkflowError:
        raise                 # ← 直接抛出，跳过下面的回滚
    except Exception:
        for path in acquired_paths:
            path.unlink(missing_ok=True)
        raise
```

撞活锁走的**正是** `WorkflowError`（`lifecycle_locks.py:254` 的 `raise WorkflowError(... "lock HELD (live) ...")`，
而 `WorkflowError` 是 `RuntimeError` 子类，`core.py:75`）。所以「先加锁、后撞车」时，
本次已经写下的锁留在盘上；而失败的 `start` 压根没写 run 记录 ⇒ 这把锁**没有任何持有者**。

这不是一次性事故。仓内 `.omo/_delivery/agent-workflows/locks/.archive/` 现存 **12 把**
`bet_BET-Y2Q4-T10-*.lock.yaml`：

| run | 归档时间 |
|---|---|
| `bet_BET-Y2Q4-T10-231` | 2026-10-06 |
| `bet_BET-Y2Q4-T10-249` | 2026-10-13 |
| `bet_BET-Y2Q4-T10-253` | 2026-10-19 |
| `bet_BET-Y2Q4-T10-348` | 2026-11-22 |
| `bet_BET-Y2Q4-T10-349` | 2026-11-22 |
| `bet_BET-Y2Q4-T10-357` | 2026-11-26 |
| `bet_BET-Y2Q4-T10-364` | 2026-11-27 |
| `bet_BET-Y2Q4-T10-370` | 2026-11-29 |
| `bet_BET-Y2Q4-T10-372` | 2026-11-29 |
| `bet_BET-Y2Q4-T10-382` | 2026-12-02 |
| `bet_BET-Y2Q4-T10-383` | 2026-12-03 09:06 |
| `bet_BET-Y2Q4-T10-385` | 2026-12-03 09:37（并发会话，同一形状） |

最后一把是**本轮开工前 20 分钟**由另一个并发会话留下的 —— 缺陷还在持续制造垃圾。

### 危害：两者耦合，清扫器是唯一自愈通道，而清扫器本身会误伤

- 缺陷 2 造出**无主锁**：它没有 run 记录，但在 TTL（默认 24h）内会被判成 live，
  挡住后续同 scope 的 run；
- 想清掉它，只能靠清扫器 —— 而清扫器正是缺陷 1 的误伤源。

⇒ 只修其一都不闭环：**只修清扫器**，无主锁仍会被误判成「刚写下的活锁」而滞留；
**只修 `acquire_locks`**，清扫器仍能归档真实的活锁。

## 假设

- **H1（根因侧）**：`acquire_locks` 失败时，本次**新建**的锁必须随失败一起回收；
  锁的**续期**（同一 run 重复申请同一 scope）不得被回收 —— 那是本 run 早已持有的锁，
  释放它会反向拆掉已隔离好的路径（既有契约 `test_acquire_partial_failure_keeps_same_run_existing_lock`
  已钉住这一点）。
- **H2（防线侧）**：孤儿判据不能只看「run 记录可见与否」。run 记录的**文件名就是
  `<run_id>.yaml`** ⇒ 文件名主干本身就是一条不依赖解析的持有者证据；半写/损坏的 run 文件
  不应让自己的锁变成孤儿。
- **H3（活性侧）**：锁文件自带 `expires_at` / `last_heartbeat`。清扫器只有在能**证明**这把锁已经死了
  的时候才归档它 —— 与 `lock_scopes_past_expiry()` 的 fail-closed 同构（那边是「不能证明过期就不放行
  别人接管」，这边是「不能证明死亡就不归档别人的锁」）。判据：锁**不可归档** ⇔ `expires_at` 解析得出
  且未过期 **或** `last_heartbeat` 在陈旧阈值（默认 4 小时，对齐 omo 侧
  `lifecycle_locks._HEARTBEAT_STALE_SECONDS = 14400`）之内。
  「TTL 过期」不等于「持有者已死」：长跑 run 的锁 TTL 到期后仍持有心跳 —— 只看 `expires_at` 会误杀它，
  与 PITFALL-COO-008 记的「心跳闲置一小时的活 run 被判成僵尸，29 条里 22 条」是同一类错判，
  只是方向相反。
- **H4（既有行为不宽化）**：已被判定为孤儿的锁必须照旧被归档，清扫能力不得因为收紧而失效。
  两条归档入口：(a) 锁**不可归属**（没有 `run_id`）—— 活的持有者写出的锁必带 `run_id`
  （`acquire_locks` 的 payload 第一字段），所以这种锁不可能属于任何活 run，且 `release_locks`
  按 `run_id` 匹配 ⇒ 永远不会被正常释放；它也不是「刚写下、run 记录还没落盘」窗口的形态
  （那个窗口的锁带完整 `expires_at`）；(b) run 记录不可见 **且** 锁可证明已死
  （`expires_at` 已过期 **且** 心跳缺失或陈旧）。
- **H5（自证）**：两处修复各自都要有**变异对照** —— 回退修复后用例必须变红。

## 验收

- **A1（子模块 · 根因）**：`acquire_locks` 在第二个 scope 撞活锁时，第一个 scope 本次**新建**的锁
  被回收；对方的锁不受影响。
- **A2（子模块 · 不放宽）**：既有契约 `test_acquire_partial_failure_keeps_same_run_existing_lock`
  （续期锁不得被反向拆掉）保持绿。
- **A3（主仓 · 半写保护）**：run 记录文件存在但内容损坏（半写）⇒ 该锁**不是**孤儿。
- **A4（主仓 · 活锁保护）**：run 记录不存在，但锁 `expires_at` 未过期 ⇒ 该锁**不是**孤儿。
- **A4b（主仓 · TTL 过期 ≠ 持有者已死）**：run 记录不存在，锁 `expires_at` 已过期但 `last_heartbeat`
  在陈旧阈值之内 ⇒ 该锁**不是**孤儿。
- **A5（主仓 · 既有行为）**：run 记录不存在，锁 `expires_at` 已过期且心跳缺失或陈旧 ⇒ 是孤儿 ⇒ 被归档；
  不可归属（无 `run_id`）的锁照旧被归档。
- **A6（主仓 · 幂等与 JSON 兼容）**：`--dry-run` 的 JSON 结构不破（新增字段只增量），
  `--apply` 仍然把孤儿锁移入 `locks/.archive/`。
- **A7（变异自证）**：去掉活性判据（改为只看 run 记录可见性）⇒ A4 / A4b 红；去掉文件名主干回退 ⇒ A3 红；
  复原 ⇒ 绿。
- **A8（CI 可见性）**：新增的主仓用例必须被某个 CI 的**可执行** pytest 目标覆盖
  （`governance-check.yml` 的目录级批量目标 `python3 -m pytest tests/unit -q` 已在位），
  且子模块用例随子模块 CI 的 `pytest tests/` 一起跑。
- **A9（治理链闭合）**：台账条目 `done` + `completion_evidence` 齐备、`retro` 五问齐全、
  workflow `closeout` 留痕。

## 交付形态（跨两个仓）

### 子模块仓 `projects/omo`（独立仓 `starlink-awaken/omostation-omo`）

| 件 | 内容 |
|---|---|
| `src/omo/workflow/lifecycle_locks.py` | 回滚集合在**任何**失败路径上统一回收本次新建的锁（去掉 `except WorkflowError: raise` 这条跳过回滚的分支） |
| `tests/test_workflow_locks.py` | A1 的真实入口回归用例（含「对方锁不受影响」断言） |

### 主仓 `starlink-awaken/omostation`

| 件 | 内容 |
|---|---|
| `bin/gac/fix-orphan-locks.py` | 孤儿判据收紧：可见 run 集合回退到**文件名主干**（H2）+ 锁**活性判据**（H3，未过期或心跳未陈旧 ⇒ 不归档） |
| `tests/unit/test_fix_orphan_locks.py` | A3–A5、A7 的判据回归用例 |
| `bin/_registry/scripts/governance/fix-orphan-locks.yaml` | 脚本登记面：判据语义变了，描述与复核日期同步 |
| `projects/omo`（gitlink） | 指针 bump：`522764f` → `5e53ac3`（子模块 PR #267 squash 合并） |
| `docs/superpowers/specs/2026-12-03-lock-lifecycle-convergence.md` | 本规格 |
| `docs/plans/3y-bet-ledger.yaml` | 台账条目 `BET-Y2Q4-T10-386`（`accepted_specifications` 绑定 + `completion_evidence`） |
| `.omo/_knowledge/retros/BET-Y2Q4-T10-386.md` | 复盘（五问 + 净增减表面积） |
| `docs/reports/2026-12-03-lock-lifecycle-convergence-closeout.md` | 收据（evidence matrix 的载体） |

## 锁域与写面 claim（本 BET 的治理面）

| 项 | 值 |
|---|---|
| workflow | `bet-execution`（registry 声明锁域：`bet:{bet_id}` + `root-gate`） |
| 本 run 取得的锁域 | `bet:BET-Y2Q4-T10-386`、`root-gate`，以及每条被 claim 路径的 `path:<path>` |
| 写面 claim（台账 `write_surfaces`，逐条 path claim） | `bin/gac/fix-orphan-locks.py`、`tests/unit/test_fix_orphan_locks.py`、`bin/_registry/scripts/governance/fix-orphan-locks.yaml`、`projects/omo`（gitlink）、`docs/superpowers/specs/2026-12-03-lock-lifecycle-convergence.md`、`docs/plans/3y-bet-ledger.yaml`、`.omo/_knowledge/retros/BET-Y2Q4-T10-386.md`、`docs/reports/2026-12-03-lock-lifecycle-convergence-closeout.md` |

子模块内部文件（`projects/omo/src/omo/workflow/lifecycle_locks.py` 及其测试）**不走主仓的
path claim**：它是独立仓的写面，由该仓自己的 PR 交付；主仓这一侧只认 gitlink 指针这一条写面。

## 不做（非目标）

- **不改** `start_run` 里「先加锁、后写 run 记录」的顺序 —— `lock_scope_object_present`
  的不变量（记录里 advertise 的路径蕴含「claim 当时锁存在」）依赖这个顺序。
- **不改** `acquire_locks` 的活锁判定、僵尸接管与续期语义。
- **不做** run 记录的原子写改造（`lifecycle.py` 的 `write_text` → 临时文件 + `os.replace`）：
  H2 的文件名主干回退已经覆盖「半写文件」这一形状，原子的收益另立。
- **不做** `projects/omo` 的其它治理面改造（A2A 判定、`claim` 的路径层级比较等）。
- **不**清理 `.archive/` 里的历史归档锁（12 把是历史证据，不在本 BET 写面内）。
- **不**新增 CI workflow，**不**新增第二个 dispatcher。
- **不动** `projects/ecos` 子模块，**不动**机器级 launchd / crontab，
  **不**执行任何真实发布或真实迁移。

## 取舍（收紧清扫器付出的代价）

收紧后的清扫器**只归档可证明已死的锁**，因此：

- 一把「run 记录缺失但仍未过期」的泄漏锁，最多滞留到 TTL（默认 24h）到期后才被回收 ——
  旧行为是立刻回收。代价是 scope 被挡更久；收益是不再出现「活锁被归档 ⇒ 两条 run 同域并行」。
  泄漏的**源头**由子模块腿堵住（H1），这条代价是收敛后的残值，不随时间积累。
- 一把「run 记录缺失、心跳陈旧、但 TTL 未过期」的锁也不再被归档 —— 旧行为会归档它。
  这是本规格刻意接受的**漏清**（false negative），方向上与 `lock_scopes_past_expiry`
  的 fail-closed 一致：宁可漏清，不可误杀。

两个方向都有判据可测（A4/A4b/A5），取舍本身写进 retro 的 Q4。

## 规格修订记录

| 版本 | 日期 | 修订 |
|---|---|---|
| 1.0.0 | 2026-12-03 | 首版 |
| 1.0.1 | 2026-12-03 | H3/H4 落到可实现的判据：活性 = 未过期 **或** 心跳未陈旧（4h，对齐 omo 侧 `_HEARTBEAT_STALE_SECONDS`）；新增 A4b（TTL 过期 ≠ 持有者已死）与「取舍」小节 |
