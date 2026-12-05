---
schema: md/v1
status: active
lifecycle: history
owner: governance-agent
last-reviewed: 2026-12-02
type: report
bet_id: BET-Y2Q4-T10-381
title: BET-Y2Q4-T10-381 收口收据 —— 根仓判据 CI 可见性第二期
---

# BET-Y2Q4-T10-381 收口收据

工程腿 = PR #5728 squash `0eefa2c11fe10eba0b2dd149b4de92257b602696`（2 个 commit：
`dadeb869f` feat(gac) 接线与可见性判据、`31b16d317` chore(ssot) 登记面镜像）。
本文件是 completion-evidence-matrix/v1 的 diff / rollback / tests / fresh_receipt / live_canary /
replay / cleanup 七项载体。

**闭包权限声明**：本轮**没有闭任何在册债条**，未改动任何他人在册债条的 `lifecycle_state` /
`gate_level` / `severity` / `weight` / `evidence_refs`；未改门禁阈值（`GOVERNANCE_CEILING` /
`WARN_THRESHOLD` / `GOVERNANCE_*`）；未改 `bin/gac/check-ci-surfaces.py` 的口径，未改
`.omo/_truth/registry/ci-surfaces.yaml` 的**任何既有条目**（只新增一条 `tests/unit/**`）；
未动机器级 launchd / crontab；本轮**未执行任何真实发布或真实迁移**；**未部署**到宿主。

## 交付面

| 件 | 内容 |
|---|---|
| `.github/workflows/governance-check.yml` | ① `on.push.paths` / `on.pull_request.paths` 各补 `tests/unit/**`；② 新增 `Root judge batch (shadow tier)` 步骤（`continue-on-error: true` + `python3 -m pytest tests/unit -q --timeout=600`） |
| `.omo/_truth/registry/ci-surfaces.yaml` | `workflow_triggers[governance-check.yml].paths` 镜像 `tests/unit/**`（`check_workflow_trigger_drift` 按**集合相等**比对） |
| `tests/unit/gac/test_root_judges_ci_visible.py` | 新增可见性不变量判据（4 例）：严口径覆盖 + 自指自证 + 触发面 + `on:` 块重复事件键 |
| `docs/superpowers/specs/2026-12-02-root-judges-ci-visible-phase2.md` | 规格：背景（含「口径必须分清」）、H1–H7、A1–A6、交付形态的一处收敛、三行规格修订记录 |
| `docs/plans/3y-bet-ledger.yaml` | 台账条目 `BET-Y2Q4-T10-381`（`accepted_specifications` 绑定 + `completion_evidence`） |

**本轮是接线，不是修判据**：所有被接线判据文件的内容**一字未改**；
`bin/gac/check-ci-surfaces.py` 口径未改；`ci-surfaces.yaml` 的既有条目未改。

## 口径 —— 三个「接上了」不是一回事

| 口径 | 定义 | 交付前 `origin/main@015a240eb` | 交付后 `main@0eefa2c11` |
|---|---|---|---|
| 宽口径 | 路径出现在 workflow **全文** | 131 个未接入 / 275 | 0 / 276 |
| **严口径** | 被某个**可执行** pytest 调用的**目标**覆盖 | **156 个未接入 / 275** | **0 / 276** |
| 触发口径 | 改动会触发该 workflow | `on.*.paths` 只列 2 个具体文件 ⇒ 只改判据的 PR **不触发** | `tests/unit/**` ⇒ 触发 |

两个口径的差（131 vs 156）= 「注释里提过 ≠ 会被执行」的量（25 个）。
触发口径这一层最容易被忽略：执行面接得再全，workflow 不触发就是空转。

## tests —— 用例与变异对照

```
uv run --with pyyaml --with pytest --with pytest-timeout --python 3.13 \
  python -m pytest tests/unit/gac/test_root_judges_ci_visible.py -q
→ 4 passed
```

**变异验证**（接线可见性的有效性）：

| 变异体 | 实测 | 被谁抓住 |
|---|---|---|
| 删掉批量 pytest step | **rc=1**，2 failed ✅ | 覆盖判据 + 自覆盖判据 |
| 从 `on.pull_request.paths` 删掉 `tests/unit/**` | **rc=1**，1 failed ✅ | 触发面判据 |
| 复制 `push:` 块（重复事件键） | **rc=1**，1 failed ✅ | H7 判据 |
| 复原（三次） | **rc=0**，4 passed ✅ | — |

每次复原后 workflow 的 sha256 与变异前**逐字节一致**（`171ca2508650…`）。

**一处必须记录的读数陷阱**：变异验证的**第一版** harness 三条变异体**全部读到绿**。
根因是同一个 off-by-one 两次：「找块尾」的扫描从**节头行本身**开始，于是
`end == start`，**变异体一个字节都没改** —— 字节没变，判据自然还是绿的。
修正后加了守卫：**变异必须真的改变字节**，否则断言「这条读数是空转」。
⇒ **空转的变异读数是绿的，而且绿得很有说服力。** 没有这道守卫，这三条绿会被当成
「判据有效」写进收据。

## live_canary —— 接线在真 CI 上生效

「接线是否真的生效」不能靠读 YAML 自证，唯一的现场读数是**CI runner 上那一步真的
跑了**。PR #5728 的 CI 读数：

| 项 | 读数 |
|---|---|
| check 总数 | **26（23 pass + 3 skipping + 0 failure）** |
| `governance-verify` | 含新增 `Root judge batch (shadow tier)` 步骤，读数 `51 failed, 3228 passed, 64 skipped, 40 warnings in 259.62s (0:04:19)`（shadow 态 ⇒ 不阻断） |
| `gac-gate` / `gac-gate-aux` / `interface-check` / `meta-doctor` / `evidence-gate` / `bet-done-transition` / `actionlint` / `check-yaml` / `shellcheck` / `debt-audit` / `omo governance audit` | 全部 pass |
| skipping 的 3 项 | `Documents domain projects` / `doc-claims` / `doc-freshness`（本 PR 无对应改动面，登记面跳过而非漏跑） |

**触发面修复的现场证据**：本 PR 新增的判据文件在 `tests/unit/gac/` 下，**不匹配**既有的
`tests/unit/test_*.py`（单层）模式 —— 没有 `tests/unit/**` 就没有任何 workflow 会因它而跑。

**批量 step 的 ubuntu 红名单（第二腿的输入）** —— 51 条集中在 10 个文件：

| 文件 | 失败数 | 症状 |
|---|---|---|
| `tests/unit/gac/test_codex_worker_adapter.py` | 28 | `execution_clone_failed`（该判据把 receipt 写进检出根，CI 上克隆必失败） |
| `tests/unit/gac/test_orca_codex_supervisor.py` | 10 | `codex_not_found`（runner 上无 codex CLI） |
| `tests/unit/test_b4b_ruler_path_discriminator.py` | 4 | `install_root() -> None`（runner 上无运行时安装位） |
| `tests/unit/test_scheduler_compile_launchd_plane.py` | 2 | launchd 登记在 macOS 已安装、runner 上没有 |
| `tests/unit/gac/test_gac_bump_fast.py` | 2 | `git submodule add` rc=128（runner 禁 `protocol.file.allow`） |
| `tests/unit/test_ssot_guardian_submodule_diagnosis.py` | 1 | `git commit` rc=128（同上） |
| `tests/unit/test_reference_cell_direct_local_schedule.py` | 1 | 断言里**硬编码了本机路径** `/Users/xiamingxing/…` |
| `tests/unit/test_panorama_runtime_scheduler.py` | 1 | 断言里**硬编码了本机路径** `/Users/xiamingxing/.local/bin` |
| `tests/unit/test_cron_interpreter_executability.py` | 1 | runner 上缺该 cron 的依赖 |
| `tests/unit/gac/test_managed_python_runtime.py` | 1 | pyyaml profile 期望走 `uv` fallback，runner 上走了 `path` |

⇒ 上一期「剩余的不能接」**方向对、证据缺**：确实存在一整族宿主态依赖。
上一期是**先归因后跳过**，本轮是**先接上、再让真 CI 说红名单** —— 后者有证据，
且精确到文件与症状。

## fresh_receipt —— 本收据与实测读数本身可核

收据里的每个数字都有对应的可复现命令：`3277 passed / 63 skipped / 390.63 秒`（本地全树
批量）、`51 failed / 3228 passed / 64 skipped / 259.62s`（ubuntu 全树批量）、
`rc=1 / rc=0`（变异对照）、`surfaces=161 wired=147/161 unwired=14 orphan_registered=0`
（ci-surfaces 现场读数）、`23 pass + 3 skipping`（CI check 读数）、
`275→276 / 156→0`（严口径交付前后对照）。复现步骤见下方 `replay`。

## diff —— 交付面与可回滚性

| 项 | 值 |
|---|---|
| 变更文件数 | 5 |
| 合并 commit | `0eefa2c11fe10eba0b2dd149b4de92257b602696`（PR #5728 squash） |
| diff 体量 | `5 files changed, 501 insertions(+), 1 deletion(-)` |
| 逐件 | `governance-check.yml` +13；`ci-surfaces.yaml` +1；spec +161（新）；`test_root_judges_ci_visible.py` +242（新）；台账 +85/−1 |
| lane | 两个 commit：`{governance_code, docs, docs_data}` 与 `{governance_state}`，均属 `ALLOWED_COMBOS` ⇒ `change-lane-check` PASS |
| CI | PR #5728 全部 26 个 check 无 failure |

**回滚**：两个 commit 顺序 squash，回滚即 `git revert 0eefa2c11fe10eba0b2dd149b4de92257b602696`
（或 `gh pr revert 5728`）。回滚的代价是「根仓判据重新退回只在逐文件白名单里被跑」——
即本轮修复前的老行为，不会引入新的破坏面，也不会留下半接线状态（接线是一次性的
整块增删）。

**一次跨 base 重放**：PR 首次开出来即 `CONFLICTING` —— 上游 #5725 并发追加了
`BET-Y2Q4-T10-380`，与本分支 `ledger-safe-insert` 的插入锚点相同。按本仓跨 base 重放
纪律（PITFALL-COO-005），**不在旧 base 上解冲突**，而是从最新 `origin/main` 重开分支、
重做内容后重开 PR（4 个非台账文件按字节取回，台账条目在新 base 上重新落位，
`bets now 629`）。台账 diff 复核：84 增 / 1 删，那 1 删是 `total_bets: 628` → `629`
的值替换，不是内容删除。旧 PR #5727 已关闭并注明取代关系。

## replay —— 可复现步骤

```
# 1. 干净检出（不带 worktree 状态）
rm -rf /tmp/t10-381-clean && mkdir -p /tmp/t10-381-clean
git archive origin/main | tar -x -C /tmp/t10-381-clean
cd /tmp/t10-381-clean

# 2. 可见性判据全绿
uv run --with pyyaml --with pytest --with pytest-timeout --python 3.13 \
  python -m pytest tests/unit/gac/test_root_judges_ci_visible.py -q
# ⇒ 4 passed

# 3. 批量目标全绿（本地 CI 等价环境：有 .git + 子模块已初始化 + pydantic + rich）
uv run --with pyyaml --with pydantic --with pytest --with pytest-timeout --with rich \
  --python 3.13 python -m pytest tests/unit -q --timeout=600
# ⇒ 3277 passed, 63 skipped in 390.63s

# 4. CI 平面未受影响
uv run --with pyyaml python bin/gac/check-ci-surfaces.py --json
# ⇒ ok=true surfaces=161 wired_tools=147 unwired_count=14 orphan_registered=0

# 5. 台账无新增红
uv run --with pyyaml python bin/plan/bet-ledger.py lint
# ⇒ OK -- 629 bets, 17 tracks, no errors
```

ubuntu 侧的读数（51 failed / 3228 passed / 64 skipped）由 PR #5728 的
`governance-verify` job 产生，原始日志见该 run 的 `Root judge batch (shadow tier)` 步骤。

## cleanup —— 交付后现场

| 项 | 状态 |
|---|---|
| 变异验证用临时改动 | 已复原（三次，字节逐一致） |
| 变异 harness | `/tmp/t10-381-mutations.py`（仓外临时产物，不入库） |
| 干净检出临时目录 | 未创建（本轮直接用 worktree 复测，无 `/tmp` 检出副本残留） |
| `runtime/affected/bet-y2q4-t10-381.json`（affected-graph 回执） | 本地态产物，**不入库**，worktree 释放时清理 |
| 交付 worktree | 收口 PR 合并后经 `gac-worktree.sh release` 释放 |
| 宿主态 | **未改动**：未部署、未重启 launchd、未执行任何真实发布或迁移 |

## 限制（如实入账）

- **批量 step 仍是 shadow 态**（`continue-on-error: true`）。**第二腿（升级为阻断）未做** ——
  ubuntu 红名单刚拿到（51 条 / 10 个文件），**逐族定性**（宿主态依赖 vs 判据缺陷）
  尚未完成，阻断范围不能凭猜测定。
- **两个判据有「硬编码本机路径」的缺陷**（`test_reference_cell_direct_local_schedule.py`、
  `test_panorama_runtime_scheduler.py`）—— 那是判据缺陷不是环境问题，本轮只记录不改，
  单独开 BET。
- **与既有 119 条逐文件 step 重复执行**（已逐文件接线的判据会被跑第二遍）。本轮不清理
  （删既有 step 会撞上 `test_ci_surface_judges_wired.py` 的 13 条指名断言）。
- **CI 时长增加**：批量 step 放在 `governance-verify` job 内、`make governance-verify`
  **之前**（这样即使阻断门禁红了，红名单也已收集），代价是该 job 关键路径 +~4~7 分钟。
- **可见性判据认的是「`python3 -m pytest <target>` 同行」这一形态**：跨行写法、变量拼接
  的目标不会被识别。它钉的是「这一行还在」，不是「这一步一定会被执行」。
- **触发面只改了 `governance-check.yml` 一个 workflow 的 push / pull_request**；其它
  workflow 的触发面未在本轮审计范围内。
- **本轮未修** `check-governance-ratio` 恒为 `measured:false` 的缺陷（ADR-0249 的 40%
  上限从未在 CI 被执行）—— 修法涉及「这面是否该入库」的政策判断，另开 BET。
- **价值轴 NOT_PROVEN**：`value_indicator_policy: false` —— 本 BET 是治理接线类任务，
  不产生可度量业务收益。
