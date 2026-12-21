---
schema: md/v1
schema_version: specification/v1
spec_version: 1.0.0
title: 契约与登记必须自洽 —— launchd 授权归属 + facet 契约常驻判据
bet_id: BET-Y2Q4-T10-369
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-11-29
accepted: "2026-11-29 自主立案（自发现的判据空转面，均属仓内读数自洽性，不含外部发布/迁移动作）"
---

# 契约与登记必须自洽 —— launchd 授权归属 + facet 契约常驻判据

台账：`docs/plans/3y-bet-ledger.yaml` `BET-Y2Q4-T10-369`

## 背景（两处「声明与事实不自洽、且没有常驻判据」）

### ① launchd 登记带 `ssot_conflict`，但结论与两条更晚的仪器冲突

`.omo/cron/registry.yaml` 里 `resident-launchd-sediment` / `-monitor` / `-heartbeat`
三条登记各自带着 `ssot_conflict`（2026-09-30 复核），写着「services.yaml 声明
`enabled=false`，且 runtime/cron 下无受控产物 ⇒ 故降级为 `proposed`」——
**但三条的 `status` 字段至今仍是 `active`**。

第一直觉是「按自己的 ssot_conflict 降级即可」。**动手前先查最新裁定，结论相反：**

| 仪器 | 口径 | 2026-11-29 实测 |
|---|---|---|
| `bin/scheduler-compile.py::sync_reality`（现实对账写回通道） | 实装 ⇒ `reality=installed` + `status=active`；未实装 ⇒ `declared_only` + `proposed` | 这三条已在 T10-359（`8007e954f`）被该通道原子回写成 `installed`/`active` |
| `tests/unit/test_cron_registry_reality_invariants.py` 不变式 i2 | `reality ∈ installed ⇒ status = active` | 同上；降级会与 i2 直接冲突 |
| `scheduler-compile.py --probe-reality`（只读对账） | 登记面 vs 机器实装 | 三条 `observed=installed`、`drift=False`、`mismatch_count=0` |

即：**降级会推翻两天前（T10-359, 2026-11-27）已合入的对账裁定，并与两条常驻不变式冲突。**
按 PITFALL-GAT-006（动手前先查 main 是否已自愈）核对后，登记面不动 `status`/`reality`。

2026-09-30 那条 note 本身也已陈旧：它断言「已安装 agent 均不存在」，而 2026-11-29 实机读回是

- `launchctl list` 里 9 条 `com.l4.resident.*` 全部在注册（含这三条）；
- 它援引的兜底者 `com.omostation.resident-daemon` 的 plist 仍是 `com.omostation.resident-daemon.plist.disabled-wave5`
  （system 与 user 两域 `launchctl print` 均查无此 service）——
  即 `services.yaml` 里 `disabled_reason`「同职能由 com.omostation.resident-daemon 承担」的前提
  **在本机已不成立**，实际在承担覆盖的是这批单角色 job。

于是矛盾的真实形状是：**机器实装面在跑、声明面（services.yaml）写 `enabled=false`** ——
这正是已登记的 E5「enabled 错位」类，归 `SERVICES-REALITY-PANORAMIC-RECON-E2E4E5`
（`lifecycle_state: identified`，待全景 BET 重新物化清单后逐条定性）。
**该债条已声明「计数系 sweep 时点读数，立案后 reality 已移动，不得沿用本条计数直改」**，
所以本轮不替它下结论。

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

1. **订正三条登记的冲突说明**（`.omo/cron/registry.yaml`）：把 2026-09-30 那条与事实不符、
   且与更晚仪器冲突的 note 换成当前事实 —— 实装面在跑（probe 实测 `drift=False`）、
   声明面未授权（`services.yaml enabled=false` + 其 `disabled_reason` 的兜底者已退役）、
   登记面按 T10-359 `--sync-reality` 结论保持 `active`/`installed`、
   未授权状态归在册债条 `SERVICES-REALITY-PANORAMIC-RECON-E2E4E5`、
   机器侧是否卸载待全景 BET / principal 裁决。
   **`status` / `reality` 两个字段不动** —— 那是现实对账通道的产物，不是本轮的裁量对象。
2. 落两条 hermetic 判据（都只读仓内文件，不碰机器态）：
   - `tests/unit/gac/test_scheduler_launchd_registry_authorization.py`
     —— 断言「`active` + `planes` 含 launchd 的登记必须在 services.yaml 里有声明」
     （授权只看 `enabled`；`generate: false` 是 observe-only 合法形态，不减授权），
     并断言「声明为 `enabled=false` 的 active 登记必须带 `ssot_conflict`，且该冲突文本必须
     引用一条**在册债条**（`.omo/debt/items/` 下确有对应文件）」——
     即「未授权但在跑」必须落到某个负责人名下，**不允许静默**，但也不由判据替 principal 裁谁对。
   - `tests/unit/gac/test_panorama_facet_consumer_contract.py`
     —— 用 AST 静态比对两侧：消费端 `projectors` 映射的 facet 生产端必须真的产出；
     消费端声明了 schema 期望的 facet，生产端 schema 必须一致（**生产端缺 schema 同样算漂移**
     ——消费端会按 schema 硬判不等而丢弃）；漂移必须在册债条里背书；契约若已修好，
     背书债条不得仍挂在 `identified`。
3. 两条判据接入 `.github/workflows/governance-check.yml` 的 `governance-verify` job
   （`submodules: recursive`，含 cockpit 检出 ⇒ 消费端源码在位）。
4. `tests/unit/test_scheduler_compile_launchd_plane.py`（含 host 态用例，整体进不了 CI）里
   那两条按旧口径写的授权用例改为**委托 CI 可见判据本体**（同一实现，不留第二份规则）。

## 范围与不做

**做**

- `.omo/cron/registry.yaml`（3 条 `ssot_conflict` 正文）
- `tests/unit/gac/test_scheduler_launchd_registry_authorization.py`（新）
- `tests/unit/gac/test_panorama_facet_consumer_contract.py`（新）
- `tests/unit/test_scheduler_compile_launchd_plane.py`（2 例改为委托判据本体）
- `.github/workflows/governance-check.yml`（2 个 CI 步）
- 本 spec、台账条目、回执、复盘

**不做**

- **不降级那三条登记的 `status`** —— 会推翻 T10-359 已合入的 `--sync-reality` 对账裁定，
  并与 i2 不变式（`installed ⇒ active`）直接冲突（见背景①的三方对照）。
- 不改 `services.yaml` 的 `enabled` / `disabled_reason` —— 属 E5 类的全景裁定，
  归 `SERVICES-REALITY-PANORAMIC-RECON-E2E4E5`，且该债条明写须先重新物化清单。
- 不改 facet 契约本身（producer/consumer 对齐属 principal 裁决，见
  `PANORAMA-LAUNCHD-FACET-SCHEMA-MISMATCH` 的 `decision_needed`）。
- 不动机器级 launchd 装卸、不执行真实发布/迁移。
- 不动治理占比判据面（`GOVERNANCE_CEILING` / `WARN_THRESHOLD` / `GOVERNANCE_*`）。

## 已知取舍

- **判据只判「归属」不判「谁对」**：机器实装面与声明授权面是两个事实面，
  判据若要求「未授权即降级」，就得替 principal 裁定机器该卸载还是声明该放行 ——
  那是越权。故判据只要求矛盾**显式且有人负责**。
- **host 态文件保留一份委托**：本文件含读 `~/Library/LaunchAgents` 的用例，整体进不了 CI；
  授权口径的判据本体必须放在 gac 面才有 CI 可见性，本文件的两例改为按路径加载同一份实现
  （不复制规则文本），避免两处口径各写一遍。
- **facet 判据不执行两侧代码**：走 AST 静态解析，不导入 cockpit、不跑采集器 ——
  CI 与本机同口径，且干净检出里不依赖 `httpx` 等消费端依赖。

## 验收

1. `python3 -m pytest tests/unit/gac/test_scheduler_launchd_registry_authorization.py
   tests/unit/gac/test_panorama_facet_consumer_contract.py -q` 全绿；
2. `python3 -m pytest tests/unit/test_scheduler_compile_launchd_plane.py -q` 全绿
   （改口径前实测 `2 failed, 12 passed`）；
3. **变异对照（判据必须有牙齿）**：
   - 去掉某条的 `ssot_conflict` ⇒ 授权判据转红；
   - 把冲突文本引用的债条 id 换成不存在的 ⇒ 授权判据转红；
   - 给某条 active launchd 登记塞一个声明面没有的 label ⇒ 授权判据转红；
   - 造一处新的 facet 漂移（消费端给 `connectors` 加 schema 硬判）⇒ facet 判据转红；
   - 把生产端 `launchd_health` 的 schema 改成与消费端一致（漂移消失）⇒
     「背书债条不得仍挂 identified」那一例转红；
4. `python3 bin/scheduler-compile.py --probe-reality` 的 `mismatch_count` 仍为 0
   （本轮不动 `reality`/`status`，现实对账读数不得变化）；
5. CI：`governance-verify` job 全绿（新接入的两个步）；`gac-gate` 等既有 job 不回归。
