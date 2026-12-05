---
schema: md/v1
status: active
lifecycle: history
owner: governance-agent
last-reviewed: 2026-11-29
type: report
bet_id: BET-Y2Q4-T10-375
title: BET-Y2Q4-T10-375 closeout —— 差异分诊器的快照读面修正
---

# BET-Y2Q4-T10-375 收口收据

工程腿 = PR #5708 squash `f9fc7252666b1f65ffe449985fb369401c20d41b`（4 件：
`bin/gac/gate-disparity-triage.py`、`tests/unit/gac/test_gate_disparity_triage.py`、
`docs/superpowers/specs/2026-11-29-triage-snapshot-read-plane.md`、
`docs/plans/3y-bet-ledger.yaml`）。
本文件是 completion-evidence-matrix/v1 的 diff / rollback / tests / fresh_receipt / live_canary /
replay / cleanup 七项载体。

**闭包权限声明**：本轮**没有闭任何在册债条**，未改动任何他人在册债条的 `lifecycle_state` /
`gate_level` / `severity` / `weight` / `evidence_refs`；未改门禁阈值；未动治理占比判据面
（`GOVERNANCE_CEILING` / `WARN_THRESHOLD` / `GOVERNANCE_*`）；未动机器级 launchd / crontab；
本轮**未执行任何真实发布或真实迁移**；**未部署**到宿主；未改 `state_root()` 语义。

## 交付面

| 件 | 内容 |
|---|---|
| `bin/gac/gate-disparity-triage.py` | 默认快照读面由**单一路径**改为**候选链**解析（`profile_env` → `profile_registry` → `code_root`，取第一个可读的）；快照返回体带 `source` / `source_kind` / `source_has_scheduled_writer` / `newer_candidate_exists` / `candidates`；注册表出现多个不同声明时**拒绝猜**；显式 `--brief` 不被改写 |
| `tests/unit/gac/test_gate_disparity_triage.py` | 新增 6 条**默认读面**用例（该路径此前零覆盖），全部走真实 CLI 子进程 + 构造的假 code root |
| `docs/superpowers/specs/2026-11-29-triage-snapshot-read-plane.md` | 规格：写方/读方不对称背景、硬不变量、候选链优先级规则、歧义拒猜、明确不做、验收条款 |
| `docs/plans/3y-bet-ledger.yaml` | 台账条目 `BET-Y2Q4-T10-375`（含 `accepted_specifications` 绑定） |

CI 接线：`.github/workflows/governance-check.yml:553` 已含该测试文件
（`python3 -m pytest tests/unit/gac/test_gate_disparity_triage.py -q`）——
§7「判据不被任何 CI 路径跑 = 不存在」，本轮**未新增** CI 接线（上一轮 T10-373 已登记）。

## live_canary —— 真机读数（A/B 对照）

同一 worktree（`/Users/xiamingxing/ws-ws-triage-snapshot`）、同一时刻、同一命令，
只有工具版本不同。修复前版本取自 `origin/main`（PR #5708 的父提交），
临时放进 `bin/gac/` 以保证 `__file__` 反推根正确，跑完即删。

| 版本 | 命令 | rc | 快照轨读数 |
|---|---|---|---|
| 修复前 | `python3 bin/gac/_tmp_triage_before_375.py --json` | **2** | `available=false`，`error=brief_unreadable:FileNotFoundError`，`source=None` |
| 修复后 | `python3 bin/gac/gate-disparity-triage.py --json` | **0** | `available=true`，`source_kind=profile_registry`，`source_has_scheduled_writer=true` |

修复后完整读数：

```
snapshot.source          = /Users/xiamingxing/.local/state/omostation/prod/runtime/dashboard/agent-brief.json
snapshot.source_kind     = profile_registry
snapshot.source_has_scheduled_writer = true
snapshot.newer_candidate_exists = false
snapshot.snapshot_at     = 2026-11-29T07:24:39Z
snapshot.failing_gates   = ["A4", "A6", "A9"]
summary                  = {self_healed: 8, real_failing: 1, probe_unavailable: 0, precondition_blocked: 2}
actionable               = ["A6", "A9"]
```

**读数含义**：修复前读方在交付 worktree 里**读不到**快照（仓根那份物化产物不在检出里，
仓内没有排班写方），快照轨整轨失效 ⇒ `exit 2`；修复后读到 profile 根下**有排班写方**的那一份。

**宿主态数字**（`failing_gates` / `summary` / `actionable`）在本收据里**不作断言** ——
它们随宿主变化，不是不变式。收据断言的只有「读到了哪一份 / 有没有写方 / rc」。

**A8 / A9 仍是 `precondition_blocked`** —— 这是**契约本身**（只读面，不许发布投影），
不是本次修的缺陷；A6 的 `real_failing` 是宿主态（Orca 应用未运行 ⇒ `orca-runtime.json` 缺失），
不是仓库缺陷。

## tests —— 用例与变异对照

```
uv run --with pyyaml --with pytest --with pytest-timeout --python 3.13 \
  python -m pytest tests/unit/gac/test_gate_disparity_triage.py -q
→ 20 passed
```

**变异验证**（读面分支的有效性）：

| 变异体 | 实测 | 被谁抓住 |
|--------|------|----------|
| `declared_profile_state_root()` 恒返回 `None`（摘掉注册表分支） | **3 failed** ✅ | 注册表优先 / 注册表有排班写方 / 歧义拒猜 三条用例 |
| 复原 | 20 passed ✅ | — |

**为什么这些用例走真实 CLI 子进程**：本工具的缺陷风险在**接线层**
（门禁 id → 判据源 → 读数 → 分类）。仓内同形教训是
`tests/unit/test_gac_guard_submodules.py` 曾从生产脚本抽函数体直接调，
派发层 CLI 入口被替换掉时用例全程绿 —— 测试绕过接线就钉不住接线。
用例因此用构造的假 code root（tmp 目录 + 会输出罐头 JSON 的假探针脚本）
喂给 `--code-root`：既走真实 CLI 与真实 subprocess 接线，又不依赖宿主态读数。

**新增 6 条用例覆盖的默认读面路径**（此前零覆盖）：

| 用例 | 钉住的行为 |
|---|---|
| `test_default_read_face_prefers_the_declared_profile_root` | 注册表声明的那份优先于仓根副本；且选中的必须是 profile 那份（不是碰巧只有一份） |
| `test_default_read_face_flags_the_frozen_code_root_copy` | 只有仓根副本可读时如实标「无排班写方」—— 不冒充活读数 |
| `test_default_read_face_honors_the_env_profile_root` | env 是运行者的显式指定，优先于注册表推断；另有更新读数时如实报 `newer_candidate_exists` |
| `test_default_read_face_does_not_guess_an_ambiguous_registry` | 注册表多个不同声明时不猜 —— 该候选直接不参与 |
| `test_explicit_brief_flag_is_not_rewritten` | 显式 `--brief` 优先，不被候选链改写 |
| `test_missing_brief_still_fails_loudly_with_candidates` | 读不到就是读不到 ⇒ exit 2，且错误里带候选清单（不静默说「无失败门禁」） |

**邻近门禁（本地复跑，无回归）**：

```
uv run --with pyyaml --with pytest --with pytest-timeout --python 3.13 \
  python -m pytest tests/unit/gac/test_gate_disparity_triage.py -q
→ 20 passed（含既有 14 条）

uv run --with pyyaml python bin/plan/bet-ledger.py lint
→ OK -- 623 bets, 17 tracks, no errors
```

## diff —— 交付面与可回滚性

| 项 | 值 |
|---|---|
| 变更文件数 | 4 |
| 合并 commit | `f9fc7252666b1f65ffe449985fb369401c20d41b`（PR #5708 squash） |
| lane | 两个 commit 各自单 lane：`{governance_code}` 与 `{docs, docs_data}`；`change-lane-check --range origin/main..HEAD` ⇒ PASS |
| CI | PR #5708 全部 17 个 job pass（`governance-verify` / `gac-gate` / `integration (3.13)` / `interface-check` / `meta-doctor` / `evidence-gate` / `bet-done-transition` 等） |

**回滚**：单 commit squash，回滚即 `git revert f9fc7252`（或 `gh pr revert 5708`）。
回滚的代价是「快照轨退回到读不到 ⇒ exit 2」—— 即本轮修复前的老行为，
不会引入新的破坏面。

**diff 体量**：`bin/gac/gate-disparity-triage.py` +197/−22、`tests/unit/gac/test_gate_disparity_triage.py`
+146、`docs/superpowers/specs/2026-11-29-triage-snapshot-read-plane.md` +102（新）、
`docs/plans/3y-bet-ledger.yaml` +72/−1。

## fresh_receipt —— 读面 provenance 本身可读

修复后快照轨的返回体自带 provenance：读到的是哪一份（`source`）、它是哪一类来源
（`source_kind`）、有没有排班写方（`source_has_scheduled_writer`）、
有没有别的更新读数（`newer_candidate_exists`）、以及**全部候选**及其
`kind` / `path` / `readable` / `reading_at` / `has_scheduled_writer`。

「读数是哪来的」不再需要靠读代码或翻日志推断 —— 收据本身就是那份 provenance。

## replay —— 可复现步骤

```
# 1. 取修复前版本（PR #5708 的父提交）
git show origin/main:bin/gac/gate-disparity-triage.py > /tmp/triage-before-375.py

# 2. 在同一仓内跑修复前版本（临时放进 bin/gac/ 以保证 __file__ 反推根正确）
cp /tmp/triage-before-375.py bin/gac/_tmp_triage_before_375.py
python3 bin/gac/_tmp_triage_before_375.py --json ; echo "rc=$?"   # ⇒ rc=2, brief_unreadable
rm -f bin/gac/_tmp_triage_before_375.py

# 3. 跑修复后版本
python3 bin/gac/gate-disparity-triage.py --json ; echo "rc=$?"    # ⇒ rc=0, source_kind=profile_registry
```

## cleanup —— 交付后现场

| 项 | 状态 |
|---|---|
| 临时 A/B 脚本 `bin/gac/_tmp_triage_before_375.py` | 已删除（`git status --short` 无残留） |
| `runtime/affected/bet-y2q4-t10-375.json`（affected-graph 回执） | 本地态产物，**不入库**（仓内 `runtime/affected/` 无任何跟踪记录），worktree 释放时清理 |
| 交付 worktree `ws-triage-snapshot` | 收口 PR 合并后经 `gac-worktree.sh release` 释放 |
| 宿主态 | **未改动**：未部署、未重启 launchd、未执行任何真实发布或迁移 |

## 限制（如实入账）

- 注册表解析用**文本正则**（`OMOSTATION_STATE_ROOT:\s*(\S+)`），不是 yaml 解析 ——
  注册表若改成嵌套结构或引入锚点，解析会失配（表现为「无声明 ⇒ 回落仓根副本」，
  即回到修复前行为）。
- profile 根的「有排班写方」是**声明推定**（注册表里有该 env 声明 ⇒ 推定有写方），
  不是实测「那个 launchd 作业确实在跑」。作业停摆时本工具不会知道。
- 「读数最新」用 brief **内容里**的时间戳，不是文件 mtime —— 物化作业每次重写文件，
  mtime 不可信；但 brief 内容里没有时间戳时该候选会被判为不可读。
- 仓根那份**冻结副本仍在**（AGENTS.md §1.8 登记的债），本轮**只让工具不再把它当现场读数**，
  未修该不对称本身，也未改 `state_root()` 语义。
- 读面候选链只覆盖**本仓的物化 brief**；其他工具各自的读面不在本轮判据面内。
- 本地门禁 `check-governance-ratio` 为 FAIL（ratio 45.9% > 40%）—— **预存**的全局态问题，
  与本 diff 无关（本轮登记的是第 623 个 BET，未改变该比值的性质）。
- `check-evidence-freshness` 在本地门禁首跑报 `generation_failed / import_failed`，
  单独复跑与第二次整门禁均转 PASS（`ok=true, score=100`）—— 生成阶段的瞬时失败，
  非本轮改动引入。
