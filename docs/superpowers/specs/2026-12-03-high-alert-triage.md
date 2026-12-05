---
schema_version: specification/v1
spec_version: 1.0.0
title: 12 条高危告警分诊 —— 五类口径与逐条分类结论
bet_id: BET-Y2Q4-T10-391
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-03
---

# 规格 — 12 条高危告警分诊（BET-Y2Q4-T10-391）

## 背景

Panorama 的 Agent Brief 给出一条待办：

> `triage-high-alerts` · `state: required` · 「Triage 11 high-severity alert(s); classify real debt
> separately from stale fixtures.」

这里的 **11** 不是权威数。权威面（主仓 `.omo/debt/items/`，HEAD `72595d6f4`）实测是 **49 条开放债务、
其中 12 条 `severity: high`**；11 来自告警总体所读的那棵**冻结镜像克隆**（详见「告警面自身的两个陈旧装置」）。

12 条 high 债务里混着三种完全不同的东西：**真缺陷且此刻正红**、**真缺陷但此刻读数为绿**、
**依赖硬件/挂载窗口因而无法判定**。把它们混在一张「12 条高危」的清单里，既不能决定优先级，
也不能决定「谁该动手」。本规格给出一个**可复跑、可复用**的分诊口径，并用它对这 12 条逐条定案。

## 目标

1. 定义一套 5 类分诊口径（判据可复跑，不依赖叙述）。
2. 对 12 条 high 债务逐条定案：分类 + 证据 + 处置归属。
3. 识别**告警面自身**的陈旧装置（它们制造假红，且不属于这 12 条中的任何一条）。
4. 产出机器可读证据面，使任何第三方可复跑核对每一条读数。

## 非目标（硬边界）

- **不改 `.omo/debt/**` 登记面**：`.omo` scope 锁由活 run `20261203T034508Z-governance-state-mutation-d36c3a2c`
  持有（`expires_at 2026-12-04T03:45:08Z`，心跳 `2026-12-03T06:59:20Z`），且该 run 的 objective 本身就
  触碰 debt items ⇒ 本 BET 与其存在真实撞面风险。**所有 `.omo/**` 写入延后**（包括登记面订正、
  新债登记、retro 落盘）。
- **不修** dashboard collector / 不重锚 `code-main` 镜像克隆 / 不改 launchd 排班 /
  不动 mini 的 cron 与 TCC 权限 / 不执行任何真实发布或迁移。
- **不 force-take** 他人活锁（`.omo` 与 `root-gate` 两个 scope 都被活 run 持有）。
- **不新增** CI workflow、**不新增**第二个 dispatcher。

## 分诊口径（5 类 · 判据）

分类**只看两件事**：①判据在**当前运行态**复现为红还是绿；②红/绿**是否可由证据支撑**。

| 类 | 名称 | 判据 | 处置含义 |
|---|---|---|---|
| **A** | 真债·当前红 | 判据在当前运行态**复现为红**（可复跑命令 + 失败输出） | 立即排期修 |
| **B** | 真债·当前绿 | 机制缺陷**仍存在**（缺陷代码/判据仍在），但当前运行态读数为绿 | 排期修，但当前不阻塞；且**门禁绿不构成免修证据** |
| **C** | 陈旧装置 | 装置本身已被替换/失效/退役，登记面还在 | 退役登记面（假红） |
| **D** | 硬件窗口 | 判据依赖硬件、挂载、权限或观测窗口，当前**无法观测/无法复现** | 开观测窗口；不因「测不了」记绿 |
| **E** | 裁决窗口 | 已有 `decision_needed` 等待人裁决 | 推进裁决，不动实现 |

**硬约束**：

- **不得以「测不了」记绿**（D 类不许并入 B 类）。
- **不得以「门禁绿」记绿**（B 类必须同时给出「机制仍在」的代码/登记面证据）。
- **每条分类必须挂 ≥1 条可复跑 check**（命令 + 读数），否则分类无效。

## 证据面

机器可读证据落在 `docs/reports/2026-12-03-high-alert-triage-evidence.json`
（`schema_version: triage-evidence/v1`，每条 check 带 `id` / `check` / `command` / `reading` / `observed_at`）。
所有读数于 **2026-12-03** 采集，读数面包括：主仓工作树、状态根 `~/.local/state/omostation/prod`、
安装根 `~/.local/opt/{omostation,omostation-publisher}`、dashboard 面 `~/.local/share/zhixing-dashboard`、
mini 机（ssh 只读）、以及 `gh run list` 的 live CI 读数。

## 告警面自身的两个陈旧装置（不属于这 12 条）

这两条机制**制造或遮蔽**了告警，因此必须与 12 条一并交付，否则下轮分诊会重复踩：

| 装置 | 机制 | 可观测后果 |
|---|---|---|
| **M1 · `current.json` 的 `ci`/`alerts` 键被孤儿化** | orchestrator 的 `BASE_KEYS = ("bets","gates","runtime","code_root_health")` 不含 `ci`/`alerts`；已安装采集器无一产出这两个键 ⇒ `merge_results` 从 `previous` 逐字节骑forward，再重打**新鲜** `generated_at` | 假红：「workflow 红源: Submodule Freshness Gatekeeper (2/3)」；而 live `gh run list --branch main --limit 30` 实测 **0 失败**。仓内源 `bin/panorama/assets/host/orchestrator.py.asset:80` 有同一份 `BASE_KEYS` ⇒ **缺陷在仓内，不只在部署副本**。仓内 `bin/panorama/panorama-collect.py:3591 collect_alerts()` 确实产出 alerts（带 `debt_id`/`debt_status`/`debt_path`），但它不是被安装的采集器。 |
| **M2 · 告警总体读自冻结镜像克隆** | `~/.local/share/zhixing-dashboard/code-main` HEAD `92183b493`，落后权威 main `72595d6f4` **160 提交**；`FETCH_HEAD` 已 **185.7h** 未更新；`origin` 指向本地路径 `/Users/xiamingxing/Workspace` ⇒ 「已是最新」是**自证**（`origin/main == HEAD`） | 总体 39 open / 11 high 对权威 49 open / 12 high；镜像总体**恰好漏掉两条**当前 high（`PANORAMA-DEBT-POPULATION-SOURCE-STALE`、`RUNTIME-PROJECTIONS-STATE-ROOT-NO-WRITER`）并**多出一条**已在权威侧消解的 high（`OMO-DEBT-CONFLICT-MARKER-LONE-BASE-MARKER-INVISIBLE`）。**描述这份陈旧总体的那条债本身不在陈旧总体里** —— 自指盲区。 |

## 验收

- **A1**：12 条逐条有分类、处置归属与 ≥1 条可复跑 check，且全部 check 落在证据面文件里。
- **A2**：5 类口径写在本规格里，判据可被后续同类分诊直接复用。
- **A3**：M1 / M2 两个告警面陈旧装置被显式记录，含机制、后果与**归属面**
  （它们**不属于**这 12 条中的任何一条 ⇒ 需要新登记，不得挂靠既有条目）。
- **A4**：延后项逐条写明原因、延后到的面，以及「为什么现在不能动」。
- **A5**：证据面可复跑 —— 每条 check 自带命令与读数，第三方按命令复跑即可核对。
- **A6**：本 BET 的写面**不含** `.omo/**`（含登记面与 retro）；retro 与台账 `done` 走 `bet-execution` 腿，
  该腿的 `root-gate` 锁域当前被活 run `20261203T070100Z-bet-execution-b5595003`（T10-390）持有 ⇒ 收口腿待其释放。

## 交付形态

| 件 | 内容 |
|---|---|
| `docs/superpowers/specs/2026-12-03-high-alert-triage.md` | 本规格 |
| `docs/reports/2026-12-03-high-alert-triage.md` | **分类结论报告（主交付物）** |
| `docs/reports/2026-12-03-high-alert-triage-evidence.json` | 机器可读证据面（37 条 check） |
| `docs/plans/3y-bet-ledger.yaml` | 台账条目 `BET-Y2Q4-T10-391`（`accepted_specifications` 绑定；`completion_evidence` 与 `status: done` 在收口腿回写） |

## 锁域与写面 claim

| 项 | 值 |
|---|---|
| workflow | `project-doc-change`（registry 声明锁域：`docs` + `doc-ssot`） |
| 本 run 取得的锁域 | `docs`、`doc-ssot`，以及每条被 claim 路径的 `path:<path>` |
| 写面 | `docs/superpowers/specs/2026-12-03-high-alert-triage.md`、`docs/reports/2026-12-03-high-alert-triage.md`、`docs/reports/2026-12-03-high-alert-triage-evidence.json`、`docs/plans/3y-bet-ledger.yaml` |

收口腿（`bet-execution`）的写面：`.omo/_knowledge/retros/BET-Y2Q4-T10-391.md`、`docs/plans/3y-bet-ledger.yaml`。

## 取舍

- **只做分类，不做修复**：12 条里 4 条当前正红，但其中 3 条（A 类）的修复面在 `.omo`/dashboard/机器级，
  正撞活 run 与人裁决窗口。分类先行能把「该谁动手、动什么面」交出去，修复各自排期，
  避免一次分诊动作同时踩三个 scope。
- **证据面独立成 JSON**：报告正文会被人读、会被引用；证据面会被脚本读。两面分离，
  复跑核对不依赖 Markdown 的排版。
- **延后 `.omo/**` 写入**：宁可把登记面订正与新债登记延后到 `.omo` scope 空闲，
  也不在活 run 的 claimed scope 内并发写（两次撞面即产生「谁对谁错」的不可判读局面）。

## 规格修订记录

| 版本 | 日期 | 修订 |
|---|---|---|
| 1.0.0 | 2026-12-03 | 首版 |
