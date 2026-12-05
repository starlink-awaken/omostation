---
schema_version: specification/v1
spec_version: 1.0.0
title: 运行记录先于锁落盘 —— 关闭「活锁无主」窗口（生产者侧收敛）
bet_id: BET-Y2Q4-T10-388
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-03
---

# 规格 — 运行记录先于锁落盘（BET-Y2Q4-T10-388）

## 背景

`BET-Y2Q4-T10-386` 收敛了「防线侧」（清扫器只归档可证明已死的锁）与「根因侧」
（`acquire_locks` 失败时回收本次新建的锁）。该规格的「不做」小节**显式把两项留到另立**：

> - **不改** `start_run` 里「先加锁、后写 run 记录」的顺序 —— `lock_scope_object_present`
>   的不变量（记录里 advertise 的路径蕴含「claim 当时锁存在」）依赖这个顺序。
> - **不做** run 记录的原子写改造（`lifecycle.py` 的 `write_text` → 临时文件 + `os.replace`）：
>   H2 的文件名主干回退已经覆盖「半写文件」这一形状，原子的收益另立。

本 BET 就是那个「另立」。触发它的是 386 收口后的残留审计（2026-12-03 11:0x–12:0x）。

### 残留实测一：归档面 21 把锁里，4 把 TTL 仍有效

逐把核对 `.omo/_delivery/agent-workflows/locks/.archive/`（21 把）：

| 归档锁 | run | TTL | run 记录 | start 事件 | 判定 |
|---|---|---|---|---|---|
| `bet_BET-Y2Q4-T10-382` | `…021333Z-bet-execution-19ed1770` | **+22.5h 仍有效** | 无 | 无 | 失败 start 的无主锁 |
| `bet_BET-Y2Q4-T10-383` | `…010623Z-bet-execution-cbaa5ade` | **+21.4h 仍有效** | 无 | 无 | 同上 |
| `bet_BET-Y2Q4-T10-385` | `…013710Z-bet-execution-f98f2c5f` | **+21.9h 仍有效** | 无 | 无 | 同上 |
| `bet_BET-Y2Q4-T10-387` | `…030049Z-bet-execution-86f22131` | **+23.3h 仍有效** | 无 | 无 | 同上 |

其余 17 把 TTL 早已过期（−70h … −1699h），是名副其实的死锁。

**关键读数**：这 4 把**不是**「活 run 的锁被误归档」——它们的 run 记录与 start 事件**都不存在**，
说明那次 `start` 在「建锁之后、写 run 记录之前」就失败了（缺陷 2 的旧形态）。
换句话说：**旧判据把它们归档掉是清垃圾，不是误伤**；今天没有发生「活锁被归档 ⇒ 两 run 同域并行」。

### 残留实测二：窗口本身还在，且每天仍在产出无主锁

`projects/omo/src/omo/workflow/lifecycle.py`：

```
:1202   record["locks"] = acquire_locks(...)          # 锁先落盘
:1203-1205   run_dir.mkdir(...)
:1206   run_path.write_text(yaml.safe_dump(record, …))   # run 记录后落盘，且非原子
:1224   append_ledger_event(registry, start_event)      # start 事件最后落盘
```

窗口内读侧看不到持有者 ⇒

- **旧判据清扫器**（陈旧工作树里仍带着 90 行版本）把活锁当孤儿归档 ⇒ 同 scope 第二个 run 得以进入；
- **新判据清扫器**（fail-closed）不归档，但**失败 start 造出的无主锁会滞留到 TTL（24h）**挡住 scope。

而生产这一侧还没换：实测 9 棵工作树里 **5 棵**的 `projects/omo` 检出仍停在旧 pin
（`522764f` / `c11b6db`），缺陷 2 的旧形态仍在跑 —— 今日 4 把无主锁就是它的产物。

### 为什么收敛点必须在生产者，而不是每棵树

「把清扫器/子模块同步到并发会话的工作树」这条路被实测否决：改 `bin/gac/fix-orphan-locks.py`
会把 `bin/**` → `make gac-local-gate`（`required`，当前红）拉进对方 `verify --from-diff` 的判定面；
改 `projects/omo` 会把 `projects/**` → `check-submodule-hygiene.py --strict`（`required`）拉进去 ——
**直接打断对方的 closeout**。工作树会随对方合并 main 自然收敛，但收敛速度不可控；
且无论收敛与否，**只要生产侧还先建锁，任何判据都只能猜**。

⇒ 唯一能同时保护新旧判据的做法：**让「锁存在 ⇒ 持有者可见」成为生产者的不变量**。

## 假设

- **H1（不变量反转）**：把 run 记录改成**先于锁**原子落盘。锁一旦落盘，它的持有者（run 记录）
  已经在盘上且可解析 ⇒ 任何孤儿判据（旧的「run 记录不可见」、新的「不可见 + 可证明已死」）
  都不会把它当孤儿。**这同时关闭了旧判据的误伤通道** —— 不依赖对方工作树是否收敛。
- **H2（失败不留残迹）**：加锁失败时刚落盘的 run 记录必须随之回收（否则留下「无锁的幽灵 active run」）。
  锁的回收由 386 的回滚集合负责（只收本次新建的锁，不动续期锁）。
- **H3（原子写）**：run 记录落盘必须原子（临时文件 + `os.replace`）⇒ 读侧永远看到完整记录；
  386 的「文件名主干回退」退为纵深防御，不再是主判据。
- **H4（既有不变量不破）**：`lock_scope_object_present` 的不变量（「记录 advertise 路径 ⇒
  claim 当时锁存在」）依赖的是 **claim 路径**（`claim_run`）的「先加锁、后写记录」顺序，
  不是 `start` 的 scope 锁顺序。本 BET **不动 claim 路径** ⇒ 不变量继续成立。
- **H5（自证）**：每条修复都要有**变异对照** —— 回退修复后用例必须变红。

## 验收

- **A1（omo · 顺序）**：`start` 过程中，在锁被创建的**那一刻**，run 记录文件已存在且可解析
  （用例在 `acquire_locks` 调用点断言盘面状态）。
- **A2（omo · 失败不留残迹）**：`start` 撞活锁失败 ⇒ 盘面**无** run 记录残留、**无**本次新建的锁残留；
  对方的锁不受影响。
- **A3（omo · 原子写）**：`write_run` 后目录内无残留临时文件；记录可解析；
  写入过程中不存在「半截可见」的记录文件。
- **A4（omo · 不放宽）**：`tests/test_workflow_locks.py` 既有 69 条保持绿；
  `claim_run` 的既有契约（`lock_scope_object_present` 相关）保持绿。
- **A5（主仓 · 回归）**：清扫器对「锁存在 + run 记录可见且 `active`」判为非孤儿（钉住既有行为）。
- **A6（主仓 · 误归档自愈）**：归档面里存在「持有者 run 仍 `active`」的锁 ⇒
  ① 只读报告列出它（可观测）；② 显式恢复开关可把它放回活锁面；③ 恢复**不覆盖**已被他人占用的
  scope 路径（不制造第二次误伤）。
- **A7（主仓 · 兼容）**：`--dry-run` 的 JSON 结构只增量不破坏；`--apply` 的归档行为不变
  （仍只归档可证明已死的锁）。
- **A8（变异自证）**：去掉「记录先于锁」⇒ A1 红；去掉失败回收 ⇒ A2 红；去掉原子写 ⇒ A3 红；
  复原 ⇒ 绿。
- **A9（CI 可见性）**：新增用例被既有可执行 pytest 目标覆盖
  （主仓 `python3 -m pytest tests/unit -q`；子模块 `pytest tests/`）。
- **A10（治理链闭合）**：台账 `done` + `completion_evidence` 齐备、`retro` 五问齐全、
  workflow `closeout` 留痕。

## 交付形态（跨两个仓）

### 子模块仓 `projects/omo`（独立仓 `starlink-awaken/omostation-omo`）

| 件 | 内容 |
|---|---|
| `src/omo/workflow/lifecycle.py` | `start`：run 记录**先于**锁原子落盘，加锁失败回收记录；`write_run` 改原子写 |
| `tests/test_workflow_start_publication.py` | A1–A3 的回归用例 |

### 主仓 `starlink-awaken/omostation`

| 件 | 内容 |
|---|---|
| `bin/gac/fix-orphan-locks.py` | 误归档检测（只读报告）+ 显式恢复开关（不覆盖活锁） |
| `tests/unit/test_fix_orphan_locks.py` | A5–A8 的判据回归用例 |
| `bin/_registry/scripts/governance/fix-orphan-locks.yaml` | 登记面：判据与新职责同步 |
| `projects/omo`（gitlink） | 指针 bump → 子模块 PR 合并后的 SHA |
| `docs/superpowers/specs/2026-12-03-run-record-before-lock.md` | 本规格 |
| `docs/plans/3y-bet-ledger.yaml` | 台账条目 `BET-Y2Q4-T10-388`（`accepted_specifications` 绑定 + `completion_evidence`） |
| `.omo/_knowledge/retros/BET-Y2Q4-T10-388.md` | 复盘（五问 + 净增减表） |
| `docs/reports/2026-12-03-run-record-before-lock-closeout.md` | 收据（evidence matrix 载体） |

## 锁域与写面 claim（本 BET 的治理面）

| 项 | 值 |
|---|---|
| workflow | `bet-execution`（registry 声明锁域：`bet:{bet_id}` + `root-gate`） |
| 本 run 取得的锁域 | `bet:BET-Y2Q4-T10-388`、`root-gate`，以及每条被 claim 路径的 `path:<path>` |
| 写面 claim（台账 `write_surfaces`，逐条 path claim） | `bin/gac/fix-orphan-locks.py`、`tests/unit/test_fix_orphan_locks.py`、`bin/_registry/scripts/governance/fix-orphan-locks.yaml`、`projects/omo`（gitlink）、`docs/superpowers/specs/2026-12-03-run-record-before-lock.md`、`docs/plans/3y-bet-ledger.yaml`、`.omo/_knowledge/retros/BET-Y2Q4-T10-388.md`、`docs/reports/2026-12-03-run-record-before-lock-closeout.md` |

子模块内部文件（`projects/omo/src/omo/workflow/lifecycle.py` 及其测试）**不走主仓的 path claim**：
它是独立仓的写面，由该仓自己的 PR 交付；主仓这一侧只认 gitlink 指针这一条写面。

## 不做（非目标）

- **不改** claim 路径（`claim_run`）的「先加锁、后写记录」顺序 —— H4 的不变量依赖它。
- **不改** `acquire_locks` 的活锁判定、僵尸接管与续期语义。
- **不**清理 `.archive/` 里的历史归档锁（21 把是历史证据，不在本 BET 写面内）。
- **不**写并发会话的工作树（会污染其 verify 判定面、打断其 closeout）。
- **不**改 386 已落地的清扫器判据（只读检测与显式恢复是增量职责，判据本身不动）。
- **不**新增 CI workflow，**不**新增第二个 dispatcher。
- **不动** `projects/ecos` 子模块，**不动**机器级 launchd / crontab，
  **不**执行任何真实发布或真实迁移。

## 取舍（记录先落盘付出的代价）

- 加锁之前，run 记录已落盘 ⇒ 存在「active 但尚未持锁」的极短窗口（加锁前的几微秒）。
  窗口内同 scope 的第二个 run 可能先拿到锁 —— 但**锁仲裁本身未变**：谁先拿到锁谁持有，
  另一个必然失败并回收自己的记录。互斥语义不变。
- 进程若在窗口内**硬崩**（SIGKILL / 掉电），留下一条「active 且无锁」的幽灵 run 记录。
  代价可观察、可关闭；相较现状（同窗口硬崩 ⇒ 无主锁滞留 24h 挡住 scope）是严格改善。
- 386 的清扫器 fail-closed 意味着失败 start 的无主锁会滞留到 TTL；本 BET 从生产侧掐掉这类锁的来源，
  这条代价随之收敛。

## 规格修订记录

| 版本 | 日期 | 修订 |
|---|---|---|
| 1.0.0 | 2026-12-03 | 首版 |
