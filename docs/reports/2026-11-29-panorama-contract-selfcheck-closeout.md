# BET-Y2Q4-T10-369 收口回执 —— 契约与登记必须自洽

台账：`docs/plans/3y-bet-ledger.yaml` `BET-Y2Q4-T10-369`
spec：`docs/superpowers/specs/2026-11-29-panorama-contract-selfcheck.md`
交付 PR：#5696
复盘：`.omo/_knowledge/retros/BET-Y2Q4-T10-369.md`

## 0. 方案在交付前被订正（先说这件事）

本轮最初的做法是：把 3 条 `resident-launchd-*` 登记的 `status` 从 `active` 降级为
`proposed`，依据是同条目里早就写好的 `ssot_conflict`（2026-09-30 复核）。
推到 CI 后 `governance-verify` 的 `cron registry reality invariants gate` 转红，
分诊发现**三台更晚的仪器都指向相反方向**：

| 仪器 | 口径 | 2026-11-29 实测 |
|---|---|---|
| `scheduler-compile.py --sync-reality`（写回通道） | 实装 ⇒ `reality=installed` + `status=active` | T10-359 (`8007e954f`) 已用该通道把这三条对齐 |
| `tests/unit/test_cron_registry_reality_invariants.py` i2 | `reality ∈ installed ⇒ status = active` | 降级直接违反该不变式 |
| `scheduler-compile.py --probe-reality`（只读对账） | 登记面 vs 机器实装 | 三条 `drift=False`、`mismatch_count=0` |

⇒ 降级会推翻两天前已合入的对账裁定，并与一条常驻不变式冲突。
最终交付**不动 `status` / `reality`**，只订正冲突说明的事实，并落一条**归属型**判据。

## 1. 变更面

5 个 lane-separated commit（`.omo/**` → `governance_state`；`.github/workflows/**`
与 `tests/unit/gac/**` → `governance_code`；`tests/unit/**` 其余 → `code`；
`docs/**/*.md` → `docs`；`docs/**/*.yaml` → `docs_data`）：

| commit | 文件 | 变更 | lane |
|--------|------|------|------|
| `891eeebc4` | `.omo/cron/registry.yaml` | +27/-6（3 条 `ssot_conflict` 正文订正；**`status`/`reality` 零改动**） | governance_state |
| `836e4b7f8` | `tests/unit/gac/test_scheduler_launchd_registry_authorization.py` | +87/-50（判据口径改为归属型） | governance_code |
| | `.github/workflows/governance-check.yml` | +2/-2（CI 步注释同步新口径） | governance_code |
| `353982bb4` | `tests/unit/test_scheduler_compile_launchd_plane.py` | +22/-63（2 例改为委托判据本体） | code |
| `d53619e9d` | `docs/plans/3y-bet-ledger.yaml` | +18/-34（T10-369 条目订正） | docs_data |
| `8f363b9e6` | `docs/superpowers/specs/2026-11-29-panorama-contract-selfcheck.md` | +64/-35（spec 订正 + 重算 digest） | docs |

合并 SHA：`3b21c13690873a09b7069b479c4f78f194c25fbd`（squash-merge 进 `origin/main`）。

**未触碰**：`projects/ecos` gitlink、`projects/cockpit` 子模块内容、`bin/panorama/**`、
`bin/scheduler-compile.py`、任何机器级 launchd 安装态。

## 2. 判据

### 2.1 判据一 —— launchd 登记的授权归属（`tests/unit/gac/test_scheduler_launchd_registry_authorization.py`，4 例）

只读仓内 `registry.yaml` + `services.yaml` + `.omo/debt/items/`，不碰机器态：

- `test_registry_has_launchd_plane_entries`：前提自证（登记面确有 active 的 launchd
  条目，否则后两例空转）；
- `test_active_launchd_entries_are_declared_in_services_registry`：(a) `active` + `planes`
  含 `launchd` 的登记必须在 `services.yaml` 里**有声明**（查无 label ⇒ 红）；
- `test_unauthorized_active_launchd_entries_are_owned_by_a_registered_debt`：(b) 声明为
  `enabled=false` 的 `active` 登记**允许存在**（机器实装事实与授权事实是两个面，
  本判据不判谁对），但必须带 `ssot_conflict`，且该文本必须引用一条**在册债条**
  （`.omo/debt/items/` 下确有对应文件）——「未授权但在跑」必须落到某个负责人名下，
  **不允许静默**；
- `test_debt_registry_is_readable`：前提自证（债条目录读得到 id，否则上一例会把所有
  引用判成悬空）。

授权口径**只看 `enabled`**：`generate: false` 是 observe-only 合法形态（本仓不生成
该 plist，但服务本就该被安装），不减授权 —— 否则会把本机真实在跑的服务误杀。

**为什么不是「未授权即降级」**：那等于判据替 principal 裁定机器该卸载还是声明该放行
—— 越权。判据的职责是要求**矛盾显式且有人负责**。

### 2.2 判据二 —— panorama facet 生产/消费契约（`tests/unit/gac/test_panorama_facet_consumer_contract.py`，4 例）

读数取**源码 AST 静态解析**，不执行采集器、不导入 cockpit：

- `test_extractor_reads_both_sides`：抽取器自证（facet 映射抽空 / 消费端无 schema 期望 /
  生产端函数缺失 ⇒ 转红，防「按构造就绿」）；
- `test_no_undocumented_facet_contract_drift`：消费端要的 facet 生产端必须产出；消费端声明了
  schema 期望的 facet，生产端 schema 必须一致（**生产端缺 schema 同算漂移** —— 消费端按
  schema 硬判不等会整块丢弃）；漂移必须在册债条背书；
- `test_known_drift_is_still_registered`：已知漂移（`launchd_health`）的背书债条
  `PANORAMA-LAUNCHD-FACET-SCHEMA-MISMATCH` 必须在册（债条被删/注销即转红）；
- `test_known_drift_debt_matches_actual_state`：契约若已修好，背书债条不得仍挂 `identified`。

### 2.3 实测读数

```
$ uv run --with pyyaml --with pytest --with pytest-timeout python -m pytest \
    tests/unit/gac/test_scheduler_launchd_registry_authorization.py \
    tests/unit/gac/test_panorama_facet_consumer_contract.py \
    tests/unit/test_scheduler_compile_launchd_plane.py -q
21 passed in 2.35s

$ python3 bin/scheduler-compile.py --probe-reality
mismatch_count = 0

$ uv run --with pyyaml python bin/plan/bet-ledger.py lint
OK -- 618 bets, 17 tracks, no errors

$ python3 bin/gac/debt-integrity-check.py
[DEBT-INTEGRITY] ✅ All 145 seed items exist on disk and every items/*.yaml is registered
```

改前同一条 host 态用例的实测读数：`2 failed, 12 passed`
（`test_active_launchd_entries_are_authorized_by_services_registry` 与
`test_downgraded_entries_carry_ssot_conflict_trace`）→ 本轮 `13 passed`。

### 2.4 变异对照（判据有牙齿）—— 5 处

变异全部在**仓外隔离副本**（`/tmp` 影子树：把判定所需的那棵树复制过去，让用例的
`_repo_root()` 在影子树里解析出影子根）上施加，仓内真实文件全程未被变异。

| 变异 | 期望 | 实测 |
|------|------|------|
| 去掉某条的 `ssot_conflict` | 判据一「未授权但无冲突说明」转红 | `1 failed, 3 passed` ✓ |
| 冲突文本引用的债条 id 换成不存在的 | 判据一「未引用在册债条」转红 | `1 failed, 3 passed` ✓ |
| 塞一个声明面没有的 active launchd label | 判据一「登记面声明了授权面没有的服务」转红 | `1 failed, 3 passed` ✓ |
| 消费端给 `connectors` 投影加 schema 硬判（新漂移） | 判据二「漂移必须有债条背书」转红 | `1 failed, 3 passed` ✓ |
| 生产端 `launchd_health` schema 对齐消费端（漂移消失） | 判据二「债条不得仍挂 identified」转红 | `1 failed, 3 passed` ✓ |

对照组（未变异）两个判据文件均全绿（4 passed / 4 passed）。

### 2.5 门禁侧可见性

两条判据接入 `.github/workflows/governance-check.yml` 的 `governance-verify` job：

```yaml
- name: launchd registry authorization gate
  run: python3 -m pytest tests/unit/gac/test_scheduler_launchd_registry_authorization.py -q
- name: panorama facet consumer contract gate
  run: python3 -m pytest tests/unit/gac/test_panorama_facet_consumer_contract.py -q
```

该 job `submodules: recursive` ⇒ `projects/cockpit` 检出在位（判据二要读消费端源码）。

**为什么不是把既有 `tests/unit/test_scheduler_compile_launchd_plane.py` 整份接进 CI**：
该文件含读本机 `~/Library/LaunchAgents` 的用例（host 态依赖），在 CI 的干净检出里
必然失真。本轮接进 CI 的是它的**可 CI 化子集**（只读仓内文件），覆盖面刻意重叠 ——
取舍已写进 spec 的「已知取舍」。host 那份的两条授权用例改为**按路径加载同一份判据
本体**，不复制规则文本。

## 3. 实机读回（2026-11-29，本机 launchd，只读）

未装/卸任何 launchd 作业。

```
$ launchctl list | grep com.l4.resident | wc -l
9
  com.l4.resident.promote / execute / inbox / signals
  com.l4.resident.sediment / event-ingest / decision / heartbeat / monitor

$ ls ~/Library/LaunchAgents/ | grep resident-daemon
com.omostation.resident-daemon.plist.disabled-wave5
```

即：`services.yaml` 里被引用为兜底者的 `com.omostation.resident-daemon` **未装载**
（plist 仍是 `.disabled-wave5`），实际在承担覆盖的是这 9 条单角色 job；
`disabled_reason`（TASK-F54F176A, 2026-09-28）的前提**已不成立**。

登记面读数不变：`--probe-reality` 的 `mismatch_count = 0`（本轮未动 `reality`/`status`）。

## 4. 回滚

```bash
# 回滚本轮全部登记面改动（只动 .omo/cron/registry.yaml，不碰 gitlink、不碰机器态）
git checkout origin/main -- .omo/cron/registry.yaml
```

回滚后 3 条 `ssot_conflict` 正文回到 2026-09-30 版本（`status`/`reality` 本就没变，
故现实对账读数不变）。

判据侧无需回滚：两条新用例与 2 个 CI 步是纯新增，删掉即恢复原状；保留它们不会让任何
既有读数变红。

## 5. 持久性边界诚实声明

- **本轮未做**：机器级 launchd 装卸、未执行真实发布/迁移、未改 `projects/cockpit` 与
  `projects/omo` 的任何文件。
- **仍在 principal 手上（E5 错位类）**：3 条 `resident-launchd-*` 的
  `services.yaml enabled=false` 与机器实装面在跑之间的错位，归在册债条
  `SERVICES-REALITY-PANORAMIC-RECON-E2E4E5`。该债条明写「计数系 sweep 时点读数，
  立案后 reality 已移动，不得沿用本条计数直改」，故本轮**不替它下结论** ——
  是把 `services.yaml` 改回 `enabled=true`，还是把机器侧这 3 条卸掉，属全景 BET /
  principal 裁决。本仓不改机器态。
- **仍在 principal 手上（契约裁决）**：`PANORAMA-LAUNCHD-FACET-SCHEMA-MISMATCH` 的
  A/B 选项（生产端对齐消费端契约 / 消费端对齐生产端契约）—— 本轮只把这条漂移
  **钉住不许静默扩大**，没有替 principal 做裁决。
- **本轮新登记的债条**：`OMO-DEBT-WORKFLOW-LOCK-LEAK-ON-CONFLICT` ——
  `agent-workflow start` 在部分锁已取、后续锁冲突时**不回滚已获取的锁**
  （`projects/omo/src/omo/workflow/lifecycle_locks.py` 的 `except WorkflowError: raise`
  分支绕过回滚），留下无 run 记录的孤儿锁，把该 BET 的后续 `start` 挡在 TTL 内。
  改动落在 `projects/omo` 子模块，未在本轮排期，故本轮**只登记不落刀**。
- **CI 可见性残余缺口**：`tests/unit/test_scheduler_compile_launchd_plane.py` 整体
  进不了 CI（host 态用例）。本轮把其中**授权口径**的部分抽到 `tests/unit/gac/` 取得了
  CI 可见性，但该文件里其余 host 态用例（C1 label 差集 / C5 排程差）**仍只有本地
  可见性**。这属既有缺口，未在本轮扩大范围。
