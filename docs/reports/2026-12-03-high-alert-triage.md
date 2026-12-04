---
schema: md/v1
schema_version: report/v1
status: active
lifecycle: receipt
owner: governance-agent
last-reviewed: 2026-12-03
type: triage-report
bet_id: BET-Y2Q4-T10-391
title: 12 条高危告警分诊 —— 逐条分类结论与处置归属
---

# 12 条高危告警分诊 —— 分类结论报告

> 契约：[`docs/superpowers/specs/2026-12-03-high-alert-triage.md`](../superpowers/specs/2026-12-03-high-alert-triage.md) ·
> 证据面：[`docs/reports/2026-12-03-high-alert-triage-evidence.json`](./2026-12-03-high-alert-triage-evidence.json) ·
> BET：`BET-Y2Q4-T10-391`

## 0. 结论

| 类 | 含义 | 条数 |
|---|---|---|
| **A** | 真债 · 当前红（判据在当前运行态复现为红） | **4** |
| **B** | 真债 · 当前绿（机制仍在，读数为绿；门禁绿不构成免修证据） | **6** |
| **C** | 陈旧装置（装置已退役，登记面还在） | 0 |
| **D** | 硬件/权限/观测窗口（当前无法观测，**不因测不了记绿**） | **2** |
| **E** | 裁决窗口（只等一个人裁决，不动实现） | 0 |

- **12 条里 4 条当前正红**（A），红因各不相同，且都有可复跑命令与失败输出；**红不是今天才出现的** —— 逐条回溯了显形时点：占比门在 **2026-11-25** 越过 40% 线（前一日 36.15%）、mini 备份的 `EPERM` 首次出现在 **2026-11-26**、仓根 brief 的写方绑定自 **2026-11-23** 起就没有写者。今天唯一发生翻转的是 SC-1：它先在 07:45 由绿翻红（`#5761`），又在 09:05 由红翻绿（`#5764`）—— 详见 §1。
- **6 条当前读数为绿**（B），但机制缺陷逐条仍在，绿是"此刻没被触发"或"绿来自把对象排除出比较面"，不是"已修复"。其中 SC-1 的绿属于后者，是本轮最重要的发现（§3 B4）。
- **2 条不是绿**（D）：4.1T 盘当前不在任何一台主机上挂载，掉线频次与热层备份状态**无法观测** —— 按规格约束不得记绿。
- **C / E 为 0 不是因为"没有陈旧面"**：告警面自身就有 2 个陈旧装置（§4 的 M1 / M2），它们制造假红，且**不属于**这 12 条中的任何一条；另有 6 条债的登记面文本已与实测不符（§5）；另有 **3 条检出级正红**的门禁在 CI 上因"输入不在检出里"而绿（§4.3），共享主工作树还多 1 条由并发 agent 的 staged 删除造成的红（同样见 §4.3），另有 1 条门禁在本机也绿但绿因不是判据通过（§4.4）—— 这几处都需要新登记，不得挂靠既有条目。
- 全部读数采集于 **canonical HEAD `92b6bf8f3`**（领先 `origin/main` `8411e477f` 1 个提交：仅触及 `.github/workflows/governance-check.yml` 与 `tests/unit/test_panorama_collector_registry_keys.py`，不影响本报告任何结论）。基座在本轮内前移了两次，各改判了一条，见 §1。

## 1. 读数基座与两条改判记录

分诊的第一条纪律是**读数要带源树身份**。本轮全部读数采集在 canonical `92b6bf8f3`；同一批命令先在 07:18 采集于 `72595d6f4`，07:45 起采集于 `67064852d`。三个基座之间的差别不是噪声 —— 同一检出给出了三种读数：

| 项 | 基座 `72595d6f4`（07:18） | 基座 `67064852d`（07:45 起） | 基座 `92b6bf8f3`（09:05 起） | 影响 |
|---|---|---|---|---|
| `gen-service-configs.py --check` | ✅ 0 drift（80 services） | ❌ rc=1，3 条 drift | ✅ 0 drift（82 launchd services） | **SC-1 两次改判：B→A→B** |

**改判记录一（`#5761`）**：`#5761`（`b54f6b154`，services.yaml E2/E5 十条手术，2026-12-03）把 `com.l4.resident.sediment/monitor/heartbeat` 三条的 `enabled` 翻成 `true`，却没删掉旧条目体 ⇒ 注册表出现 **37 处重复映射键**（同一 mapping 内 `enabled`/`label`/`program`/`disabled_reason` 等各定义两次，PyYAML 后者覆盖前者，`disabled_reason` 仍是旧文案「单角色 job 未加载」）⇒ 这三条从"被跳过"变成"被比对"，而实装 plist 停留在 2026-11-25 的旧日志路径口径 ⇒ 漂移显形 ⇒ **SC-1 由 B 改判 A**。

**改判记录二（`#5764`，本轮新增）**：上游 `#5764`（`92b6bf8f3`）给同样三条加了 `generate: false`，并清掉重复段 ⇒ `--check` 报 `✅ 0 drift` ⇒ **SC-1 由 A 改判 B**。但**漂移本身没有被修**：把 `generate` 强制改回 `true`、用生成器自己的 `_plist_equivalent` / `_plist_field_diffs` 直测，三条全部 `equivalent=False`，字段差异 `['EnvironmentVariables','ProgramArguments','StandardErrorPath','StandardOutPath']` 四项全在（§3 B4）。**绿来自把对象排除出比较面，不是来自漂移消失** —— 这是 §4.4 那一族的新成员，也是"门禁绿不构成免修证据"在本轮最强的样本。

两条记录合起来是同一个注册表键的两次翻转，正好撞上生成器自陈的教训：`bin/mof/gen-service-configs.py:845-848` 记着「2026-09-30 曾按 `generate: false` 误删 27 个 enabled 服务，E2 一声未响」，并给出判据「`enabled` 决定「该不该在跑」，`generate` 只决定「谁写这个 plist」」。本轮实测显示：`generate: false` 的**语义**（这个 plist 不由本生成器写）是成立的，但它**同时把条目从 `--check` 的比较面里摘掉了**，而输出的分母没有相应扣减（§4.4）。

## 2. 分类结论总表

判据 id 与完整命令见证据面文件（`checks[]`，按 `id` 检索）。

本批总体（权威侧 open=50 / high=12，12 条 high 的 id 全集）由 check `DB-1` 给出。

| # | 债 id | 类 | 当前读数（一句话） | 机制仍在 | check | 处置归属 |
|---|---|---|---|---|---|---|
| 1 | `AGENT-BRIEF-CANONICAL-ROOT-NO-SCHEDULED-WRITER` | **A** | 仓根 brief `generated_at=2026-11-23`，240.8h 未更新；唯一排班写方被钉在 state 根 | 是（写面绑定见证据 AB-1） | AB-1 | xiamingxing（机器级写方或读契约二选一） |
| 2 | `DIRECT-IO-GATE-TWO-TREES-TWO-COPIES` | **B** | 被它打红的 freshness job 现 6/6 success | 是（10 副本 / 5 处差异 / 仅 advisory） | DI-1 | governance-team（副本是否废除） |
| 3 | `HW-DISK8-4TB-FLAKY` | **D** | 4.1T 盘未挂载于 mbp / mini / studio-01 任一台；`disk-keepalive.drops` 从未产出 | 是（观测件本身不存在） | HW-1, HW-2 | xiamingxing（硬件实验窗口） |
| 4 | `OMO-DEBT-GATE-SERVICE-CONFIG-DRIFT-HOST-STATE-INPUT-NO-PROVENANCE` | **B** | `--check` rc=0，报 `✅ 0 drift (82 launchd services)`；但绿来自 `generate: false` 把三条排除出比较面 | 是（强制回比较面仍 `equivalent=False`，字段差异 4 项全在） | SC-1 | governance-agent（补正注册表声明面；机器级重装不需要） |
| 5 | `OMO-DEBT-GOVERNANCE-RATIO-INFLOW-MISROUTED-TO-GOVERNANCE-WORKFLOW` | **A** | 占比门 rc=1 blocking，43.68% > 40% | 是（83 条 governance 全部来自同一 workflow_id） | GR-1 | governance-team（ADR-0249 口径） |
| 6 | `OMO-DEBT-RETRO-ATTRIBUTION-FILENAME-ONLY-NO-CROSSCHECK` | **B** | 无新误标被查出 | 是（chain 只核对文件存在；268/642 无 `bet_id` 键；另有 8 条不在 join 面） | RA-1 | governance-agent（chain 判据加交叉核对） |
| 7 | `OMO-DEBT-SUBMODULE-DRIFT-GATE-SILENCED-BY-POINTER-MOVE` | **B** | 16/16 aligned | 是（判据只比 sha 祖先关系，无内容核对） | SD-1 | governance-team（判据加内容核对） |
| 8 | `OMO-DEBT-WORKFLOW-VERIFY-VACUOUS-OK-ON-EMPTY-CHECKS` | **B** | 本次交付命中 2–3 条检查，非空集 | 是（不命中即 `check_count=0` 且 `ok=True`） | VV-1 | governance-team（`projects/omo` 面，需 omo 腿） |
| 9 | `PANORAMA-DEBT-POPULATION-SOURCE-STALE` | **A** | 镜像落后权威 166 提交，`FETCH_HEAD` 187.2h，origin 是本地路径（自证） | 是 | PM-1, DB-2 | governance-team（principal 裁决，机器级重锚） |
| 10 | `RUNTIME-PROJECTIONS-STATE-ROOT-NO-WRITER` | **B** | 守卫 rc=0，9 投影 2 findings，7/9 已落 state 根 | 是（2 条仍 `canonical_pending`，无写方） | RP-1 | governance-team（声明/写方二选一） |
| 11 | `STORAGE-MINI-INTERNAL-NO-RECURRING-BACKUP` | **A** | 03:15 排班连续 8 次 `Operation not permitted`，`backup_ok=0`，快照停在 11-25 | 是（且登记面的「已部署备份」断言不成立） | MB-1 | xiamingxing（mini 权限/备份面） |
| 12 | `STORAGE-SHAREDMODEL-NO-BACKUP` | **D** | 热层资产所在的 4.1T 盘未挂载 ⇒ 备份状态不可观测 | 是 | HW-1, HW-2 | xiamingxing（存储策略） |

## 3. 逐条说明

### A 类（当前红 · 4 条）

**A1 · `AGENT-BRIEF-CANONICAL-ROOT-NO-SCHEDULED-WRITER`**
- 读数：仓根 `runtime/dashboard/agent-brief.json` age 240.8h、`generated_at=2026-11-23T07:45:03Z`；state 根 prod 同件 age 0.4h。
- 机制：唯一排班写方 `com.omostation.agent-brief-materialize` 的 `EnvironmentVariables.OMOSTATION_STATE_ROOT` 钉死 prod 状态根 ⇒ 仓根这份**没有任何写者**，而 AGENTS.md §1.8 仍让 agent 优先读仓根那一份。
- 处置：三选一裁决（装仓根写方 / 改读契约声明按 state_root 解析 / 让 scheduler-compile 比内容）—— 三条分别是机器级、治理文档契约级、双机分工裁决，**都需 principal**，代理不代做。
- 为什么本 BET 不动：机器级 launchd 变更 + 读契约改动影响所有 agent 选活入口。

**A5 · `OMO-DEBT-GOVERNANCE-RATIO-INFLOW-MISROUTED-TO-GOVERNANCE-WORKFLOW`**
- 读数：`python3 bin/gac/check-governance-ratio.py` → rc=1，`FAIL (blocking) window=30d total=190 governance=83 collab=0 flex=107 ratio=43.68% > ceiling 40%`。
- 机制：`--json` 显示 83 条 governance 桶 run 的 `workflow_id` **100% 是 `governance-state-mutation`**，`collab` 桶恒为 0 ⇒ 门禁测的是"这次走了哪个入口"，不是"治理工作量"。这正是债标题所指。
- 显形时点：复现门禁自身的 `_classify` / `ENFORCED_FROM` / `event == "agent_workflow_start"` 口径逐日回放，**越过 40% 的切点是 2026-11-25**（42.86%，total=147；前一日 36.15%）⇒ 这条红不是今天才出现的。
- 处置：ADR-0249 口径裁决（把代码面交付移出治理入口，或改分类判据）；改判据 = 改 `bin/gac/check-governance-ratio.py` 的 `_classify`，属治理工具面，需独立 BET。

**A9 · `PANORAMA-DEBT-POPULATION-SOURCE-STALE`**
- 读数：镜像克隆 `~/.local/share/zhixing-dashboard/code-main` HEAD `92183b493` == 其自身 `origin/main`（落后权威 166 提交），`FETCH_HEAD` 已 187.2h 未更新，origin 指向本地路径 `/Users/xiamingxing/Workspace` ⇒ "已是最新"是**自证**。
- 后果：总体读数 39 open / 11 high，权威 50 / 12；镜像恰好漏掉当前两条 high（`PANORAMA-DEBT-POPULATION-SOURCE-STALE`、`RUNTIME-PROJECTIONS-STATE-ROOT-NO-WRITER`）并多出一条已在权威侧消解的 high。**描述这份陈旧总体的那条债本身不在陈旧总体里** —— 自指盲区。
- 处置：读契约三选一 + 部署面重新发布采集器，均属机器级动作，principal 裁决（债内 `decision_needed` 已明写"代理不代做"）。

**A11 · `STORAGE-MINI-INTERNAL-NO-RECURRING-BACKUP`**
- 读数：mini 上 03:15 排班仍在（cron 条目存在），但日志连续 8 行 `mkdir /Volumes/Model/Backups/omostation-mini-state/.staging-<ts>: Operation not permitted`（20261126 → 20261203），`backup_ok` 计数 **0**；快照目录只有 3 个 11-25 的日期目录 + `latest` 软链 ⇒ 11-25 之后再无排班快照。首次 EPERM 是 **2026-11-26**，不是今天。
- **登记面的断言不成立**：债的 `decision_needed` 写"当前已在 mini 部署每日 03:15 运行态快照备份……恢复演练已通过"，与实测相反 ⇒ 这条债自身的登记面必须订正（延后 `.omo` 面，见 §6）。
- 处置：cron 上下文对可移动卷的权限/TCC 授权 + 备份目的地选择，属机器级；本 BET 不动。

### B 类（机制仍在 · 当前绿 · 6 条）

**B2 · `DIRECT-IO-GATE-TWO-TREES-TWO-COPIES`** —— 现状：`contract-gatekeeper-copies --advisory --self-test` → `10 copies, divergent_samples=5 (converged=False)`；当年打红的 freshness job 现 6/6 success。机制缺陷（两份检测器 + 两棵被评树 + advisory-only 接线）逐字仍在，绿只说明"今天没有提交同时踩到两棵树"。债原文的"红期 32h+ 零成功"已过期，需订正。

**B4 · `OMO-DEBT-GATE-SERVICE-CONFIG-DRIFT-HOST-STATE-INPUT-NO-PROVENANCE`** —— **本轮最重要的一条：门禁绿来自排除，不是来自修复。**
- 当前读数：`python3 bin/mof/gen-service-configs.py --check` → rc=0，`✅ 0 drift (82 launchd services)`；注册表重复键 0（`#5764` 清掉了重复段）。
- 绿从哪来（机制证据）：生成器 `bin/mof/gen-service-configs.py:1101-1102` 有 `if not svc.get("generate", True): continue` ⇒ `#5764` 给 `com.l4.resident.sediment/monitor/heartbeat` 三条加了 `generate: false`（注册表注释自陈「plist 源头是 11-25 手写部署（.local/opt 安装根），本条目为记录面 —— 缺此键曾致 --check 假 drift」）⇒ 这三条**整条不进入字节比较面**。
- 漂移是否真消失（机制证据）：把这三条的 `generate` 强制改回 `true`，再用生成器自己的 `_plist_equivalent` / `_plist_field_diffs` 直测 ⇒ 三条全部 `equivalent=False`，`field_diffs = ['EnvironmentVariables','ProgramArguments','StandardErrorPath','StandardOutPath']` ⇒ **漂移仍在**。绿是排除的结果。
- 对照（同批兄弟条目拿到的是真修复）：`resident.decision` / `resident.execute` / `resident.event_ingest` / `resident.signals` / `resident.inbox` / `resident.promote` **六条**带 `generate=True` + `runtime_root: install` + `environment{PATH, OMOSTATION_STATE_ROOT}` + 绝对 `outputs` ⇒ 直测 `equivalent=True` ⇒ **真修复在同一个注册表里已有现成写法**，不需要靠排除。（`runtime_root: install` 的条目共 15 条，但那 6 条 `resident.*` 与本组三条形状完全同构 —— 同样带 `PATH` + `OMOSTATION_STATE_ROOT` 两项环境、同样用安装根下的绝对 `outputs`。）
- 声明面与实装真相分离：注册表三条缺 `runtime_root` / `environment` / 绝对 `outputs`，而实装（11-25 手写部署，`.local/opt` 安装根）是正确的；两份 `resident-role-tick.sh` 逐字节相同 ⇒ **服务本身没坏，漂的是登记面**。生成器注释里指向的替代源头 `~/omlx-orchestration/launchd/` **不存在**。
- liveness 声明面同样分离：注册表声明 `liveness.signal = runtime/logs/resident-sediment-stdout.log`（仓根路径），该文件 mtime 2026-10-04T19:00:00Z、age **1429.7h**、size **0 字节**；实际在写的是 `~/.local/log/omostation/com.l4.resident.sediment.log`（44.5 MB，mtime 2026-12-03T08:43:11Z）⇒ 声明的信号面不在真实写面。**登记面内部自相指**：同一条目声明的 `outputs.stdout` 相对路径 `runtime/logs/resident-sediment-stdout.log` 与 `liveness.signal` **逐字相同** ⇒ 它声明的输出面与它声明的存活信号面是同一个 0 字节死文件，两处声明一起指向一个不再被写的信号源。**但当前未被消费成红/绿**：两个消费者（`bin/gac/gac-executor.py:204-265` 只覆盖 `scheduler: gha`；`bin/ops/slo_tracker.py:63-104` 无 `::` 信号且 `runtime/pids/resident.*.pid` 不存在）对三条都给 `{'status': 'unknown', 'healthy': None}` ⇒ 属**潜在缺陷**，不是当前误判。
- 处置：补正 `services.yaml` 三条的登记面（对齐兄弟条目的 `runtime_root` / `environment` / 绝对 `outputs`，去掉 `generate: false`）即完成真修复；**机器级重装不需要**，因为实装 plist 已经是正确的那份。注册表写面在本 BET 之外（§6）。
- 登记面已陈旧：债原文点名的两项（"读数无出处"、"drift 只报 label 不报字段"）**均已不成立** —— 出处（文件路径 + mtime）与字段级差异都在输出里。

**B6 · `OMO-DEBT-RETRO-ATTRIBUTION-FILENAME-ONLY-NO-CROSSCHECK`** —— 现状：`chain_bind.retro_path_for` 仍只按文件名拼路径（`bin/plan/chain_bind.py:129-130`），`retro_attribution_mismatch` 只在"有键且不一致"时报告、**缺键不报**（`:133-160` 的 `if ... "bet_id" not in front: return None`）。
- 键分布（`BET-*.md` 共 642 条）：`bet_id` 键 **374**（值全部 == 文件名）；未登记的 `bet:` 别名 **51**（其中 49 条 == 文件名，2 条 `-batch` 文件不等）；**完全没有 BET 键 217** ⇒ **268 条没有 `bet_id` 键**，对这 268 条永远不可判误标。
- 误标数：**`bet_id` ≠ 文件名 = 0**（生产判据 `chain_bind.retro_attribution_mismatch` 跑全部 642 条也报 0）。上一稿写的"3 条不一致"是测量伪影，已撤回 —— 真实的 2 处不一致藏在 `bet:` 别名里，而该键对判据**完全不可见**。
- join 面盲区：另有 **8 条 retro 文件名根本不是台账里的 BET-ID** ⇒ 从不进入 chain 的 join 面 ⇒ 连"有没有归属"都不可观测。
- ⇒ 判据对 268 条缺键文件 + 51 条别名文件 + 8 条非 BET-ID 文件全部沉默，绿是"无信息"而非"无问题"。

**B7 · `OMO-DEBT-SUBMODULE-DRIFT-GATE-SILENCED-BY-POINTER-MOVE`** —— 现状：`check-submodule-pointer-drift.py` → 16/16 aligned；但该脚本只有 `ls-tree HEAD`（取 gitlink sha）、`rev-parse origin/main`、`is_ancestor`，**全文件无 `diff`/`cat-file`** ⇒ 内容漂移不可见，移动指针即可自证绿。

**B8 · `OMO-DEBT-WORKFLOW-VERIFY-VACUOUS-OK-ON-EMPTY-CHECKS`** —— 现状：机制复现 —— 改动文件不命中任何 `diff_checks` 模式时 `select_diff_checks` 返回空集，`all([])` 恒真 ⇒ `check_count=0` 且 `ok=True`；本次交付面命中 2–3 条检查，不落在空集路径上。修复面在 `projects/omo` 子模块，需 omo 腿交付（§8）。

**B10 · `RUNTIME-PROJECTIONS-STATE-ROOT-NO-WRITER`** —— 现状：prod 状态根下守卫 rc=0，9 投影 2 findings（`metrics_store`/`anomaly_events` 仍 `canonical_pending`），其余 7 条已落 state 根。债原文"state 根一份都没有"已过期，但"声明的 canonical 与真实落点分离、2 条无写方"仍在。

### D 类（硬件/权限窗口 · 无法观测 · 2 条）

**D3 · `HW-DISK8-4TB-FLAKY`** —— 4.1T 盘（MK7S4T / DK5A1）当前**未挂载于任何一台主机**：mbp 外置盘只有 2.0TB USB（APFS 卷 `Model`）与 8.3MB 的 `USBDISPLAY`，mini 只有 `Model`，studio-01 的 `diskutil list external` 为空；`/Volumes/SHAREDMODEL`、`/Volumes/SHAREDWORK` 均不存在；判据依赖的 `~/Library/Logs/disk-keepalive.drops` 从未产出 ⇒ 掉线频次**无法观测**。按规格约束：不得以"测不了"记绿，开观测窗口（债内已给直连对照实验方案）。

**D12 · `STORAGE-SHAREDMODEL-NO-BACKUP`** —— 同因：热层 ~847G 资产所在的 4.1T 盘不在场，备份状态不可观测；其缓解方案（用 Model 1T 卷做增量镜像 / 纳入 Lex 冷备）同样挂在同一个硬件窗口之后。现状可见部分：mbp `/Volumes/Model` 下 `models` 390G、`LMStudio` 1.0T。

## 4. 告警面自身的陈旧装置与观测缺口（**不属于**这 12 条）

这两条机制制造或遮蔽了告警本身，因此必须与 12 条一并交付，否则下轮分诊会重复踩。两者都**没有**对应的既有债条目 ⇒ 需要**新登记**（§6）。

**M1 · `current.json` 的 `ci`/`alerts` 键被孤儿化**
- 机制：orchestrator 的 `BASE_KEYS = ("bets","gates","runtime","code_root_health")` 不含 `ci`/`alerts`；已安装采集器无一产出这两个键 ⇒ `merge_results` 从 `previous` 逐字节骑 forward，再重打**新鲜**的 `generated_at`。
- 后果（假红）：面板报 `workflow 红源: Submodule Freshness Gatekeeper (2/3 fail, latest=fail)`，而 live CI 实测 —— 最近 30 次运行 **0 失败**，freshness workflow **6 次连续 success**。面板的 `generated_at` 还是新鲜的（`2026-12-03T07:46:36Z`）⇒ 假红自带新鲜时间戳。
- 归属：缺陷在**仓内**（`bin/panorama/assets/host/orchestrator.py.asset:80` 与安装副本同一份 `BASE_KEYS`）；仓内 `bin/panorama/panorama-collect.py:3591 collect_alerts()` 确实产出 alerts，但它不是被安装的采集器。
- 证据：check `AS-1`（7 条读数，含面板值、live CI 近 30 次、freshness workflow 6 次、两份 `BASE_KEYS`、已安装采集器扫描）。

**M2 · 告警总体读自冻结镜像克隆**
- 机制与后果见 §3 A9。补充一条：镜像总体恰好多出一条已在权威侧消解的 high（`OMO-DEBT-CONFLICT-MARKER-LONE-BASE-MARKER-INVISIBLE`），说明陈旧总体不仅漏报还会误报。

### 4.3 规格外补充发现：本地红 / CI 绿 —— 四条门禁在 CI 上缺席输入

规格只要求记录 M1 / M2；本轮分诊另撞见一个同族的观测缺口，**不属于**这 12 条，也没有既有债条目可挂靠，登记归属同 §6。

现象：**检出级 —— 本机 `make gac-local-gate` 红 3 条，CI（`ubuntu-latest`）绿。** 共享主工作树另多 1 条红（`debt-integrity-check`），成因是并发 agent 的 staged 删除、不是检出内容问题，单列在表末。

| 门禁 | 本机读数 | CI 上的输入面 | CI 侧表现 |
|---|---|---|---|
| `check-work-landed` | rc=1，2 条 blocking（滞留 8 天） | `.omo/_delivery/agent-workflows/runs/`（0 个文件被跟踪） | 自报 `measured=false`、rc=0 ⇒ 归 `not_measured`，不阻塞 |
| `check-governance-ratio` | rc=1，43.68% > 40% | `.omo/_delivery/agent-workflows/events.jsonl`（`.gitignore:12` ⇒ 检出里没有） | 自报 `measured=false`、rc=0 ⇒ 归 `not_measured`，不阻塞 |
| `check-evidence-freshness` | rc=1，score=74.0 < 90 | `.omo/_delivery/evidence-smoke/`（未跟踪） | `gac-gate.yml:365` 用 `compgen -G '.omo/_delivery/evidence-smoke/*.json'` 包住，无文件 ⇒ `SKIP evidence freshness`（且该步 `continue-on-error`）⇒ rc=0 |
| `service-config-drift` | rc=0，`✅ 0 drift (82 launchd services)` | `~/Library/LaunchAgents`（runner 上不存在） | `⏭ launchd observer unavailable; plist byte comparison skipped` ⇒ rc=0（空绿） |
| `debt-integrity-check`（**非检出级**） | 共享主工作树 rc=1，孤儿债项 `PANORAMA-COLLECT-REGISTRY-KEY-MISMATCH` | `origin/main` 上该项**已登记**（`debt.yaml:153`）⇒ CI 绿 | 本机红是**并发 agent 的 staged 删除**造成的：HEAD 有该行、index 无、worktree 无 ⇒ 干净检出（`8411e477f`）里该检查为绿，与本 diff 无关（且 `debt-audit.yml` 自陈"非 required check"） |

复跑（CI 等价条件，HOME 下无 `Library/LaunchAgents`）：

```
HOME=<无 LaunchAgents 的临时 HOME> OMOSTATION_ROOT=<canonical> \
  python3 bin/mof/gen-service-configs.py --check
→ ⏭ launchd observer unavailable; plist byte comparison skipped   (rc=0)
```

这正是 SC-1 债标题所说的「同一检出 PASS→FAIL 非确定」的完整形态，也是「**门禁绿不构成免修证据**」的最强样本：CI 的绿来自"输入不在检出里"，不是来自"判据通过"。本次分诊里 6 条 B 类、2 条 D 类，以及上表 4 条红项的 CI 绿，全都落在这一族里。

证据：check `CI-1`（4 条读数：本机 `make gac-local-gate` 红项清单、CI 等价条件下的 `service-config-drift` 表现、三条红项在 CI 上的输入面缺失证据、以及 `debt-integrity-check` 红项的归属判定 —— 检出级缺陷 vs 共享主工作树在途改动）。

### 4.4 同族的另一种形态：排除即绿 —— 门禁把自己的比较对象摘掉之后报 0 drift

上一族是"**输入**不在检出里"；这一族是"**被检对象**被移出比较面"。两者都会让门禁报绿，但后者发生在**本机**、不需要 CI 参与。

**机制**：`bin/mof/gen-service-configs.py:1101-1102` 的 `if not svc.get("generate", True): continue`。`generate: false` 的本义是"这个 plist 不由本生成器写"（注册表注释即如此自陈），语义成立；但副作用是这条服务**不进入 `--check` 的字节比较面**，而输出的分母没有相应扣减。

**读数**：

| 口径 | 数值 | 出处 |
|---|---|---|
| 门禁打印的分母 | `launchd_count = sum(1 for s in services if s.get("scheduler") == "launchd")` = **82** | `gen-service-configs.py:1189-1190` |
| enabled + launchd 条目 | **58** | 注册表统计 |
| 其中被 `generate: false` 排除 | **40** | 注册表统计 |
| **实际进入字节比较** | **18** | 由上两行相减 |

⇒ `✅ 0 drift (82 launchd services)` 把比较面夸大了 **4.5 倍**；被排除的 40 条（其中就包括本次的 3 条）无论漂移与否都不会出现在读数里。

**与 §1 改判记录二的关系**：SC-1 由红翻绿、正是靠这个杠杆。而强制 `generate=True` 直测证明漂移仍在（字段差异 4 项全在）⇒ 这不是"修好了"，是"不看了"。同批兄弟条目 `resident.decision` / `resident.execute` / `resident.event_ingest` / `resident.signals` / `resident.inbox` / `resident.promote` **六条**证明真修复有现成写法（`runtime_root: install` + `environment{PATH, OMOSTATION_STATE_ROOT}` + 绝对 `outputs` ⇒ 全部 `equivalent=True`）。

**判定纪律**：门禁输出里的任何"0 drift / N services"都必须问一句 **N 是分母还是比较面**；两者不等时，"0"是自证。

证据：check `SC-1`（9 条读数，覆盖门禁当前判定、重复键根因、排除杠杆、强制回比较面直测、兄弟条目对照、替代源头不存在、实装是否在跑、liveness 声明面、host 现实审计）。

## 5. 登记面陈旧清单（6 条债的文本与实测不符）

以下订正都写 `.omo/debt/items/**`，该目录**不在本 BET 的台账写面内**（write_surfaces 只声明了 spec / 报告 / 证据面 / 台账 / retro）⇒ 契约上 claim 不了该路径 ⇒ **延后**（§6）。原写的理由「`.omo` scope 被活 run `20261203T034508Z-governance-state-mutation-d36c3a2c` 持有」已于 2026-12-03T07:52:41Z 失效 —— 该 scope 已释放给本会话，本批不再以锁状态当延后理由。

| 债 id | 登记面原文 | 实测 | 订正方向 |
|---|---|---|---|
| `OMO-DEBT-GATE-SERVICE-CONFIG-DRIFT-…` | "读数无出处"、"drift 只报 label 不报字段" | 出处（路径+mtime）与字段级差异均已在输出；**且门禁读数已转绿**，但绿因是排除比较面 | 改写为「注册表↔实装声明面漂移（缺 `runtime_root`/`environment`/绝对 `outputs`）+ 门禁比较面被 `generate: false` 缩小且分母未扣减」，并补记 liveness 信号陈旧 |
| `DIRECT-IO-GATE-TWO-TREES-TWO-COPIES` | "红期 32h+ 共 70 次运行零成功" | freshness 6/6 success | 改为「机制仍在，当前未复现」 |
| `OMO-DEBT-RETRO-ATTRIBUTION-…` | "267/608 无 bet_id"、"bet_id ≠ 文件名 0" | 268/642 无 `bet_id` 键（其中 217 无任何 BET 键、51 用未登记的 `bet:` 别名）；`bet_id` 值 ≠ 文件名 **0**（与登记面一致）；另有 8 条文件名非台账 BET-ID | 订正计数口径与样本量；补记 `bet:` 别名与 join 面盲区 |
| `RUNTIME-PROJECTIONS-STATE-ROOT-NO-WRITER` | "state 根一份都没有" | 7/9 已落，2 条 pending | 改为「2 条仍无写方 + 声明与落点分离」 |
| `STORAGE-MINI-INTERNAL-NO-RECURRING-BACKUP` | "已部署每日 03:15 备份、恢复演练已通过" | 连续 8 次 EPERM（首现 11-26），`backup_ok=0`，快照停在 11-25 | **该断言不成立**，必须改正 |
| `PANORAMA-DEBT-POPULATION-SOURCE-STALE` | "落后官方 main 91 提交" | 166 提交 | 改为「落后 166 提交，FETCH_HEAD 187.2h 未更新」 |

## 6. 延后项：原因、延后到的面、为什么现在不能动

| 延后项 | 延后到的面 | 为什么现在不能动 |
|---|---|---|
| 订正 6 条债的登记面文本（§5） | `.omo/debt/items/**` | 该目录不在本 BET 的台账写面内 ⇒ work packet 的 scope 校验（`WORK_PACKET_SCOPE_MISMATCH`）claim 不了它；`.omo` scope 锁已释放给本会话，故延后理由是**写面未声明**而非锁冲突 |
| 为 M1 / M2 新登记两条债 | `.omo/debt/items/**` | 同上（写面未声明）；且两条均无既有条目可挂靠 |
| 为「`generate: false` 把条目移出 `--check` 比较面、且输出分母未随排除面扣减」新登记一条债（§4.4） | `.omo/debt/items/**` | 同上（写面未声明）；这是门禁自身的覆盖面缺陷，不是任何一条已有债的内容 |
| 为「`services.yaml` 三条 l4 resident 的 `liveness.signal` 指向 1429.7h 未更新、0 字节、且不在真实写面」新登记一条债（§3 B4） | `.omo/debt/items/**` | 同上（写面未声明） |
| 补正 `services.yaml` 三条 l4 resident 的登记面（补 `runtime_root: install` + `environment` + 绝对 `outputs`，去掉 `generate: false`） | `.omo/_truth/registry/services.yaml` | 注册表写面在本 BET 写面之外；**机器级重装不需要**（实装 plist 已是正确的 11-25 手写部署，漂的是登记面） |
| mini 备份的登记面订正 + 权限/目的地修复 | `.omo` 登记面 + mini 机器级 | 登记面同上；机器级需 principal |
| 重锚 `code-main` 镜像克隆 / 重新发布采集器到 dashboard 部署面 | 机器级（`~/.local/share/zhixing-dashboard`） | 债内 `decision_needed` 明写"裁决属 principal，代理不代做" |
| 仓根 brief 写方 / 读契约二选一 | 机器级 launchd 或 `AGENTS.md` §1.8 契约面 | 三选项都触及机器级或全局选活契约 |
| `projects/omo` 侧 verify 空检查集判据 | `projects/omo` 子模块 | 子模块内容不在本 BET 授权面（§8） |
| 治理占比口径（ADR-0249） | `bin/gac/check-governance-ratio.py` + ADR | 独立治理裁决，需单独 BET |

> 附带的机器级遗留（不在 12 条内，本轮只观测不处置）：`conf-backup` cron 每日失败、`scene-history` cron 日志缺失。

## 7. 复跑指引

证据面文件：`docs/reports/2026-12-03-high-alert-triage-evidence.json`（`schema_version: triage-evidence/v1`）。
每条 check 自带 `command` 与 `reading`，第三方按命令复跑即可核对；文件顶层 `base` 字段声明读数采集时的源树身份（canonical HEAD / origin/main / 镜像 HEAD），`revisions` 记录基座前移造成的改判，`superseded_readings` 保留被取代的旧读数（不删除，便于比对）。

> 规格的交付表写的「37 条 check」是**铸规格时**的计数；本轮重测后证据面为 **48 条 check + 13 条 superseded_readings**（新增的是两次基座改判所需的机制证据、被取代读数的留痕、§4.3 的 CI 缺席输入、§4.4 的排除即绿，以及 liveness 声明面的消费方核查；第 13 条是收口腿对 `gen-service-configs.py` 跳行号引用的订正记录 —— 原写 `:1099-1101`，三个基座（`72595d6f4` / `92b6bf8f3` / `origin/main`）实测该跳行为 `:1101-1102`，行号已订正，机制结论与分类不变）。规格为 digest 绑定的契约件，本轮未改它，故计数差异在此说明。

判定纪律三条（供后续同类分诊直接复用）：

1. **分类只挂当前可复跑的判据**：能复跑为红 → A；能复跑为绿且机制仍在 → B；依赖硬件/权限/窗口不可观测 → D；装置已退役而登记面还在 → C；只等裁决 → E。本批 E 为 0 的原因是 6 条带 `decision_needed` 的债同时都有当前可观测读数（A/B/D），`decision_needed` 只决定处置归属，不改变分类。
2. **不因"测不了"记绿**（D 不并入 B），**不因门禁绿记绿**（B 必须另给"机制仍在"的代码/登记面证据）—— 且门禁绿还要再问一句：这个绿是"判据通过"还是"被检对象被排除"（§4.4）。
3. **读数必须带基座**：同一命令在不同基座上可以给出相反结论 —— 本轮 SC-1 在三个基座上给出三种读数（B→A→B），两次都是被上游提交改的，不是被噪声改的。

## 8. 本 BET 自身的边界声明

工程腿只写 4 个面：规格、报告、证据面、台账条目；收口腿另加 retro 与收口回执两个面（台账 write_surfaces 已声明）。明确**没有**做：改 `.omo/debt/**` 任何登记面文件、改 `projects/omo`/`projects/ecos` 子模块内容、动机器级 launchd / sudo / mini 的 cron 与 TCC 权限、跑真实发布或迁移、新增 CI workflow、加第二个 dispatcher、force-take 他人活锁（`root-gate` scope 由他人活 run 持有；`.omo` scope 已于 2026-12-03T07:52:41Z 释放给本会话，本批只取 `retro` 单路径，未取 `.omo` 整体）。

交付面的门禁预期：本 diff 只碰 `docs/**` 与台账，命中 `doc-ssot-lint` / `doc-claims-check` / `gac-local-gate` 三条差分检查。实测：`doc-ssot-lint` 绿（`ok: true`，0 findings）、证据面断言绿（48 条 check 全部带 `command` 与 `reading`）；`gac-local-gate` 在**本机检出**红 3 条（§4.3 表前三行），三条都是检出级预存问题、与本 diff 无关 —— 共享主工作树另有第 4 条 `debt-integrity-check`，由并发 agent 的 staged 删除造成（干净检出与 `origin/main` 内容均为绿）；`bet-ledger.py lint` 的唯一 ERROR 落在**他人**条目 `BET-Y2Q4-T10-390` 的 `non_goals[2]`（未加引号的冒号，`origin/main` 上已存在），与本 diff 无关。
