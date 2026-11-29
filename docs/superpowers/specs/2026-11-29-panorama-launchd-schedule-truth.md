---
schema_version: specification/v1
spec_version: 1.0.0
title: launchd 读数说真话 —— label 寻址按登记、排程现实可比对
bet_id: BET-Y2Q4-T10-368
status: accepted
lifecycle: contract
last-reviewed: '2026-11-29'
owner: governance-team
---

# launchd 读数说真话

## 1. 问题（实测，非推演）

### 1.1 采集器按合成 label 寻址 —— 19 个 active 作业里 12 个查的是不存在的 label

`.omo/cron/registry.yaml` 的登记条目带显式 `label` 字段（例如
`zhixing-host-drift-hourly-active` → `com.omostation.zhixing-host-drift`、
`debt-refresh-weekly` → `com.omostation.omo-debt-refresh`、
`resident-launchd-sediment` → `com.l4.resident.sediment`）。
`bin/scheduler-compile.py::check_launchd_plane` 已经按「显式 label 优先，缺省才合成
`com.omostation.{name}`」寻址；但 `bin/panorama/panorama-collect.py::collect_launchd_health()`
仍固定合成 `com.omostation.{name}`。

本机实测（2026-11-29，registry 中 `status=active` + `reality=installed` +
`planes` 含 `launchd` 的 19 条登记）：**12 条**的显式 label 与合成名不同 ⇒
采集器按合成名去查的 label 在机器上并不存在 ⇒ 这些作业被记成
`loaded=False / state=unloaded / verdict=FAILED`。

同一时点的活读数：`available=True, verdict=FAILED, loaded=7, failed=12` ——
**12 条假告警**，且 `verdict` 因而被压成 FAILED。

### 1.2 「已加载但不再被触发」被判 PASS —— 假绿

`verdict = loaded ∧ last_exit_ok`，**不看排程**。实测
`com.omostation.zhixing-host-drift` 的安装 plist 只有 `RunAtLoad`，没有
`StartCalendarInterval` / `StartInterval` / `KeepAlive` ⇒ 它在装载时跑过一次之后
就再也不会被触发；而登记声明 `schedule: "23 * * * *"`（每小时）。

该作业在采集读数里是 `loaded=True, last_exit_code=0` ⇒ **verdict=PASS** ——
一个从此不再运行的作业被报成健康。这与 1.1 是同一读数面的两个方向：
**该红的红、该绿的不绿**。

### 1.3 仓面没有任何判据比对「声明排程 vs 安装排程」

- `bin/scheduler-compile.py::check_launchd_plane` 的四项判据是 C1 label 双向差集、
  C2 plistlib 可解析性、C3 ProgramArguments 目标存在、C4 env 差集 —— **不比对排程**；
- `probe_reality()` 只比 `reality`/`status` 与「该作业是否出现在某个平面上」，
  而该作业仍在 launchd 平面上 ⇒ 不构成漂移；
- A4 门禁「调度声明与安装态一致」跑的正是 `scheduler-compile.py --check`
  （实测 `ok=true`、`drift=0`、`label_match=1.0`）。

⇒ 这次漂移能持续 8 天无人可见，不是某次巡检漏跑，是**结构缺口**。

### 1.4 采集读数与 cockpit 消费端的 schema 不一致 —— 该 facet 被静默丢弃

`projects/cockpit/src/cockpit/dashboard/panorama_adapter.py::_project_launchd_health`
要求 facet 的 `schema == "launchd-health-observation/v1"`，且每个 job 带
`uid` / `observed_at` / `command_result_class` / `stdout` / `stderr`；
而采集器产出的是 `schema == "launchd-health-projection/v1"`，job 字段是
`loaded` / `state` / `last_exit_code` / `runs` / `run_interval` / `program`。

实测（2026-11-29，uv + python 3.13 直接调用该投影函数）：
以采集器真实形态喂入 → 返回 `None`；以消费端期望形态喂入 → 原样返回。
⇒ **launchd 健康 facet 在 cockpit 面板里被整块丢弃**（不报错、不显示）。

这解释了为什么 1.1/1.2 的错误读数长期无人追问：它连面板都到不了。
本轮只把该缺口**立案**（债条 + 证据），不改 facet 形态 ——
改形态要同时动采集器、仓内 compact-observation 校验与 cockpit 子模块的契约，
属跨仓契约变更，须另立 BET。

## 2. 设计

### 2.1 label 寻址：显式优先，缺省才合成

`collect_launchd_health()` 改为
`label = str(job.get("label") or f"com.omostation.{name}")`，
与 `check_launchd_plane` 的既有口径一致（同一份 registry、同一个合成规则）。
读数里新增 `label_source`（`registry` / `composed`），让读数自带寻址出处。

### 2.2 安装排程判别

安装事实的权威落点是 `launchctl print` 输出里的 `path =` 事实；取不到时回退
`~/Library/LaunchAgents/<label>.plist`。解析 plist 后归类触发形态：

| `schedule_installed_kind` | 判据 |
|---|---|
| `calendar` | 有 `StartCalendarInterval` |
| `interval` | 有 `StartInterval` |
| `keepalive` | 有 `KeepAlive` |
| `run_at_load` | 只有 `RunAtLoad` |
| `none` | 无任何触发键 |
| `unknown` | plist 不可读/不存在 |

只有 `calendar` / `interval` / `keepalive` 算「会被重复触发」。

### 2.3 判定与新字段

`verdict` 由三档失败原因合成，顺序固定：

1. `not_loaded` —— 按登记 label 查不到该作业；
2. `nonzero_exit` —— 已加载但上次退出码非 0；
3. `schedule_not_installed` —— 登记声明了排程，但安装 plist 没有重复触发形态。

作业级新增 `schedule_declared` / `schedule_installed_kind` / `failure_reason`；
facet 级新增 `unscheduled`（未装排程的作业名清单）与 `unscheduled_count`。

**未知不臆断**：plist 读不到（`unknown`）时不得据排程判失败 —— 读不到不是「没有排程」。
登记没声明 `schedule` 的作业也不参与排程判定。

### 2.4 仓面判据 C5（shadow，只报告）

`bin/scheduler-compile.py::check_launchd_plane` 增 C5：逐条比较登记声明的
`schedule` 与安装 plist 的触发形态，输出 `schedule_not_installed_count` /
`schedule_not_installed`（含 `label` / `declared` / `installed_kind`）。
与 C1–C4 一致地留在 shadow 面（`blocks_gate: false`）——
它让 A4 门禁的 detail 里第一次出现「声明排程 vs 安装排程」的实测差，
但不把门禁翻红（翻转属治理决策，不在本轮授权内）。

### 2.5 边界

- 采集器**只读**：不 bootstrap、不 kickstart、不改 plist；
- 面板与门禁的 verdict 语义变化（12 假告警 → 1 条真告警）是本 spec 的目的，
  不是回归。

## 3. 判据

| 判据 | 旧实现读数 | 新实现读数 |
|---|---|---|
| 登记显式 label 优先 | 按合成名查询 → `loaded=False` | 按显式 label 查询 → `loaded=True` |
| 声明排程但安装无重复触发 | `verdict=PASS` | `verdict=FAILED`，`failure_reason=schedule_not_installed` |
| plist 不可读 | 无该字段 | `schedule_installed_kind=unknown`，不判失败 |
| C5 排程差集 | 无该判据 | `schedule_not_installed_count ≥ 1`（本机实测为 1） |

测试落点：`tests/unit/test_panorama_launchd_health.py`（采集读数）与
`tests/unit/test_scheduler_compile_launchd_plane.py`（C5）。

## 4. 不做

- 不改机器级安装态（补写 `StartCalendarInterval`、重装 plist）—— 属 principal 窗口，
  已记在 `PANORAMA-DEBT-POPULATION-SOURCE-STALE` 的 `decision_needed`；
- 不改 facet 的 schema 形态（1.4 跨仓契约变更，另立 BET，本轮只立案）；
- 不把 shadow 判据升为阻断（ADR-0457 阶段门未满足，不自签豁免）；
- 不改 cockpit 子模块的 facet 投影（`projects/cockpit` 不在本轮写面）；
- 不动治理占比判据面。

## 5. 回滚

revert 本轮三个提交即可回到「12 条假告警 + 1 条假绿」的旧读数；
采集器无写行为，回滚不产生残留状态。
