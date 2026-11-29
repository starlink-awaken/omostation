---
schema: md/v1
status: active
lifecycle: history
owner: governance-agent
last-reviewed: 2026-11-29
type: report
bet_id: BET-Y2Q4-T10-371
title: BET-Y2Q4-T10-371 closeout — 债条锚点回放信号（路径/片段双层判据）
---

# BET-Y2Q4-T10-371 收口收据

工程腿 = PR #5699 squash `0a0ea3c4c3b2e16d23e085f6b60b7ed739399453`（5 件：`bin/gac/check-debt-staleness.py`、
`tests/unit/gac/test_check_debt_staleness.py`、`docs/superpowers/specs/2026-11-29-debt-anchor-drift-signal.md`、
`docs/plans/3y-bet-ledger.yaml`、`docs/reports/2026-11-29-debt-anchor-drift-audit.md`）。
本文件是 completion-evidence-matrix/v1 的 diff / rollback / tests / fresh_receipt / live_canary / cleanup 六项载体。

**闭包权限声明**：本轮**没有闭任何在册债条**。未改动任何他人在册债条的 `lifecycle_state` /
`gate_level` / `severity` / `weight` / `evidence_refs`。3 条被判为「有死锚点」的候选全部经人工判读，
结论是「可闭候选 + 判据命令 + 读数」，闭包动作留给 principal。

## 交付面

| 件 | 内容 |
|---|---|
| `bin/gac/check-debt-staleness.py` | 新增 anchor 段：路径锚点解析（`ok` / `dead_file` / `dead_line` / `ambiguous` / `external`）+ 代码片段锚点回放（原子序列子序列比对，分 `dead_snippet_symbol_gone` 强 / `dead_snippet_form_drift` 弱）。片段准入 13 条形状规则 + 13 个理由码；搜索面排除 `docs/` 与 `.omo/` 整棵树；批量探针每仓一次 `git grep` |
| `tests/unit/gac/test_check_debt_staleness.py` | 13 个用例（原 6 + 新 7）：原子序列、包裹层容忍、债条 ID 排除、被拒理由码、合成仓正反例、`.asset` 路径正则、无 git 时不假绿、self_test 健康 |
| `docs/superpowers/specs/2026-11-29-debt-anchor-drift-signal.md` | 规范：三层锚点设计、准入门槛、原子序列比对、实现面限制、两级分级、诚实性纪律、实测读数、非目标、已知边界 |
| `docs/reports/2026-11-29-debt-anchor-drift-audit.md` | 实机读数 + 3 条候选的人工判读 + 4 条本层看不见的债条 + 「不构成闭包授权」声明 |
| `docs/plans/3y-bet-ledger.yaml` | `BET-Y2Q4-T10-371` 条目（spec 绑定 `sha256:a399d7590b2885b9df0b71ca5f4744da62cedd02793a8a6b3b0c28a05e8a1697`、done_when 12 条、verify 5 条、非目标 4 条、completion_evidence 三轴） |

## live_canary —— 真机读数

量具 = `python3 bin/gac/check-debt-staleness.py --json`，在本仓 HEAD（`0a0ea3c4c3b2e16d23e085f6b60b7ed739399453`）实跑。

| 指标 | 值 |
|---|---|
| identified 条目 | 46 |
| 有死锚点 / 无死锚点 | 3 / 43（`no_anchor` 分母显式打出） |
| 路径锚点 | ok=177、dead_file=0、dead_line=1、ambiguous=0 |
| 代码片段 | 共 32，仍在仓内 30，已查无此物 2（`symbol_gone=0`、`form_drift=2`） |
| 片段被拒 | 815，理由分布逐条打出（`not_code_shape=359`、`file_reference=222`、`non_ascii=130`、`placeholder=27`、`shell_command=23`、`no_distinctive_token=13`、`numeric_reading=12`、`data_literal=7`、`cli_flag=6`、`too_short=5`、`shell_pipeline=5`、`glob=4`、`line_reference=2`） |
| 散文里无行号的路径引用（未判定） | 267 |
| 运行时长 | 约 5s（两次实测 4.8–4.9s / 5.7s） |

读数末尾打印「片段认不出来 ≠ 债条失效」这句提示。工具 exit 0（advisory，与既有 `affected_roots` 信号同档）。

### 3 条候选的人工判读

| 债条 | 判据读数 | 人工判读 | 结论 |
|---|---|---|---|
| `OMO-DEBT-RETRO-ATTRIBUTION-FILENAME-ONLY-NO-CROSSCHECK` | 片段锚点认不出 | `bin/plan/chain_bind.py:133` 已有 `retro_attribution_mismatch()`，并在 `:385`/`:426` 接进两条绑定路径 | 缺陷构造**已被修掉** ⇒ 可闭候选，**本轮不闭** |
| `OMO-DEBT-WORKFLOW-CLOSEOUT-OK-FIELD-TAUTOLOGY` | 路径锚点 `dead_line` | `projects/omo/src/omo/cli.py` 现 502 行，`:516` 越界；但 `lifecycle.py:1715`/`:1739` 仍读 `"ok": status == "ok"` ⇒ 主张**仍成立**；closeout CLI 已搬至 `src/omo/workflow/cli.py:517`，`:535` 仍有 `return 0 if report["ok"] else 1` | **不闭**，行号引用需重指 |
| `PANORAMA-LAUNCHD-FACET-SCHEMA-MISMATCH` | 片段锚点认不出 | 生产端 `bin/panorama/panorama-collect.py:1940`/`:2017` 发 `launchd-health-projection/v1`，消费端要 `launchd-health-observation/v1` | **仍成立**，**不闭** |

另 1 例曾被报为 `dead_file`（`panorama-collect-main.py.asset`）是**假阳**：路径正则的扩展名表缺 `asset`
时会把 `.py.asset` 截成 `.py`。修正扩展名表后 `dead_file` 归零，被点名条目 4 → 3，并由
`test_anchor_path_regex_keeps_assetized_files_intact` 钉住。

## tests —— 验证

- `uv run --with pyyaml --with pytest --with pytest-timeout --python 3.13 python -m pytest tests/unit/gac/test_check_debt_staleness.py -q` → **13 passed**。
- `python3 bin/gac/check-debt-staleness.py --self-test` → `SELF-TEST PASSED`（rc=0）。
- `python3 bin/gac/check-debt-staleness.py --json` → rc=0，输出含 anchor 段与 `measured` 字段。
- `python3 bin/gac/debt-integrity-check.py` → `✅ All 144 seed items exist on disk and every items/*.yaml is registered`（rc=0）。
- `uv run --with pyyaml python bin/plan/bet-ledger.py lint` → `OK -- 619 bets, 17 tracks, no errors`。
- **变异验证**（self-test 判别力）：匹配器恒真 / 路径锚点全判死 / 取消区分度门槛 —— 三种变异下
  `self_test` 均 rc=1（初版在「匹配器恒真」下 rc=0，因为死片段的标识符命中数为 0，匹配器未被调用；
  补 `ANCHOR-DRIFT-SNIPPET` 样例后钉住）。
- `make gac-local-gate` → **FAIL | 2 SOFT WARN**，两个失败项均为**预存**、与本 diff 无关：
  1. `check-governance-ratio` —— 直接从 `.omo/_delivery/agent-workflows/events.jsonl` 算，本 run 78/166 = 46.99%，
     **剔除本 run 后 78/165 = 47.27%**，仍 > 40% 上限。本 run 分类为 `flex`，边际上**改善**该比例。
     已在册：`OMO-DEBT-GATE-GOVERNANCE-RATIO-CI-HAS-NO-POPULATION-WAIVER-CANNOT-COINCIDE`。
  2. `check-evidence-freshness` —— `bin/gac/evidence-smoke.py` 返回部分报告且 `error: "import_failed"`
     （`ModuleNotFoundError: No module named 'fastmcp'`，本地 uv 环境缺 `fastmcp`/`pydantic`）。
     `evidence-smoke.py`、`check-evidence-freshness.py`、`projects/agora` 均不在本 diff 内。
     CI 侧 `.github/workflows/gac-gate.yml:365` 该步 `continue-on-error: true`，且 checkout 里缺
     `.omo/_delivery/evidence-smoke/*.json` 时直接跳过。
- 未使用 `--no-verify`，未绕过任何钩子。

## diff —— 内容等价

`git diff origin/main...0a0ea3c4c3b2e16d23e085f6b60b7ed739399453 --stat` 即 PR #5699 的 5 件文件（`+1259 / -10`）。
squash 未引入分支外内容（`git diff <branch-tip> 0a0ea3c4c3b2e16d23e085f6b60b7ed739399453` 仅含该 PR 的 5 件）。

## rollback —— 回滚

`git revert -n 0a0ea3c4c3b2e16d23e085f6b60b7ed739399453` 即完全回滚：新增的 anchor 段是**纯加法**（既有 `affected_roots` 信号的返回结构只做加法、
不改既有键），回滚不涉及任何数据迁移、状态面写入或机器级动作 —— 本 BET 全程未执行真实发布/迁移。
回滚后 `check-debt-staleness.py` 恢复为原单信号形态（`--self-test` 仍通过既有断言）。

## cleanup —— 清理与边界

- 未改动任何在册债条的 `lifecycle_state` / `gate_level` / `severity` / `weight` / `evidence_refs`；
  未改门禁阈值；未动治理占比判据面（`GOVERNANCE_CEILING` / `WARN_THRESHOLD` / `GOVERNANCE_*`）。
- 未动机器级状态（launchd / sudo tmutil 等），未执行真实发布或迁移。
- 未写 `.omo/_knowledge/pitfalls/**` 正文，未写 `docs/pitfalls.md`。
- 工具仍是 advisory、exit 0 —— 信号不是判决。

## 已知边界（如实入账）

1. **本层不判「债条是否成立」**。片段锚点只回答「引用的代码还在不在」。引用的代码仍在、但债条的**主张**
   已被推翻（缺陷已修），本层**看不见** —— 那要人读代码。本仓至少 4 条属此形状：
   `LEDGER-SAFE-INSERT-INDENT-BUG`、`OMO-DEBT-LEDGER-INSERT-SKIPS-ENUM-CHECKS`、
   `TESTS-NETWORK-BOUND-DETECTOR-SLOWS-SUITE`、`GAC-INGEST-LEGACY-REFS-NOT-FOLLOWED`。
   人工判读结论写在 `docs/reports/2026-11-29-debt-anchor-drift-audit.md`，**不进判据**。
2. **检索面是 HEAD 的已跟踪文件**（`git grep HEAD`）：未提交的工作树改动不在读数里。
   本仓是浅历史 ⇒ `git log -S` 类历史取证不可靠，本设计不依赖它。
3. **片段候选集限于含该片段区分度标识符的行**：若真实存在的代码行不含该标识符，会漏判
   （记在案，不修 —— 修它要放弃区分度门槛，误报率更高）。
4. **原子序列比对容忍至多 2 个被跳过的原子**；更松会把手风琴式改写判成同一份代码，
   更紧会把 `gate_checks(strict=True)` 这类简写引用判成消失（实测 gap=1 即误判）。
5. **散文里的路径引用（无行号）本轮未判定**，共 267 条 —— 只判 `路径:行号` / `路径:起-止` 形态。
