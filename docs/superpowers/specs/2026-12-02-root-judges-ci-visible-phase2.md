---
schema_version: specification/v1
spec_version: 1.0.0
title: 根仓判据 CI 可见性第二期 —— 剩余 131 个判据的触发面补齐 + 批量执行面 + 可见性不变量
bet_id: BET-Y2Q4-T10-381
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-02
---

# 规格 — 根仓判据 CI 可见性第二期（BET-Y2Q4-T10-381）

## 背景

### 上期（T10-379）只解决了「执行面」的一角

T10-379 把 12 个「元规则」判据接进 `.github/workflows/governance-check.yml` 的显式
pytest 白名单（106 → 119 条），并新增 `tests/unit/gac/test_ci_surface_judges_wired.py`
作接线自证。交付后实测（`main@015a240eb`）：

| 项 | 交付前基线 | 交付后 |
|---|---|---|
| 根仓 `tests/unit/**/test_*.py` 总数 | 274 | 275 |
| 被任一 CI 路径引用 | 131 | **144** |
| **未被任何 CI 路径引用** | 143 | **131** |

### 剩余 131 个「不可接入」的旧说法是错的 —— 未测先断

T10-379 的规格把剩余 143 个中的大部分归因为「宿主态断言 / macOS 工具链 / 长耗时」，
据此写下「不做一次性接入」。该归因**没有实测支撑**。本 BET 先补测量，再决定接不接。

**实测（2026-12-02，`origin/main@015a240eb`，CI 等价环境：有 `.git`、子模块已初始化、
`pydantic` 已安装、工作树不在临时根之下）**：

| 项 | 数量 |
|---|---|
| 未被任何 CI 路径引用的根仓判据 | 131 |
| 全绿 | **129** |
| 恒跳过（`test_omp_worker_adapter.py` 依赖本机 `~/.bun/bin/omp`；CI 上永远 skip） | 1 |
| 恒跳过（`test_doc_l0_mapping_denominator.py`） | 1 |
| **真红** | **0** |

131 个文件单次批量 pytest 调用：**1047 passed / 63 skipped / 147 秒**。

初跑出现的 12 个「红」全部是**测量环境问题**，逐条定位：

| 症状 | 数量 | 根因 |
|---|---|---|
| 缺 `.git` 元数据 | 8 | `git archive` 导出无 git 目录，子模块/gitlink 判据必红 |
| 缺子模块检出 | 1 | `test_gate_coverage_report.py` 依赖已初始化子模块 |
| 工作树在 `/tmp` 之下 | 2 | 判据把「仓外目录」定义为「检出根不在系统临时根之下」（`test_codex_worker_adapter.py` / `test_pi_worker_adapter.py`） |
| 缺 `pydantic` | 1 | `test_meta_doctor.py` 经 ecos 子模块导入 pydantic 模型 |

⇒ **「宿主态 / macOS 工具链不可接入」这个前提不成立。** 真正的接入障碍是测量口径，
不是判据本身。

### 口径必须分清：两个「被引用」不是一回事

上表用的是**宽口径**「该文件的路径出现在 `.github/workflows/*.yml` 全文里」（沿用
T10-379 的测法）。宽口径把**注释里提到的路径**、**别的 workflow 里提到的路径**也算
「接上了」。

本轮新增的不变量判据用的是**严口径**「某个**可执行** pytest 调用的**目标**覆盖它」
—— 目标是该文件本身、它的祖先目录（pytest 传目录会递归收集其下全部 `test_*.py`），
或匹配它的 glob。

| 口径 | 交付前 `origin/main@015a240eb` | 交付后 |
|---|---|---|
| 宽口径：路径出现在 workflow 全文 | 131 个未接入 / 275 | 0 |
| **严口径：被某个可执行 pytest 调用的目标覆盖** | **156 个未接入 / 275** | **0 / 276** |

两个口径的差（131 vs 156）就是「注释里提过 ≠ 会被执行」的量。

### 更严重的两层缺口：触发面与执行面都断着

即使把 131 个判据写进 workflow，仍然有两个洞：

**洞 1 — 触发面**：`governance-check.yml` 的 `on.pull_request.paths` 只列了
`tests/unit/test_writeplane_root_pin.py` 与 `tests/unit/test_resident_write_plane_split.py`
两个具体文件，**不含 `tests/unit/**`**。⇒ 只改根仓判据的 PR **根本不触发这个 workflow**，
新接线的执行面形同虚设。

**洞 2 — 可见性不是不变量**：T10-379 的自证判据只钉 13 个硬编码路径。往 `tests/unit/`
新增一个判据而忘了接线，没有任何东西会红 —— 这正是「判据存在」与「判据在 CI 上被跑」
两件事之间那道缝。

## 目标

1. **触发面**：改根仓判据（`tests/unit/**`）的 PR 必须触发 `governance-check.yml`。
2. **执行面**：剩余 131 个根仓判据在 CI 上真的被跑。
3. **可见性不变量**：把「每个根仓判据都在某个 CI pytest 调用里」变成**会红的不变量**，
   而不是一次性快照 —— 新增判据而未接线 ⇒ 立即红。

## 硬不变量

| # | 不变量 | 判据形态 |
|---|---|---|
| H1 | 每个 `tests/unit/**/test_*.py` 都被 `governance-check.yml`（或其它任一 workflow）里某个**可执行** pytest 调用的**目标**覆盖 —— 目标 = 该文件本身 / 其祖先目录 / 匹配它的 glob | 新判据 `tests/unit/gac/test_root_judges_ci_visible.py` |
| H2 | 新判据自身也必须被覆盖（自指自证） | 同上 |
| H3 | `on.pull_request.paths` / `on.push.paths` 含 `tests/unit/**` | 新判据读 workflow `on:` 块 + `check-ci-surfaces.py` 的 trigger-drift |
| H4 | `.omo/_truth/registry/ci-surfaces.yaml` 的 `workflow_triggers[governance-check.yml].paths` 与 workflow 实际 paths **集合相等** | `check-ci-surfaces.py`（既有） |
| H5 | 被接线判据的**内容**一字不改 | 变更面只含 workflow + registry + 新判据 |
| H6 | 首轮以 **shadow 态**（`continue-on-error: true`）接入；ubuntu 绿名单出来后才升级阻断 | 第二腿 PR |
| H7 | `on:` 块里每个事件键只出现一次（重复键会让前一个被静默覆盖，触发面少一半而无人报红） | 新判据 `test_governance_workflow_on_block_has_no_duplicate_event_keys` |

## 明确不做

- **不改任何被接线判据文件的内容。** 本轮是接线，不是修判据。
  （`test_codex_worker_adapter.py` 把 `unsafe-codex-receipt-*.json` 写进检出根、
  `test_omp_worker_adapter.py` 依赖本机 `~/.bun/bin/omp` 这两个真缺陷，
  **单独开 BET**，本轮只记录不改。）
- **不改门禁阈值**（`GOVERNANCE_CEILING` / `WARN_THRESHOLD` / `GOVERNANCE_*`）。
- **不动 `check-governance-ratio.py` 的判定口径、不动 `GOVERNANCE_CEILING`**。
  「治理占比在 CI 里恒为 `measured:false`」是独立缺陷（ADR-0249 的 40% 上限从未在 CI
  被执行），需另一 BET 单独处理 —— 该缺陷的修法涉及「这面是否该入库」的政策判断，
  不在本轮范围。
- **不新增 CI workflow，不新增第二个 dispatcher。**
- **不改 `projects/omo` / `projects/ecos` 子模块。**
- **不执行任何真实发布或真实迁移；不动机器级 launchd / crontab。**

## 验收

| # | 条款 | 判据命令 |
|---|---|---|
| A1 | 新判据本地全绿 | `pytest tests/unit/gac/test_root_judges_ci_visible.py -q` |
| A2 | 新判据的变异验证：① 从 workflow 删掉批量 pytest step ⇒ 判据红；② 从 `on.pull_request.paths` 删掉 `tests/unit/**` ⇒ 判据红；③ 复制 `push:` 块造成重复键 ⇒ 判据红；复原 ⇒ 绿 | 人工三跑，记录 rc |
| A3 | 批量 step 的目标 `tests/unit` 在 CI 等价环境全绿 | 批量 pytest 调用收据 |
| A4 | `check-ci-surfaces.py` 无新增红（trigger-drift 干净） | `python3 bin/gac/check-ci-surfaces.py --json` |
| A5 | `bet-ledger.py lint` 本条目无新增红 | `uv run --with pyyaml python bin/plan/bet-ledger.py lint` |
| A6 | 变更面 = workflow + registry + 1 个新判据 + 台账 + 规格 + retro + 收据 | `git diff --name-only` |

## 交付形态（两腿）

- **腿 1（shadow 接线）**：触发面补 `tests/unit/**`（workflow + registry 同步）+ 批量
  pytest step 以 `continue-on-error: true` 接入 + 新判据。CI 跑批产出 ubuntu 红名单。
- **腿 2（升级阻断）**：把 ubuntu 绿名单升为阻断 step，红名单留在 shadow step。
  可见性不变量在两腿之后都成立（判据只看「被某个 pytest 调用目标覆盖」）。

### 交付形态的一处收敛（实施期）

腿 1 的批量 step 走**目录级目标**（`python3 -m pytest tests/unit`），不是 156 个逐文件
step。理由三条：

1. 逐文件白名单是**快照**，每加一个判据就要手改一次 workflow —— T10-379 的 13 条硬编码
   清单正是这个形态，它漏掉的不是「忘了加」，是「没人知道该加」。
2. 目录级目标让 H1 变成**动态不变量**：判据集合从文件系统实时枚举，不需要维护名单。
3. CI 成本：目录级一次调用 ≈ 6.5 分钟（交付态实测 3277 passed / 63 skipped / 390.63 秒 / 0 真红），
   优于 156 个独立 step 的进程启动开销合计。

代价是**与既有 120 个逐文件 step 有重复执行**（那 119 个已被逐文件接线的判据会被跑第二遍）。
这是本轮不做的清理（删既有 step 会撞上 `test_ci_surface_judges_wired.py` 的 13 条指名断言），
记在「限制」里，不假装没有。

## 规格修订记录

| 日期 | 修订 | 依据 |
|---|---|---|
| 2026-12-02 | 初版 | 本 BET 立项 |
| 2026-12-02 | ① 增补「口径必须分清」一节（宽口径 131 vs 严口径 156）；② H1 由「出现在可执行行上」改为「被某个可执行 pytest 调用的目标覆盖」（实施期采用目录级目标）；③ 增补 H7（`on:` 块重复事件键）；④ A2/A3 改写为三条变异 + 全树读数 | 实施期实测（严口径未接入 156 → 0；变异 A/B/C 全部变红） |
| 2026-12-02 | 交付态全树读数订正为 3277 passed / 63 skipped / 390.63 秒 | 该读数在交付态工作树上复测；此前的 3274 / 63 / 419 秒是接线落地前的中间读数，两棵树不同（新增了本判据文件与台账条目），以交付态读数为准 |
