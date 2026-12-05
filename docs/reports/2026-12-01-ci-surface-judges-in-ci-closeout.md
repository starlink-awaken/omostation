---
schema: md/v1
status: active
lifecycle: history
owner: governance-agent
last-reviewed: 2026-12-01
type: report
bet_id: BET-Y2Q4-T10-379
title: BET-Y2Q4-T10-379 closeout —— CI 接线语义判据接入 CI 白名单
---

# BET-Y2Q4-T10-379 收口收据

工程腿 = PR #5721 squash `9cfef2969b3070e7131f7d41098b3b9772881b7d`（4 件：
`.github/workflows/governance-check.yml`、`tests/unit/gac/test_ci_surface_judges_wired.py`、
`docs/superpowers/specs/2026-12-01-ci-surface-judges-in-ci.md`、`docs/plans/3y-bet-ledger.yaml`）。
本文件是 completion-evidence-matrix/v1 的 diff / rollback / tests / fresh_receipt / live_canary /
replay / cleanup 七项载体。

**闭包权限声明**：本轮**没有闭任何在册债条**，未改动任何他人在册债条的 `lifecycle_state` /
`gate_level` / `severity` / `weight` / `evidence_refs`；未改门禁阈值（`GOVERNANCE_CEILING` /
`WARN_THRESHOLD` / `GOVERNANCE_*`）；未改 `bin/gac/check-ci-surfaces.py` 的口径，未改
`.omo/_truth/registry/ci-surfaces.yaml` 的任何条目；未动机器级 launchd / crontab；
本轮**未执行任何真实发布或真实迁移**；**未部署**到宿主。

## 交付面

| 件 | 内容 |
|---|---|
| `.github/workflows/governance-check.yml` | 新增 **13** 个 `- name: <语义> gate` 步骤，每个带一行注释（钉住被修的缺陷与实测通过数）+ `run: python3 -m pytest <path> -q`。可执行 pytest step 数 106 → **119** |
| `tests/unit/gac/test_ci_surface_judges_wired.py` | 新增接线自证判据（1 例）：逐条断言 13 个路径（12 个既有 + 它自己）都以 `python3 -m pytest <path>` 出现在该 workflow 文本中 |
| `docs/superpowers/specs/2026-12-01-ci-surface-judges-in-ci.md` | 规格：背景、基线盘点、硬不变量、明确不做、验收；收口时补「交付后实测」与「规格修订记录」，并订正原文自相矛盾的「103 条」 |
| `docs/plans/3y-bet-ledger.yaml` | 台账条目 `BET-Y2Q4-T10-379`（含 `accepted_specifications` 绑定） |

**本轮是接线，不是修判据**：12 个被接线的判据文件内容**一字未改**，
`bin/gac/check-ci-surfaces.py` 与 `ci-surfaces.yaml` 也未动。

## CI 接线读数 —— 交付前后对照

同一测量口径（文件路径出现在 `.github/workflows/*.yml` 全文即算「被引用」）：

| 项 | 交付前基线 `main@0ac652670` | 交付后 `main@9cfef2969` |
|---|---|---|
| `tests/unit/**/test_*.py` 总数 | 274 | 275（+1 = 新增接线判据本身） |
| 被任一 CI 路径引用 | 131 | **144**（+13） |
| **未被任何 CI 路径引用** | 143 | **131**（−12） |
| `governance-check.yml` 可执行 pytest step | 106 | **119**（+13） |

## live_canary —— 接线在真 CI 上生效

「接线是否真的生效」不能靠读 YAML 自证，唯一的现场读数是**CI runner 上那 13 个 step 真的
跑了并通过**。PR #5721 的 CI 读数：

| 项 | 读数 |
|---|---|
| check 总数 | 26（**23 pass** + 3 skipping + **0 failure**） |
| `governance-verify` | 131 步完成，**0 failed** |
| `gac-gate` / `gac-gate-aux` / `interface-check` / `meta-doctor` / `evidence-gate` / `bet-done-transition` / `actionlint` / `check-yaml` / `shellcheck` / `debt-audit` | 全部 pass |
| skipping 的 3 项 | `Documents domain projects` / `doc-claims` / `doc-freshness`（本 PR 无对应改动面，登记面跳过而非漏跑） |

本地侧同一组判据在**干净检出**里的读数（`git archive origin/main | tar -x` 到 `/tmp`，
不带任何 worktree 状态）：

```
uv run --with pyyaml --with pytest --with pytest-timeout --python 3.13 \
  python -m pytest <13 个路径> -q
→ 47 passed in 1.15s
```

在交付 worktree（分支 `agent/governance-agent/ws-ci-surface-judges-closeout`，基于
`origin/main`）里同一条命令 → `47 passed in 1.73s`。**两个读数一致**：
判据不依赖 worktree 状态、不依赖宿主运行态。

## tests —— 用例与变异对照

```
uv run --with pyyaml --with pytest --with pytest-timeout --python 3.13 \
  python -m pytest tests/unit/gac/test_ci_surface_judges_wired.py -q
→ 1 passed
```

**变异验证**（接线自证的有效性）：

| 变异体 | 实测 | 被谁抓住 |
|--------|------|----------|
| 删掉「接线判据自己」那一行 pytest | **rc=1**，1 failed ✅ | 自证判据指名 `tests/unit/gac/test_ci_surface_judges_wired.py` |
| 删掉 `test_ci_surfaces_check_tool_scope.py` 那一行 | **rc=1**，1 failed ✅ | 自证判据指名该路径 |
| 删掉 `test_dependency_baseline_not_measured.py` 那一行 | **rc=1**，1 failed ✅ | 自证判据指名该路径 |
| 复原 | **rc=0**，1 passed ✅ | — |

失败信息**逐条点名缺失的路径**（不是「少了一条」这种计数），回归时不用再去 diff workflow。

**一处必须记录的读数陷阱**：变异验证的**第一次**跑用的是系统 `python3` 的
`sys.executable`（`/opt/homebrew/opt/python@3.15/bin/python3.15`，**未装 pytest**），
`rc=1` 被读成「判据红了」—— 实际输出是 `No module named pytest`。
**仪器根本没跑，rc=1 是「pytest 不存在」的退出码**。换回
`uv run --with pytest` 的真实环境重跑才拿到上表的真读数。
红与绿都可能是仪器缺席的产物 —— 变异验证的第一件事是证明仪器能跑。

**邻近门禁（本地复跑，无新增红）**：

```
uv run --with pyyaml python bin/gac/check-ci-surfaces.py
→ SSOT: ci-surfaces.yaml | surfaces=161 wired=147/161 unwired=14 orphan_registered=0
→ ✅ CI 平面干净   (rc=0)
```

14 个 unwired 项**全部**是 `workflow: (none)` 声明的工具面，与本轮改动无关
（本轮改的是测试文件的 CI 接线，不改工具面登记）。

## diff —— 交付面与可回滚性

| 项 | 值 |
|---|---|
| 变更文件数 | 4 |
| 合并 commit | `9cfef2969b3070e7131f7d41098b3b9772881b7d`（PR #5721 squash） |
| diff 体量 | `4 files changed, 303 insertions(+), 1 deletion(-)` |
| 逐件 | `governance-check.yml` +58；`3y-bet-ledger.yaml` +76/−1；spec +114（新）；`test_ci_surface_judges_wired.py` +56（新） |
| lane | 单 commit 三 lane：`{governance_code, docs, docs_data}`，属 `ALLOWED_COMBOS` ⇒ `change-lane-check` PASS |
| CI | PR #5721 全部 26 个 check 无 failure |

**回滚**：单 commit squash，回滚即 `git revert 9cfef2969`（或 `gh pr revert 5721`）。
回滚的代价是「那 12 个元规则判据重新退回只在本地跑」—— 即本轮修复前的老行为，
不会引入新的破坏面，也不会留下半接线状态（接线是一次性的整块增删）。

## fresh_receipt —— 本收据与实测读数本身可核

收据里的每个数字都有对应的可复现命令：`47 passed`（干净检出）、`rc=1 / rc=0`（变异对照）、
`surfaces=161 wired=147/161`（ci-surfaces 现场读数）、`23 pass + 3 skipping`（CI check 读数）、
`274→275 / 131→144 / 143→131 / 106→119`（同一口径重测的交付前后对照）。
复现步骤见下方 `replay`。

## replay —— 可复现步骤

```
# 1. 干净检出（不带 worktree 状态）
rm -rf /tmp/t10-379-clean && mkdir -p /tmp/t10-379-clean
git archive origin/main | tar -x -C /tmp/t10-379-clean
cd /tmp/t10-379-clean

# 2. 13 个判据全绿
uv run --with pyyaml --with pytest --with pytest-timeout --python 3.13 \
  python -m pytest \
    tests/unit/test_ci_surfaces_check_tool_scope.py \
    tests/unit/test_ci_surfaces_false_wiring_invocation.py \
    tests/unit/test_ci_surfaces_wired_count_note.py \
    tests/unit/test_ci_surfaces_wired_semantics.py \
    tests/unit/test_gate_broken_skip_report.py \
    tests/unit/gac/test_not_measured_reason_vocabulary.py \
    tests/unit/gac/test_check_evidence_honest_closure_not_measured.py \
    tests/unit/gac/test_check_severity_registry_not_measured.py \
    tests/unit/gac/test_check_work_landed_not_measured.py \
    tests/unit/gac/test_gac_local_gate_not_measured.py \
    tests/unit/gac/test_dependency_baseline_not_measured.py \
    tests/unit/test_doc_link_check_not_measured.py \
    tests/unit/gac/test_ci_surface_judges_wired.py \
    -q
# ⇒ 47 passed

# 3. 变异验证（删一行接线 ⇒ 判据必须红）
#    只用 uv 环境；系统 python3 未装 pytest，rc=1 是「仪器没跑」不是「判据红了」
uv run --with pyyaml --with pytest --with pytest-timeout --python 3.13 \
  python -m pytest tests/unit/gac/test_ci_surface_judges_wired.py -q
# ⇒ 1 passed（复原态）

# 4. CI 平面未受影响
uv run --with pyyaml python bin/gac/check-ci-surfaces.py
# ⇒ ✅ CI 平面干净
```

## cleanup —— 交付后现场

| 项 | 状态 |
|---|---|
| 变异验证用临时改动 | 已复原（`git status --short` 无残留，workflow 文本逐字节比对一致） |
| 干净检出临时目录 `/tmp/t10-379-clean` | 本机临时产物，不在仓内；worktree 释放后随 `/tmp` 清理 |
| `runtime/affected/bet-y2q4-t10-379.json`（affected-graph 回执） | 本地态产物，**不入库**（`origin/main` 的 `runtime/affected/` 下无任何跟踪记录），worktree 释放时清理 |
| 交付 worktree `ws-ws-ci-surface-judges` | 收口 PR 合并后经 `gac-worktree.sh release` 释放 |
| 宿主态 | **未改动**：未部署、未重启 launchd、未执行任何真实发布或迁移 |

## 限制（如实入账）

- **仍有 131 个根仓判据未被任何 CI 路径引用**（交付前 143）。宿主态断言、macOS 工具链、
  长耗时三类未在本轮判据面内 —— 接入它们需要先解决「在 `ubuntu-latest` 上怎么给出一个
  有意义的读数」，不是加一行 `run:` 能解决的。
- **接线自证判据认的是文本，不是 YAML 语义**：它只认 `python3 -m pytest <path>` 这个
  字符串出现在 workflow 文本里。若路径被拼成变量、用 YAML 锚点、或 `run:` 被拆成多行形式，
  自证判据会漏判 —— 它钉的是「这一行还在」，不是「这一步会被执行」。
- **规格原文自相矛盾**（「当前 106 条」与「现有 103 条」并列），已按实测订正为 106 条
  并补「交付后实测」表；台账 `accepted_specifications.content_digest` 已同步指向修订后字节的
  sha256（`8db55417cfd45a6a67419697887c431edaf417e74770e18763d4be9aaaa62588`）。
- **BET 号段是共享命名空间**：原拟 `BET-Y2Q4-T10-378`，被并发 run 占用后改号
  `BET-Y2Q4-T10-379` 并从最新 `origin/main` 重开分支，未接管他人活锁。
- 本地门禁 `check-governance-ratio` 为 FAIL（ratio 44.8% > 40%，window=30d total=174
  governance=78 flex=96）—— **预存**的全局态问题，与本 diff 无关（该比值是运行窗口内的
  历史统计，不随本轮改动变化）。该检查在 `ci-surfaces.yaml` 里登记为 `workflow: (none)` /
  `gate: true` / `triggers: []` ⇒ **它从不在 CI 上跑**（另列为待裁项）。
- 本轮**未修** CI 可见性的全局缺口，只补了元规则那一组。
