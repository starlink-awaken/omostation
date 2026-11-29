---
schema: md/v1
schema_version: specification/v1
spec_version: 1.0.0
title: 契约与登记必须自洽 —— launchd 授权降级 + facet 契约常驻判据
bet_id: BET-Y2Q4-T10-369
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-11-29
accepted: "2026-11-29 自主立案（自发现的判据空转面，均属仓内读数自洽性，不含外部发布/迁移动作）"
---

# 契约与登记必须自洽 —— launchd 授权降级 + facet 契约常驻判据

台账：`docs/plans/3y-bet-ledger.yaml` `BET-Y2Q4-T10-369`

## 背景（两处「声明与事实不自洽、且没有常驻判据」）

### ① launchd 登记带 `ssot_conflict` 却仍是 `active`

`.omo/cron/registry.yaml` 里 `resident-launchd-sediment` / `-monitor` / `-heartbeat`
三条登记各自带着 `ssot_conflict`，白纸黑字写着「services.yaml 声明 `enabled=false`，
且 runtime/cron 下无受控产物 ⇒ 故降级为 `proposed`」——**但三条的 `status` 字段至今仍是
`active`**。后果：

- `bin/scheduler-compile.py::compile_launchd` 的 `_active_plane_jobs` 只看 `status`，
  于是这三条仍被编译进 launchd 产物（同一函数 docstring 自己列它们为「应排除的 proposed 条目」）；
- panorama 的 launchd 健康读数把它们算成活跃服务；
- `T10-368` 写下的 `tests/unit/test_scheduler_compile_launchd_plane.py` 两个用例因此红
  （2026-11-29 实测：`2 failed, 12 passed`）：
  `test_active_launchd_entries_are_authorized_by_services_registry` 与
  `test_downgraded_entries_carry_ssot_conflict_trace`。

该文件此前**不在任何 CI 白名单**（仓库内 `tests/unit/**` 只有逐文件点名才会被 CI 跑），
所以这处红一直只在本地可见。

### ② 生产端 ↔ 消费端 facet 契约漂移会静默丢弃整块读数

`bin/panorama/compact-observation.py` 产出 7 个 facet，
`projects/cockpit/src/cockpit/dashboard/panorama_adapter.py` 按 facet 名投影成面板数据，
**投影函数对形态不符的 facet 一律返回 `None`**（静默丢弃）——面板上表现为
「该板块永远没有数据」，不报错、不告警。

已知的一例：`launchd_health` 生产端产出 `schema: launchd-health-projection/v1`，
消费端 `_project_launchd_health` 只接受 `launchd-health-observation/v1` ⇒ 整块读数到不了面板。
已登记为债条 `PANORAMA-LAUNCHD-FACET-SCHEMA-MISMATCH`（**裁决属 principal**，本轮不动契约本身）。
2026-11-29 的全 facet 实测（真实采集输出喂真实投影函数）显示：7 个 facet 里 6 个投影成功，
`launchd_health` 是唯一的静默丢弃项 —— 即该债条是这一类问题的**单点**。

仓面没有任何判据守着这条契约 ⇒ 漂移可以继续扩大而不被发现。

## 目标

把上面两处收口成**常驻、可在 CI 看到、彼此不串扰**的判据与登记状态：

1. 降级那 3 条登记：`status: active` → `status: proposed`（依据已写在同条目的
   `ssot_conflict` 里，不新增解释、不改其他字段），使 `T10-368` 留下的两例由红转绿，
   并让 scheduler 不再编译未获授权的条目。
2. 落两条 hermetic 判据（都只读仓内文件，不碰机器态）：
   - `tests/unit/gac/test_scheduler_launchd_registry_authorization.py`
     —— 只读 `registry.yaml` + `services.yaml`，断言「`active` + `planes` 含 launchd 的登记
     必须在 services.yaml 里获授权」（授权只看 `enabled`；`generate: false` 是 observe-only
     合法形态，不减授权），并断言带 `ssot_conflict` 的条目必须已非 `active` 且指明依据。
   - `tests/unit/gac/test_panorama_facet_consumer_contract.py`
     —— 用 AST 静态比对两侧：消费端 `projectors` 映射的 facet 生产端必须真的产出；
     消费端声明了 schema 期望的 facet，生产端 schema 必须一致（**生产端缺 schema 同样算漂移**
     ——消费端会按 schema 硬判不等而丢弃）；漂移必须在册债条里背书；契约若已修好，
     背书债条不得仍挂在 `identified`。
3. 两条判据接入 `.github/workflows/governance-check.yml` 的 `governance-verify` job
   （`submodules: recursive`，含 cockpit 检出 ⇒ 消费端源码在位）。

## 范围与不做

**做**

- `.omo/cron/registry.yaml`（3 条 `status` 字段）
- `tests/unit/gac/test_scheduler_launchd_registry_authorization.py`（新）
- `tests/unit/gac/test_panorama_facet_consumer_contract.py`（新）
- `.github/workflows/governance-check.yml`（2 个 CI 步）
- 本 spec、台账条目、回执、复盘

**不做**

- 不改 facet 契约本身（producer/consumer 对齐属 principal 裁决，见
  `PANORAMA-LAUNCHD-FACET-SCHEMA-MISMATCH` 的 `decision_needed`）。
- 不动机器级 launchd 装卸、不执行真实发布/迁移。
- 不改 resident 角色的运行面（`resident-daemon` 承担这三个角色的职责，services.yaml 已写明）。
- 不改既有 `tests/unit/test_scheduler_compile_launchd_plane.py`（其中含 host 态用例，
  不适合进 CI；本轮以新的 hermetic 用例补上 CI 可见性，见「已知取舍」）。
- 不动治理占比判据面（`GOVERNANCE_CEILING` / `WARN_THRESHOLD` / `GOVERNANCE_*`）。

## 已知取舍

- **判据重复**：新的 `tests/unit/gac/test_scheduler_launchd_registry_authorization.py`
  与既有 `tests/unit/test_scheduler_compile_launchd_plane.py` 的两例覆盖面重叠。
  原因是 lane 隔离：`tests/unit/**`（非 gac）判为 `code`，与 `.omo/**` 的 `governance_state`
  不能同 commit 交付（`ALLOWED_COMBOS` 不含 code 组合），跨 PR 搬文件会让「登记降级」与
  「判据搬家」不同步。既有文件里的用例含 host 态依赖（`~/Library/LaunchAgents`），
  本身不适合进 CI；新文件只保留仓内可判的部分。**重复是取舍，不是无知。**
- **facet 判据不执行两侧代码**：走 AST 静态解析，不导入 cockpit、不跑采集器 ——
  CI 与本机同口径，且干净检出里不依赖 `httpx` 等消费端依赖。

## 验收

1. `python3 -m pytest tests/unit/gac/test_scheduler_launchd_registry_authorization.py
   tests/unit/gac/test_panorama_facet_consumer_contract.py -q` 全绿；
2. `python3 -m pytest tests/unit/test_scheduler_compile_launchd_plane.py -q` 由
   `2 failed, 12 passed` 转为全绿；
3. **变异对照（判据必须有牙齿）**：
   - 造一处新的 facet 漂移（消费端给 `connectors` 加 schema 硬判）⇒ 判据转红；
   - 把生产端 `launchd_health` 的 schema 改成与消费端一致（漂移消失）⇒
     「背书债条不得仍挂 identified」那一例转红；
4. CI：`governance-verify` job 全绿（新接入的两个步）；`gac-gate` 等既有 job 不回归。
