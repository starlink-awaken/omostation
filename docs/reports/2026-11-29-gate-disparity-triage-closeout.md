---
schema: md/v1
status: active
lifecycle: history
owner: governance-agent
last-reviewed: 2026-11-29
type: report
bet_id: BET-Y2Q4-T10-373
title: BET-Y2Q4-T10-373 closeout — 门禁快照与物理实测的差异分诊器
---

# BET-Y2Q4-T10-373 收口收据

工程腿 = PR #5703 squash `89612bd608bb46207b534c572d77fa601563a80e`（8 件：
`bin/gac/gate-disparity-triage.py`、`tests/unit/gac/test_gate_disparity_triage.py`、
`bin/_registry/scripts/governance/gate-disparity-triage.yaml`、
`.omo/_truth/registry/governance-checks.yaml`、`.omo/_truth/registry/ci-surfaces.yaml`、
`.github/workflows/governance-check.yml`、`docs/superpowers/specs/2026-11-29-gate-disparity-triage.md`、
`docs/plans/3y-bet-ledger.yaml`）。
本文件是 completion-evidence-matrix/v1 的 diff / rollback / tests / fresh_receipt / live_canary / replay / cleanup 七项载体。

**闭包权限声明**：本轮**没有闭任何在册债条**，未改动任何他人在册债条的 `lifecycle_state` /
`gate_level` / `severity` / `weight` / `evidence_refs`；未改门禁阈值；未动治理占比判据面
（`GOVERNANCE_CEILING` / `WARN_THRESHOLD` / `GOVERNANCE_*`）；未动机器级 launchd / crontab；
本轮**未执行任何真实发布或真实迁移**。

## 交付面

| 件 | 内容 |
|---|---|
| `bin/gac/gate-disparity-triage.py` | 只读诊断工具：读 agent-brief 快照失败集 → 对每个门禁按**它自己的判据源**做物理实测 → 四类归因（`self_healed` / `real_failing` / `probe_unavailable` / `precondition_blocked`）+ 证据 + 人读结论。硬不变量「探针没跑成 ≠ 绿」由单入口 `classify()` 承载 |
| `tests/unit/gac/test_gate_disparity_triage.py` | 14 例，**一律起子进程跑真实 CLI**（不 import 函数体直接调）；用 tmp 假 code root 喂罐头 JSON，不依赖宿主态 |
| `docs/superpowers/specs/2026-11-29-gate-disparity-triage.md` | 规格：契约背景、四类词表、硬不变量、明确不做、验收条款（9 项必钉面 + 变异验证） |
| `bin/_registry/scripts/governance/gate-disparity-triage.yaml` | 新脚本登记（`script-registry/v1`） |
| `.omo/_truth/registry/governance-checks.yaml` | `script_baseline` 746 → 747 |
| `.omo/_truth/registry/ci-surfaces.yaml` | 登记 CI 面：`gate: false`（advisory），CI 侧只跑 `--plan --json` |
| `.github/workflows/governance-check.yml` | 新增契约门禁 step（跑本 BET 的 pytest） |

## live_canary —— 真机读数

量具 = `python3 bin/gac/gate-disparity-triage.py --brief ~/.local/state/omostation/prod/runtime/dashboard/agent-brief.json --json`，
物化 brief 快照 `gates_failing = ["A3", "A9", "RF0"]`（`snapshot_at 2026-11-29T05:54:23Z`）。

| 门禁 | 快照标记 | 物理实测 | 分类 | 备注 |
|---|---|---|---|---|
| A1 / A2 / A4 / A5 | 否 | PASS | `self_healed` | — |
| A3 | **是** | PASS | `self_healed` | 快照判红但物理已绿 ⇒ 无事可做 |
| A6 | 否 | **FAIL** | `real_failing` | `probes passed=3/6 failed=run_list,worker_list,worker_show`（宿主 Orca 未运行） |
| A7 / RF0 / RC-DL | RF0 是 | PASS | `self_healed` | RF0 快照判红但物理已绿 ⇒ 无事可做 |
| A8 / A9 | A9 是 | UNMEASURED | `precondition_blocked` | blocker `projection_publish_not_authorized` |

汇总：`self_healed=8 / real_failing=1 / probe_unavailable=0 / precondition_blocked=2`；
`actionable = ["A6", "A9"]`。

**读数含义**：没有分诊器时，A3 与 RF0 每轮快照轮转都会进待办列表（无谓追查）；
A6 是快照**没标**但物理真红（快照滞后于实测的另一侧，仍被正确捕获）；
A9 是「不可测」而不是「坏了」——归因结论与物理读数分离。

### 判据源映射自证

工具输出 `mapping_mirror.checked=true`，上游 `GATE_REVERIFY_SCRIPTS` = A6 `bin/gac/orca-r0-verify.py`、
A7 `bin/gac/multica-as0-verify.py`、RF0 `bin/gac/ruflo-rf0-verify.py`；与工具内表逐字一致，漂移即 exit 3。

### 快照缺席路径

不带 `--brief`（且默认 state root 下无 brief）时：快照轨报 `brief_unreadable:FileNotFoundError`、
工具 **exit 2**，但**仍跑完全部 11 个门禁的物理实测**并在输出里给结论 —— 快照缺席只否证第一轨，不否证第二轨。

## tests —— 验证

- `uv run --with pyyaml --with pytest --with pytest-timeout --python 3.13 python -m pytest tests/unit/gac/test_gate_disparity_triage.py -q` → **14 passed**。
- `pytest tests/unit/gac/ -q` → **873 passed / 2 failed / 63 skipped**；两个 failed 均已分诊：
  1. `test_governance_orchestrator_paths.py::test_compliance_check_reaches_all_five` —— 新脚本未入库时被 `script-registry.py validate` 判孤儿（该检查只看 `git ls-tree HEAD`）；**提交后即绿**（`VALIDATION PASSED: 747 scripts registered`，该用例复跑 passed）。
  2. `test_codex_worker_adapter.py::test_worker_adapter_reconciles_both_planes_and_appends_real_origin_ack` —— 测试环境缺 `pydantic`（`ModuleNotFoundError: No module named 'pydantic'`），补 `--with pydantic` 后 **passed**。与本 diff 无关（失败点在 `projects/ecos` 的 MOF 生成模型导入链）。
- **变异验证**（判别力）：把 `classify()` 的 UNMEASURED 兜底改判 `self_healed`（即移除「探针没跑成 ≠ 绿」）→ **4 failed / 10 passed**，用例变红。缺陷态会红、修复态才绿 ⇒ 这条不变量真被钉住。
  变异前曾出现「改 `classify()` 兜底但 14 例全绿」——因为该守卫当时散落在各分支的硬编码 `return` 里，`classify()` 的兜底是死代码；**守卫必须只有一处入口**。
- `python3 bin/ssot/script-registry.py validate` → `VALIDATION PASSED: 747 scripts registered`。
- `python3 bin/gac/check-ci-surfaces.py --json` → ok=true，161 surfaces。
- `uv run --with pyyaml python bin/plan/bet-ledger.py lint` → `OK -- 621 bets, 17 tracks, no errors`。
- CI：PR #5703 **24 项检查全绿**（含 `gac-gate` 2m18s、`governance-verify` 5m5s、`integration (3.13)` 3m15s、`interface-check` 4m57s、`bet-done-transition`、`phase-gate`），`mergeStateStatus=CLEAN`。
- `make gac-local-gate` → **FAIL | 2 SOFT WARN**；两个失败项与本 diff 无关：
  1. `check-governance-ratio` —— 运行态读数 **提交前后完全相同**（168 runs / 78 governance / 46.43% > 40% 上限），且本 run id（`20261129T055402Z-bet-execution-cfbe513b`）**不在计数内**；属预存超标，已在册于
     `OMO-DEBT-GATE-GOVERNANCE-RATIO-CI-HAS-NO-POPULATION-WAIVER-CANNOT-COINCIDE`。
  2. `check-evidence-freshness` —— `measured=false, reason=generation_failed`（`import_failed`），属仓内 `KNOWN_NOT_MEASURED_REASONS` 登记的 not-measured 跳过面（#5557）。
  - 提交前另有 `script-registry-validate` 一项 FAIL，成因是本 PR 的新脚本尚未入库（检查只看 `git ls-tree HEAD`），提交后即绿 —— 属**自证型瞬时红**，非缺陷。
- 未使用 `--no-verify`，未绕过任何钩子；未自签任何豁免。

## diff —— 内容等价

`git diff --stat 9dedb357a..89612bd60` = PR #5703 的 8 件（`+1388 / -2`），与 PR 文件清单逐件一致，
未引入分支外内容（squash 未带进 `runtime/affected/` 等非声明面）。

## rollback —— 回滚

`git revert -n 89612bd608bb46207b534c572d77fa601563a80e` 即完全回滚：新增工具是**纯加法**，
既有门禁判定、阈值与契约面（`materialize-agent-brief.py` / `panorama-collect.py` 的输出形态）一字未改。
回滚不涉及数据迁移、状态面写入或机器级动作 —— 本 BET 全程未执行真实发布/迁移。
回滚后 CI 面与脚本登记同步移除，`script_baseline` 回到 746。

## replay —— 回放

`.omo/_knowledge/retros/BET-Y2Q4-T10-373.md`（四问结构 + 真机读数表 + 变异验证记录）。
retro 记录了本轮最容易复发的三点：守卫必须只有一处入口；空诊断等于没测；副作用可能先于前置条件发生。

## cleanup —— 清理与边界

- 未改动任何在册债条的 `lifecycle_state` / `gate_level` / `severity` / `weight` / `evidence_refs`；未闭任何债条。
- 未动机器级状态（launchd / crontab / sudo tmutil），未执行真实发布或迁移。
- 未写 `.omo/_knowledge/pitfalls/**` 正文，未写 `docs/pitfalls.md`。
- 工具 advisory：退出码默认 0（快照不可读 2、工具不可用 3），结论在 JSON 里；是否升阻断属 registry 裁决。

## 已知边界（如实入账）

1. **A8/A9 默认不测**。其唯一物理判据源 `bin/panorama/panorama-collect.py --gates` 在打印门禁前会**发布一个 projection revision**，
   本工具的契约是只读，故默认不授予发布许可 → 归 `precondition_blocked`（需显式 `--allow-projection-publish`）。
   在该许可下，A8/A9 的前置条件（HEAD == `origin/main`、工作树干净）仍会先被只读复检；不满足即不执行 ——
   因为采集器的 `main()` **第一步**就是 `git checkout -- .omo/`，副作用可能先于它的拒绝条件发生。
2. **A1..A5 只覆盖 7 个门禁中的 5 个**：`gate-health-check.py` 产 A1..A5 与两个 A1.3，不产 A6..A9/RF0/RC-DL，
   后者各自走自己的 verifier。本轮把缺口补上，但**门禁总集**（11 个）与 `gate-health-check.py` 的覆盖面（7 个）仍是两套口径，
   仓内既有注释已自认这点 —— 本轮未合并这两个口径（属另一件事）。
3. **快照轨的默认路径依赖 `state_root()`**。在非规范 worktree 里 `state_root()` 指向 worktree 自身，
   其下没有物化 brief ⇒ 快照轨报不可用（exit 2），物理轨不受影响。这是仓内双根契约的既有行为，不是本工具的缺陷，
   但使用者需知道「快照缺席」不等于「没有失败门禁」。
4. **本工具只回答「现在实测是什么」**，不回答「该不该修」—— 后者仍是人的判断。
5. **A6 的红是宿主态**（Orca 应用未运行），本工具只报读数，不代为拉起应用。
