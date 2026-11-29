---
schema: md/v1
status: completed
lifecycle: evidence
owner: governance-agent
last-reviewed: 2026-11-29
type: report
bet_id: BET-Y2Q4-T10-370
title: BET-Y2Q4-T10-370 收口回执 —— 告警总体读数自带源树出处
---

# BET-Y2Q4-T10-370 收口回执 —— 告警总体读数自带源树出处

> 合并 SHA: `58bc553a58b53ded09e8daad1be354a8a1f39ede`（PR #5686，squash；3 个 lane 单 commit 合为 1 个 merge commit）
> 追加合并 SHA: `d63dad8a96ce4fd7528b1cb2848b2ce7fb14838b`（PR #5688，squash；读预算修复的 2 个 lane 单 commit）
> 规格: `docs/superpowers/specs/2026-11-29-panorama-debt-source-provenance.md`（`spec_version 1.0.0`，digest `sha256:247b221950d232c8ee513fb241fc91a9b0a8e532f05bb36c1c6fee2a98f0da51`）

## 1. 变更面

| 路径 | 变更 | lane |
|------|------|------|
| `bin/panorama/panorama-collect.py` | 新增 `collect_debt_source_observation()` / `_origin_kind()` / `_debt_source_phrase()`；`collect_debt()` 与 `collect_alerts()` 携带 `source` 与 `hidden`；债务告警增 `debt_id`/`debt_status`/`debt_path`；`collect_agent_visibility()` 增顶层 `debt_source` 与 triage 动作出处措辞。**追加**：`collect_code_root_health()` 的读预算由「全部读共享一个 10s deadline」改为「单读 10s + 整体 30s 上限」（见 §2.5） | code |
| `bin/panorama/assets/host/panorama-collect-main.py.asset` | 宿主采集器镜像同步（与仓内源逐字一致；本轮追加修复后 sha256 `1c71ee1faa430032c65d30963ebb7c66ec0729ba7eac0ff3efb76f6deeb4fd3a`） | other |
| `tests/unit/test_panorama_debt_source.py` | 新增 7 条判据用例 | code |
| `tests/unit/test_panorama_gate_projection.py` | `_health_fixture` 增加选取并执行 `_OFFICIAL_ORIGIN_URLS` 赋值节点（该夹具只 exec 指定节点，模块级常量被提出后必须显式选入）；**追加**：夹具新增 `git` 慢读 shim 与两个预算常量的选取，新增 1 条 per-read 预算判据（见 §2.5） | code |
| `.omo/debt/items/PANORAMA-DEBT-POPULATION-SOURCE-STALE.yaml` | 新增债条（经 `omo governance ingress-debt` 落地；`seed_items` 恰好登记一次）。**追加**：合并后复核把三件机器级动作并入原条目的 `decision_needed`（A 段=读契约三选一，B 段=发布/排程/刷新三件套），**原地增量更新**，未新建条目；`lifecycle_state` / `severity` / `weight` 未改（仍 `identified` / `high` / 原权重） | governance_state |
| `.omo/_truth/registry/debt.yaml` | `seed_items` 追加 1 条（追加更新未再追加，条目数仍为 1） | governance_state |
| `docs/superpowers/specs/2026-11-29-panorama-debt-source-provenance.md` | 规格（`spec_version 1.0.0`） | docs |
| `docs/plans/3y-bet-ledger.yaml` | 台账条目（本 BET 插入一条；`total_bets 614 → 615`） | docs_data |
| `.omo/_knowledge/retros/BET-Y2Q4-T10-370.md` | 复盘 | governance_state |
| `docs/reports/2026-11-29-t10-370-debt-source-provenance-closeout.md` | 本回执 | docs |

## 2. 线上实测（读数归属与口径）

### 2.1 缺陷的原始读数

运行期 `PANORAMA_CODE_ROOT` 指向托管镜像克隆 `~/.local/share/zhixing-dashboard/code-main`：

| 读数面 | 值 |
|--------|-----|
| 克隆 HEAD | `92183b493e010f3ec8fd30ce5e2b22b84d37f955`（committed 2026-11-25T21:29:49+08:00） |
| 官方 main（本次基线） | `b2ef19eed78397d1eb0af67a93e2a2d551530876` |
| 落后 | **91 个提交**（`git rev-list --count 92183b493..b2ef19eed` = 91） |
| 克隆 `origin` | 本地路径 `/Users/xiamingxing/Workspace` ⇒ `HEAD == refs/remotes/origin/main` 恒成立（**自证**，非新鲜度） |

逐文件按采集器自身的 `_debt_state` 口径比对：

| 读数面 | 镜像 `code-main` | 规范检出 |
|--------|------------------|----------|
| 债务条目总数 | 128 | 140 |
| 开放债务 | 39 | 45 |
| 开放且 high | 11 | 11（**构成不同**） |
| 仓内已终态却在镜像中仍记为开放 | 2（含 1 条 high 已闭：`OMO-DEBT-CONFLICT-MARKER-LONE-BASE-MARKER-INVISIBLE`） | 0 |
| 仓内条目在镜像中缺失 | — | 12（其中 8 条仓内为开放态，含 1 条 high：`RUNTIME-PROJECTIONS-STATE-ROOT-NO-WRITER`） |

两侧「开放且 high」都是 11，是**两组不同条目凑成的同一个数**：镜像多一条已闭的 high（假阳性），
少一条真开放的 high（假阴性）。只看聚合计数永远看不出这件事。

> 同口径重测的记账（replay 的依据）：11-28 首测用「面板计数 vs 规范检出」得出
> 「7 条缺失、5 条 high、1 条假阳性」；11-29 改用**逐文件 + `_debt_state` 口径**重测，
> 数字变成 **12 / 8 / 2**。差因有二：口径不同（首测没走 `lifecycle_state` 映射）、
> 基准不同（规范检出两天内前进）。⇒ 面板计数与规范检出计数**是两个量，必须同口径重算**；
> 首测的数字已作废，本回执与台账一律用二测口径。

### 2.2 判据（`tests/unit/test_panorama_debt_source.py`，7 条）

```
$ uv run --with pytest --with pytest-timeout --with pyyaml python -m pytest \
    tests/unit/test_panorama_debt_source.py -q
7 passed
```

| 用例 | 断言 |
|------|------|
| `test_debt_source_observation_reports_tree_identity` | 官方 origin 下 `origin_kind=official_github`、`tracking_ref_authoritative=True`、`tracking_ref_basis=upstream_main` |
| `test_debt_source_marks_local_mirror_tracking_ref_as_unproven` | 本地路径 origin 下 `tracking_ref_authoritative=False`、`basis=local_mirror_only`，措辞含「currency is unproven」 |
| `test_debt_source_stays_unknown_when_git_read_fails` | git 读失败 ⇒ `status=UNKNOWN` / `value=None` / `source_digest=None` / `error_class=debt_source_git_read_failed` |
| `test_debt_alerts_carry_item_identity` | 债务告警带 `debt_id` / `debt_status` / `debt_path`，已闭条目不进告警 |
| `test_alerts_report_truncation_and_carry_source` | 32 条总体 ⇒ 列表 30 条 + `hidden=2`，并携带 `source` |
| `test_debt_report_flags_its_own_truncation` | 18 条总体 ⇒ `debts` 15 条 + `hidden=3` |
| `test_agent_brief_names_the_alert_source_tree` | brief 顶层 `debt_source`；`triage-high-alerts` 的 detail 含树根 + HEAD 短哈希 + 「currency is unproven」 |

### 2.3 回归

```
$ uv run --with pytest --with pytest-timeout --with pyyaml python -m pytest \
    tests/unit/test_panorama_*.py tests/unit/test_zhixing_*.py -q
389 passed in 53.53s        # 源树出处改动后
391 passed in 86.99s       # 追加读预算修复后（+2 条参数化判据）
```

宿主镜像与仓内源逐字节一致（同一 sha256），镜像守卫 `tests/unit/test_panorama_collector_mirror.py` 不回归。

### 2.4 活投影读回（2026-11-29T01:00:48Z）

线上最新 revision 的 `data.json`（`~/.local/share/zhixing-dashboard/revisions/<latest>/data.json`）实读：

| 活面 | 读数 |
|------|------|
| `/debt` | `total=128` · `open=39` · **`debts` 只列 15 条** |
| `/alerts` | `total=39` · `high=11` · **`alerts` 只列 30 条** |
| `/alerts/alerts[0].source` | `"debt"`（旧语义 = 告警类别；新采集器把出处对象放在**容器级** `source`，不与每条的类别串冲突） |
| `hidden` / `debt_source` | **不存在**（全量递归检索 0 命中） |

两条佐证：① 活面的 `128 / 39 / 11` 与 §2.1 的镜像侧读数**逐项相等** ⇒ 线上确实在读那棵
落后 91 提交的克隆；② 活面把 `128` 条压成 15 条、`39` 条压成 30 条且**不给截断提示**
⇒ 本 BET 要修的「静默降级」在生产面上正在发生（这不是夹具读数）。
同时确认运行面仍跑旧采集器（无 `hidden` / `debt_source`）⇒ §5 的边界声明由推断升级为实测。

### 2.5 附：健康观测读预算修复（预存 flake 收口）

§2.1 之外，本轮还把复盘里登记为「未闭合并移交」的预存 flake 收口了 —— 即
`collect_code_root_health()` 把全部 git 读与远程 `gh` 观测压在一个 **10 秒共享
deadline** 内。

| 项 | 内容 |
|----|------|
| 缺陷 | 负载高峰下前面的慢读耗尽共享预算 ⇒ 后面的读被整段跳过 ⇒ `verdict` 从 `STALE` 退成 `UNAVAILABLE`（方向 fail-closed，但读数丢失） |
| 修复 | 读预算按读计：单读 `_HEALTH_READ_BUDGET_SECONDS = 10.0`，整体再由 `_HEALTH_TOTAL_BUDGET_SECONDS = 30.0` 封顶；每次 `read()` 取 `min(整体上限, 本次读起点 + 单读预算)` |
| 语义边界 | **身份闸门语义未改**：origin 校验、remote-first 取证、fail-closed 全部保留；只改预算分配 |
| 代价 | 最坏耗时由 10s 变为 30s（正常负载下不变） |
| 判据 | `tests/unit/test_panorama_gate_projection.py::test_code_root_health_read_budget_is_per_read_not_shared`（collector 与 host-asset 两路） |

判据自证（同一用例，两种实现）：

| 实现 | 读数 |
|------|------|
| 旧（共享 10s） | `AssertionError: assert 'UNAVAILABLE' == 'PASS'` —— **2 failed**（collector / host-asset） |
| 新（单读 10s + 整体 30s） | `2 passed` |

判据用真实预算构造慢读（每次 git 读 2.1s，5 次本地读累计 10.5s > 旧共享预算），
**没有**靠改小预算常量来制造差异 —— 旧实现里根本没有这两个常量，patch 预算会让判据
在旧实现上仍然绿，等于没钉住。

**交付面**：本项是**追加交付**，不属页首 PR #5686 的合并内容（页首 SHA 只覆盖 §2.1–§2.4
的源树出处改动）。它随独立 PR #5688 交付并 squash 合并为 `d63dad8a96ce4fd7528b1cb2848b2ce7fb14838b`，
按 lane 纪律拆为 `fix(panorama)`（采集器 + 判据，`code`）与 `chore(panorama)`（宿主镜像，`other`）
两个 commit；本回执其余各节不因这次追加而失效（§2.1–§2.4 的读数与合并 SHA 均未改动）。

### 2.6 合并后复核：两个宿主平面执行的不是同一份采集器（2026-11-29 实测）

合并 PR #5686（`58bc553a`）后重测宿主，发现**两个宿主平面跑的采集器不是同一份**：

| 平面 | 产物 | 采集器副本 | sha256 | 含 `hidden` / `collect_debt_source_observation` |
|------|------|-----------|--------|------------------------------------------|
| A · state 根 brief | `~/.local/state/omostation/prod/runtime/dashboard/agent-brief.json`（01:23:55Z） | `~/.local/opt/omostation-publisher/bin/panorama/panorama-collect.py` | `0c3e1099…`（= `58bc553a` 的仓内副本，逐字节一致） | ✅ 三处 `hidden` + 出处函数 |
| B · dashboard 投影 | `~/.local/share/zhixing-dashboard/revisions/<id>/{data.json,agent-brief.json}`（连续两个 revision：01:30:23Z / 01:35:14Z） | `releases/8f43efed…/panorama-collect-main.py`（部署根副本 `2855f76e…` 同为 pre-BET） | `45046a1a…` | ❌ 均无 |

读数后果：

- 平面 A：brief 顶层 `debt_source.status=OBSERVED`，`origin_kind=official_github`、
  `tracking_ref_authoritative=true`、`tracking_ref_basis=upstream_main`，
  `code_root=~/.local/opt/omostation-publisher`、`head_oid=be17f2fe8…`，
  `provenance.collector_sha256=0c3e1099…` ⇒ **本 BET 交付的出处函数已在真实代码根上求值并落出读数**。
- 平面 B：`/debt` = `total 128 / open 39`（`debts` 15 条）、`/alerts` = `total 39 / high 11`（30 条），
  **无 `hidden`、无 `source`**；revision 内的 `agent-brief.json` 同样无 `debt_source`
  ⇒ 面板读数仍与 §2.1 的陈旧镜像读数**逐项相等**，静默截断在生产面上仍在发生。

⇒ §5 那句「宿主运行面尚未更新」按平面细分后须修正：**publisher 平面已更新、dashboard 部署面未更新**。
（`com.omostation.zhixing-projection-fullrefresh` 每 180s 跑 publisher 侧采集器，但其 `git fetch`
当前报 `Empty reply from server` rc=128，尚未产出新 revision；产出这两个 revision 的是部署面自己的刷新作业。）

### 2.7 brief 排第一位的红门禁：fresh 检出复测 + 巡检自身停摆

Agent Brief（01:23:55Z）列 `resolve-failing-gates: A3, A9, RF0`，并自带告诫「陈旧克隆或已自愈的
gitlink 会让已列门禁变绿」。在 fresh 检出复测：

| 门禁 | brief 读数 | fresh 检出复测 | 判定 |
|------|-----------|----------------|------|
| A3 Governance Python | FAIL | `bin/gac/gate-health-check.py --json` → `A3 Governance Python ok=true`（`Governance semantic gate: PASS`） | brief 读数来自陈旧平面，已自愈 |
| RF0 | FAIL | `bin/gac/ruflo-rf0-verify.py --json` → `ok=true`，6 项 checks 全 true | 同上 |
| A9 | FAIL | A9 的判定源就是 dashboard 投影（`gate-evidence-receipt.py` / `execution-environment-steward.py`），而该投影由 §2.6 平面 B 的 pre-BET 采集器产出 | 未自愈，与部署面陈旧**同源**，非独立缺陷 |

更硬的一条证据：**本该每小时报出这件事的巡检自己没有在跑。**

| 读数面 | 值 |
|--------|-----|
| 仓内模板 | `bin/ops/launchd/com.omostation.zhixing-host-drift.plist`：含 `StartCalendarInterval`(:23) + `PATH=/opt/homebrew/bin:…` + `WorkingDirectory=/Users/xiamingxing/Workspace` |
| 已装副本 | `~/Library/LaunchAgents/com.omostation.zhixing-host-drift.plist`（2026-10-28 写入）：**无 `StartCalendarInterval`**、无 PATH 覆盖，`ProgramArguments` 指向 `~/.local/opt/omostation` |
| launchd 状态 | `launchctl print gui/501/com.omostation.zhixing-host-drift` → 已加载但 `runs = 1`、`last exit code = 1`（= `check` 发现漂移的退出码），stdout 最后写入 2026-11-21 18:17 ⇒ **该巡检自那以后没有再跑过** |
| 手工复跑（只读） | `python3 bin/gac/zhixing-host-sync.py check` → rc=1、`ok=false`，漂移清单含 **`panorama-collect-main.py`（仓库 `4a11535352a3156f` ≠ 运行时 `45046a1ad942f044`）** 与 `workbench_ui.js`；同时 `source_tree` 读数 `behind_origin_main=25`、`stale=true`（canonical 检出自身也落后 25 个提交） |

⇒ 采集器漂移的**检测能力本来是有的**（`HOST_FILES` 里 `panorama-collect-main.py` ↔
`bin/panorama/assets/host/panorama-collect-main.py.asset` 就在检查面上，`check` 手工复跑会点名它），
**缺的是巡检的排程** ⇒ 这份漂移自 10 月起无人报告。机器级三件套见 §5 与债条。

## 3. 交付面与 lane 判据

本 PR 拆 3 个 commit，每个 commit 单 lane（`bin/change-lane-check.py --staged` 逐次 PASS）：

| commit | 内容 | lanes |
|--------|------|-------|
| `feat(panorama)` | 采集器 + 2 份测试 | `code` |
| `chore(panorama)` | 宿主镜像 | `other` |
| `docs(governance)` | spec + 台账 + 债条 + `seed_items` | `docs,docs_data,governance_state` |

镜像与源分属 `code` / `other` 两 lane 且 `{code, other}` 不在允许组合内，只能拆开；
最终树两者逐字节一致，squash 合并后 main 只见到一致的树。

追加的读预算修复按同样纪律拆开：`fix(panorama)`（采集器 + 判据，`code`）与
`chore(panorama)`（宿主镜像，`other`）；镜像与源仍逐字节一致。

## 4. 回滚

| 场景 | 处置 |
|------|------|
| 读数形状被判错 | 改动集中在 `collect_debt_source_observation()` 一族；回退 `bin/panorama/panorama-collect.py` 与宿主镜像两个文件即恢复原形状（本 PR 为 squash 合并，回滚即 revert 该 merge commit） |
| 债条口径被判错 | `.omo/debt/items/PANORAMA-DEBT-POPULATION-SOURCE-STALE.yaml` 与 `.omo/_truth/registry/debt.yaml::seed_items` 一并 revert（两者是一个 broker 命令的两个落点） |
| 台账条目被判错 | `docs/plans/3y-bet-ledger.yaml` 单条 revert，`total_bets` 同步减 1 |
| 读预算分配被判错 | 改动集中在 `collect_code_root_health()` 内的 `read()` 预算分配与两个模块级常量；回退采集器与宿主镜像两个文件即恢复「共享 10s」旧行为（语义闸门不受影响） |

本 BET **不产生任何机器级副作用**（无 launchd 改写、无镜像刷新、无发布、无 sudo）⇒ 无运行面回滚面。

## 5. 持久性边界（诚实声明）

- 本次改动**只落到一个宿主平面**：publisher 平面（`~/.local/opt/omostation-publisher`，
  其采集器副本与 `58bc553a` 逐字节一致）已在执行新采集器 —— brief 顶层带 `debt_source`，
  `origin_kind=official_github`、`tracking_ref_authoritative=true`（§2.6 平面 A）。
- **dashboard 部署面未更新**：`releases/8f43efed…/panorama-collect-main.py`
  （sha `45046a1a…`）仍是 pre-BET 副本 ⇒ 面板 `data.json` 仍无 `source` / `hidden`，
  债务/告警计数仍是 `128 / 39 / 11` 的陈旧读数（§2.6 平面 B，连续两个 revision 实读）。
  原稿那句「宿主运行面尚未更新」按平面细分后即此 —— **不是「整个宿主没更新」，是「publisher 已更新、部署面未更新」**。
- 本轮**未执行任何一次真实发布**（`zhixing-host-sync.py publish` 未跑）。
- 本轮**未做机器级重锚**（不刷 `code-main`、不改 launchd plist、不动运行期安装位）。
  待 principal 裁决的机器级三件套（依 §2.6 / §2.7 实测）：
  ① 重新发布采集器到 dashboard 部署面（否则静默截断继续在生产面发生）；
  ② 恢复漂移巡检的排程（已装 plist 缺 `StartCalendarInterval`，`runs=1` 后不再跑）；
  ③ 刷新落后 25 个提交的 canonical 检出（发布源本身是陈旧的）。
  三件套已与原债条合并立案，见 `PANORAMA-DEBT-POPULATION-SOURCE-STALE::decision_needed`。
- 因此 `value` 轴为 `NOT_PROVEN`（治理类交付：机器级动作待 principal 裁决）。
  `operational` 轴的判读口径见 §5.1 —— 「读数路径已在运行期真实数据源上求值」
  与「运行面已切换到新采集器」是两件事，本回执不把后者说成已发生。

### 5.1 operational 轴四键对照（判读口径）

| 键 | 本 BET 的证据 | 出处 |
|----|---------------|------|
| `live_canary` | 新采集器函数在**运行期真实克隆** `~/.local/share/zhixing-dashboard/code-main` 上求值，产出真实读数（HEAD `92183b493` / origin 为本地路径 / 落后 91 提交），不是夹具、不是 mock；并已从线上最新 revision 的 `data.json` **实读**确认活面读数与之逐项相等。合并后又取得第二条独立证据：publisher 平面在**官方 origin 的真实检出**（`origin_kind=official_github`）上产出 `debt_source.status=OBSERVED`，且 `provenance.collector_sha256` 与仓内合并版逐字节一致 | §2.1、§2.4、§2.6 |
| `fresh_receipt` | 该读数自带 commit 提交时间（2026-11-25T21:29:49+08:00）与采集时刻，可判定新鲜度；活投影自带 `generated_at=2026-11-29T01:00:48Z`；来源形态（origin URL）一并落进读数；publisher 侧读数另带 `head_committed_at=2026-11-29T09:12:33+08:00` 与 `observed_at` | §2.1、§2.4、§2.6 |
| `replay` | 同口径重测可复现：首测因口径不同（未走 `_debt_state`）得出 7/5/1，二测改为逐文件同口径后订正为 12/8/2，差异已逐项归因（口径 + 基准） | §2.1 注记、retro §2 |
| `cleanup` | 本轮零机器级副作用：唯一落点是 broker 落地的债条 + `seed_items` 各一次，无临时产物、无发布、无待回滚面 | §1、§4 |

**这条轴不覆盖的范围（必须同读）**：dashboard 部署面仍跑 pre-BET 采集器 ⇒ 活 `data.json`
仍无 `source` / `hidden` 字段（§2.6 平面 B）；`operational: PROVEN` 的含义是「读数路径已在运行期
真实数据源上求值、可重放、无残留」，**不是**「运行面已切换到新采集器」。后者需要
重新发布 + 恢复巡检排程 + 刷新陈旧检出，属 principal 窗口（见 §5 与债条 `decision_needed`）。

## 6. 预存失败（不在本 diff 阻断面内）

| 检查 | 读数 | 判定 |
|------|------|------|
| `make gac-local-gate` → `check-governance-ratio` | `ratio 48.1% > ceiling 40%`（160 run / 77 governance / 83 flex） | **预存**：读数来自 `.omo/_delivery/agent-workflows/runs/**`（被 gitignore），主仓检出上同读数同 FAIL；CI 干净检出里无 run 历史 ⇒ `measured=false`，不在 CI 阻断面内。禁止为消警改 `GOVERNANCE_CEILING` |
| `make gac-local-gate` → `change-lane-check` | 交付前 `FAIL mixed lanes=code,docs,docs_data,governance_state,other` | 已在交付面消解：拆 3 个单 lane commit，提交后该检查 PASS |

## 7. 结论

- done_when 八条全部达成（仓面）：源树身份观测可自证且不编造；本地路径 origin 下
  跟踪引用不自证；`collect_debt()` / `collect_alerts()` 携带 `source`；告警带条目身份；
  两处截断量都报 `hidden`；brief 顶层带 `debt_source` 且 triage 措辞含出处；
  宿主镜像与源逐字一致；7 条新用例 + 389 条回归全绿。
- 三轴判定：`engineering=VERIFIED`（合并 commit 见页首 + 测试/差异/回滚四项）、
  `operational=PROVEN`（口径与边界见 §5.1）、`value=NOT_PROVEN`；
  `overall_state=delivery_accepted`。
- 本次读出的陈旧总体本身已立案为可查的债（`PANORAMA-DEBT-POPULATION-SOURCE-STALE`）。
  合并后复核把它的处置口径从「机器级三选一」收窄为三件具体动作（§5）：重新发布采集器到
  dashboard 部署面、恢复漂移巡检的排程、刷新落后 25 个提交的 canonical 检出 —— 均属
  principal 窗口，本轮未执行。
- 顺带证伪了一条「已列门禁即当前缺陷」的读法：brief 列 A3/A9/RF0 红，A3 与 RF0 在 fresh
  检出复测**已绿**，A9 与部署面陈旧**同源**（§2.7）—— 红门禁的判定源本身是陈旧平面的产物。
- 收口腿的受管 run：`20261129T005839Z-project-doc-change-0e0a0270`
  （工作流 `project-doc-change`，锁范围 `docs` + `doc-ssot`，未取 `root-gate`）。
  台账写面 `docs/plans/3y-bet-ledger.yaml` 在本轮被同侪活 run
  `20261129T001250Z-bet-execution-4144efba` 的 A2A path lock 覆盖，
  **未强抢**（他人 run 仍 active、其 PR #5684 仍 open）⇒ 台账证据矩阵的入账
  待该锁释放后单独成腿，判据与本回执一致。
