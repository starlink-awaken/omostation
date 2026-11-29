---
schema_version: closeout-receipt/v1
bet_id: BET-Y2Q4-T10-368
title: launchd 读数说真话 —— 收口回执
owner: governance-agent
created: 2026-11-29
last-reviewed: 2026-11-29
status: accepted
lifecycle: history
---

# BET-Y2Q4-T10-368 收口回执

> 范围：让 launchd 健康面的读数**按登记寻址**、**按安装事实判定排程**，
> 并在仓面补一条「声明排程 vs 安装排程」的判据（shadow，只报告）。
> 不改机器级安装态；不翻门禁；不改 cockpit 子模块的 facet 契约。

## 1. 变更面

| # | 文件 | lane | 内容 |
|---|---|---|---|
| 1 | `docs/superpowers/specs/2026-11-29-panorama-launchd-schedule-truth.md` | docs | spec（accepted） |
| 2 | `docs/plans/3y-bet-ledger.yaml` | docs_data | 立项条目 → 证据矩阵 |
| 3 | `bin/panorama/panorama-collect.py` | code | `collect_launchd_health()` 寻址与排程判定 |
| 4 | `bin/scheduler-compile.py` | code | `check_launchd_plane()` 增 C5（shadow） |
| 5 | `tests/unit/test_panorama_launchd_health.py` | code | 采集读数判据 7 条 |
| 6 | `tests/unit/test_scheduler_compile_launchd_plane.py` | code | C5 判据 5 条 |
| 7 | `bin/panorama/assets/host/panorama-collect-main.py.asset` | other | 宿主镜像逐字节副本 |
| 8 | `.omo/_knowledge/retros/BET-Y2Q4-T10-368.md` | governance_state | 复盘 |
| 9 | `.omo/debt/items/PANORAMA-LAUNCHD-FACET-SCHEMA-MISMATCH.yaml` | governance_state | 新债条（facet schema 不一致） |
| 10 | `.omo/_truth/registry/debt.yaml` | governance_state | `seed_items` 恰好一次 |

工程腿 PR：#5693（合并 SHA d5187d80499c0c51340f46a4fd9ca432dd4e8195）

## 2. 判据

### 2.1 问题（实测，非推演）

- **假红 12 条**：19 条 active launchd 登记里 12 条带显式 `label`（如
  `zhixing-host-drift-hourly-active` → `com.omostation.zhixing-host-drift`、
  `debt-refresh-weekly` → `com.omostation.omo-debt-refresh`、
  `resident-launchd-sediment` → `com.l4.resident.sediment`），而采集器固定合成
  `com.omostation.{name}` 去查 ⇒ 查的是机器上不存在的 label。
  实测活读数：**loaded=7 / failed=12 / verdict=FAILED**。
- **假绿 1 条**：`com.omostation.zhixing-host-drift` 的安装 plist 只有 `RunAtLoad`
  （无 `StartCalendarInterval` / `StartInterval` / `KeepAlive`），登记却声明
  `23 * * * *` ⇒ 装载后不再被触发；而 `verdict = loaded ∧ last_exit_ok` 不看排程。
- **结构缺口**：`check_launchd_plane` 的 C1–C4（label 差集 / 可解析性 / 目标存在 /
  env 差集）**都不比对排程**；`probe_reality()` 只比「是否出现在某个平面上」。
  A4 门禁「调度声明与安装态一致」实测 `ok=true / drift=0 / label_match=1.0`
  ⇒ 漂移 8 天无人知不是漏跑，是**没有这条判据**。

### 2.2 实现

- `collect_launchd_health()`：`label = job.get("label") or f"com.omostation.{name}"`，
  读数新增 `label_source`（`registry` / `composed`）。
- 安装排程：`launchctl print` 报的 `path =` 优先，回退 `~/Library/LaunchAgents/<label>.plist`；
  归类 `calendar` / `interval` / `keepalive` / `run_at_load` / `none` / `unknown`。
  只有前三类算「会被重复触发」；**`unknown` 不参与判定**（读不到 ≠ 没有排程）。
- 失败原因优先级：`not_loaded` → `nonzero_exit` → `schedule_not_installed`。
- facet 增 `unscheduled` / `unscheduled_count`：**不从 `failure_reason` 派生**
  （本机那条漂移作业同时有「退出码非 0」与「排程没装」两个事实，派生会盖掉后者）。
- `check_launchd_plane` 增 C5：逐条比对登记 `schedule` 与安装触发形态，
  输出 `schedule_not_installed_count` / `schedule_not_installed`；
  留在 shadow 面（`blocks_gate: false`），不进 `ok` 判定。

### 2.3 判据自证（RED）

把 `bin/panorama/panorama-collect.py` 与 `bin/scheduler-compile.py` stash 掉、
保留新用例后同跑：**13 failed / 9 passed**（其中 10 条为新用例，
另 2 条为下节所述预存红）；恢复后新用例全绿。

## 3. 实机读回（2026-11-29，本机 launchd）

### 3.1 采集器读数

| 指标 | 旧实现 | 新实现 |
|---|---|---|
| loaded | 7 | **19** |
| failed | 12（12 条假告警） | **1** |
| verdict | FAILED | FAILED（1 条真红） |
| unscheduled_count | 无该字段 | **1** |

唯一剩余失败：`zhixing-host-drift-hourly-active`
（label `com.omostation.zhixing-host-drift`，`schedule_installed_kind=run_at_load`，
`last_exit_code=1` ⇒ `failure_reason=nonzero_exit`，同时 `schedule_not_installed=true`）。

### 3.2 门禁侧 C5

`python3 bin/scheduler-compile.py --check` ⇒
`ok=true / drift=0 / launchd.mode=shadow / launchd.blocks_gate=false /
launchd.schedule_not_installed_count=1`，条目 =
`{label: com.omostation.zhixing-host-drift, declared: "23 * * * *", installed_kind: run_at_load}`。

### 3.3 契约面（未变、已立案）

`bin/panorama/compact-observation.py::_valid_result` 的 `launchd_health` 分支
不校验 schema ⇒ 本轮新增字段不影响 facet 有效性；实测新形态 facet 仍被判为有效。
facet 与 cockpit 消费端 schema 不一致（读数到不了面板）已立案为
`PANORAMA-LAUNCHD-FACET-SCHEMA-MISMATCH`，属跨仓契约变更，另立 BET。

## 4. 回滚

revert 工程腿 PR（#5693）即回到旧读数；采集器无写行为，回滚不留残留状态。
本 BET 未触碰任何机器级安装态，无需机器侧回滚。

## 5. 持久性边界（诚实声明）

- 采集器**只读**：不 bootstrap / kickstart / 改 plist。
- C5 是 shadow 判据：它让「声明排程 vs 安装排程」的实测差第一次出现在 A4 门禁 detail 里，
  但**不翻门禁**（翻转属治理决策，见 spec §4）。
- 本轮**未**把修复发布到生产采集面（`~/.local/opt/omostation-publisher` 与
  dashboard 部署面的镜像更新属机器级动作，见
  `PANORAMA-DEBT-POPULATION-SOURCE-STALE` 的 `decision_needed`）。
- 实机读数来自本机 launchd 与本机 registry；**不代表**生产部署面已生效。

## 6. 已知预存红（与本 BET 无关）

`tests/unit/test_scheduler_compile_launchd_plane.py` 两条既有用例红：
`resident-launchd-{sediment,monitor,heartbeat}` 在
`.omo/_truth/registry/services.yaml` 里 `enabled=false`，而 registry 里仍是 `active`
且带 2026-09-30 的 `ssot_conflict` 旧注（其后 #5636 已按现实复活这些作业，注未同步删）。
**在未改动的 `origin/main` 上复现同样两红**（stash 本轮两个源文件后同跑）⇒ 预存。

## 7. 交付

- 工程腿：PR #5693 → squash 合并 d5187d80499c0c51340f46a4fd9ca432dd4e8195
- 收口腿：PR （本次收口腿 PR）（本回执 + 复盘 + 债条 + 台账证据矩阵）
- 复盘：`.omo/_knowledge/retros/BET-Y2Q4-T10-368.md`
