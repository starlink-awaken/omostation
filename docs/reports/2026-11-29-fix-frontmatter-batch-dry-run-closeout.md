---
schema: md/v1
status: active
lifecycle: history
owner: governance-agent
last-reviewed: 2026-11-29
type: report
bet_id: BET-Y2Q4-T10-372
title: BET-Y2Q4-T10-372 closeout —— fix-frontmatter --batch 的「只报告不写入」契约
---

# BET-Y2Q4-T10-372 收口收据

工程腿 = PR #5701 squash `d791cb0ea24fed2270977e7fd235cdaeccd8a622`（4 件：
`bin/gac/fix-frontmatter.py`、`tests/unit/gac/test_fix_frontmatter_batch_dryrun.py`、
`docs/superpowers/specs/2026-11-29-fix-frontmatter-batch-dry-run.md`、`docs/plans/3y-bet-ledger.yaml`）。
本文件是 completion-evidence-matrix/v1 的 diff / rollback / tests / fresh_receipt / live_canary / cleanup 六项载体。

**缺陷本体**：`bin/gac/fix-frontmatter.py` 的模块 docstring 第 4 条护栏写的是
「`--dry-run` 模式: 只报告不写入」。单文件模式兑现了，`--batch` 模式从不读 `args.dry_run` ——
`main()` 的 `--batch` 分支没把 `args.dry_run` 透传给 `_batch_fix()`，
而 `_batch_fix()` 调的 `_resolve_conflicts()` / `_fix_frontmatter_fields()` 连 `dry_run` 形参都没有，
内部直接 `path.write_text()`。这是「判据自身在撒谎」族缺陷：输出形态宣称未发生的事，实际发生了。

## 交付面

| 件 | 内容 |
|---|---|
| `bin/gac/fix-frontmatter.py` | `_resolve_conflicts(path, dry_run=False)` / `_fix_frontmatter_fields(path, dry_run=False)` / `_batch_fix(root, dry_run=False)` 三层新增 `dry_run` 形参并一路透传到写盘点之前（4 + 2 处写盘点被 `if not dry_run:` 短路）；`main()` 的 `--batch` 分支改读 `args.dry_run`；干跑输出加 `DRY-RUN ` 前缀 |
| `tests/unit/gac/test_fix_frontmatter_batch_dryrun.py` | 5 个用例（新增）：干跑后树逐字节不变 / 干跑仍报非零计数 / 干跑与实跑计数同形 / 去掉 `--dry-run` 必须真落盘（反向面）/ 单文件模式 dry-run 不写（回归护栏）。一律起子进程跑真实 CLI |
| `docs/superpowers/specs/2026-11-29-fix-frontmatter-batch-dry-run.md` | 规范（`sha256:c459875b64bbbb12299e851555383bdf75f3f3fc8ab79df4ce320edcf9395251`） |
| `docs/plans/3y-bet-ledger.yaml` | `BET-Y2Q4-T10-372` 条目（spec 绑定 + done_when 8 条 + verify 4 条 + 非目标 4 条 + completion_evidence 三轴）；`meta.total_bets` 619 → 620 |

## live_canary —— 真机读数（A/B 对照）

在同一棵构造树上跑**两个版本的同一份 CLI**，夹具含：已合规文件、缺 closing `---` 的前置 frontmatter、
带 git 冲突标记的 `.md`、带冲突标记的 `.jsonl`、状态需映射的 `plans/` 条目。

| 版本 | 退出码 | stdout | 干跑后被改动的文件 |
|---|---|---|---|
| BEFORE（`04cb38bc3d`） | 0 | `Batch fix: 3 conflict-marked, 3 field-updated files` | **4 个**（`decision-c.md` / `plan-a.md` / `feed.jsonl` / `retro-b.md`） |
| AFTER（`d791cb0ea`） | 0 | `DRY-RUN Batch fix: 3 conflict-marked, 3 field-updated files` | **0 个** |

BEFORE 那 4 个文件是被一次「干跑」改掉的 —— 输出读数与磁盘事实脱钩。
AFTER 的输出多一个 `DRY-RUN ` 前缀（可与实跑形态区分），且树逐字节不变。
计数在两版之间同形（3 / 3），说明**修复没有靠少算改动来假装没改**。

## tests —— 验证

- `uv run --with pyyaml --with pytest --with pytest-timeout --python 3.13 python -m pytest tests/unit/gac/test_fix_frontmatter_batch_dryrun.py -q` → **5 passed**。
- 回归：`uv run --with pyyaml --with pytest --with pytest-timeout --with pydantic --python 3.13 python -m pytest tests/unit/gac/ tests/bin/test_auto_fix_loop_b11.py -q` → **866 passed, 63 skipped**（63 skipped 为既有条件跳过，非本轮引入）。
  其中 `tests/bin/test_auto_fix_loop_b11.py` 真实调用 `fix-frontmatter.py --batch .`，是写盘路径未被破坏的证据。
- **变异验证**（判别力自证）：两个变异体各自都必须把用例打红。

  | 变异体 | 实测 | 抓住它的用例 |
  |---|---|---|
  | ① `main()` 的 `dry_run=args.dry_run` 被删（回到缺陷态） | **1 failed / 4 passed** ✅ 红 | `test_batch_dry_run_leaves_tree_byte_identical` |
  | ② `_batch_fix()` 内部不透传（接线对、传播断） | **1 failed / 4 passed** ✅ 红 | 同上 |

  变异后源码已还原并复跑通过（`git diff HEAD -- bin/gac/fix-frontmatter.py` 为空，5 passed）。

  **一处必须入账的实测偏差**：本轮最初记录的读数是「2 failed / 3 passed」，
  在合并态上复跑得到的是「1 failed / 4 passed」。差异有确切来源，不是测量噪声：
  `test_batch_dry_run_still_reports_counts` 断言的是输出里的 `DRY-RUN ` 前缀，
  而前缀由 `main()` 里 `prefix = "DRY-RUN " if args.dry_run else ""` **独立派生** ——
  变异删掉的是「把 `args.dry_run` 透传给 `_batch_fix`」，没删前缀逻辑，
  所以前缀照样出现、输出照样宣称「这是干跑」、树照样被写。
  结论收窄到真实强度：**前缀断言对接线变异没有鉴别力**；
  真正把两个变异体都打红的是「干跑后树逐字节不变」这一条不变式。

## diff —— 内容等价

- `git diff 04cb38bc3d76dbb7f4aba5ed839078f635b64b5e d791cb0ea24fed2270977e7fd235cdaeccd8a622 --stat` → 4 件，`+434 / -17`。
- `git diff 9cf7f1869aa0fa7c172c2ec6ccf4abb13e1e47b4 d791cb0ea24fed2270977e7fd235cdaeccd8a622` → **空**，即 squash 未引入分支外内容。
- PR #5701 的 base = `04cb38bc3d` = 合入前的 `origin/main`，**base 无漂移**（合入前后 `git ls-remote origin refs/heads/main` 均为 `04cb38bc3d`）。

## CI —— 远端读数

PR #5701 的 19 个 check **全部通过**（3 个 skipping）：
`gac-gate` 2m34s、`governance-verify` 4m57s、`interface-check` 4m7s、`integration (3.13)` 2m47s、
`evidence-gate` 35s、`ai-review` 18s、`omo governance audit` 26s、`meta-doctor` 14s、
`bet-done-transition` 41s、`debt-audit` 12s、`doc-index` 9s、`documents-changes` 13s、
`phase-gate` 17s、`guard` 15s、`check` 10s。

**一处必须入账的 CI 可见性缺口**：CI 侧 `check-governance-ratio` 的绿**不代表治理占比达标**。
该判据从 `.omo/_delivery/agent-workflows/events.jsonl`（gitignore 面）读 30 天窗口账本，
CI 的干净检出里没有这份文件 ⇒ 判据自报 `measured=false / reason=no_ledger` ⇒ **空绿 PASS**。
本地是同一份判据的**真实读数**（见下）。

## 本地门禁 —— 唯一阻断项为预存

`make gac-local-gate` → **FAIL | 1 SOFT WARN**。逐项分诊后**唯一**的阻断项是 `check-governance-ratio`：

```
check-governance-ratio: FAIL (blocking)
  window=30d total=167 governance=78 collab=0 flex=89 ratio=46.7% ratio 46.7% > ceiling 40%
```

用判据自身的 `_classify()` / 事件账本重算（含/不含本 run）：

| 读数口径 | 分桶 | 比例 | 与 40% 上限的关系 |
|---|---|---|---|
| 含本 run `20261129T050514Z-bet-execution-7b85ffbb` | governance 78 / flex 89 / total 167 | **46.7066%** | 超限 |
| 剔除本 run | governance 78 / flex 88 / total 166 | **46.9880%** | 仍超限 |

- 本 run 的 `workflow_id=bet-execution` ∈ `FLEX_OVERRIDE_WORKFLOWS` ⇒ 分类为 `flex`，
  只进分母不进分子 ⇒ **本 run 边际上改善该比例**（46.99% → 46.71%），不是把它推高的。
- 该比例的分子分母全部来自 30 天窗口的 **workflow start 事件**，与本 PR 的 diff 内容**没有任何耦合**；
  本 PR 只动 `bin/` `docs/` `tests/` 三个面，不触 `GOVERNANCE_PATHS`（`.omo/` / `projects/ecos/` / `projects/omo/` / `projects/metaos/`）。
- 已在册债条：`OMO-DEBT-GATE-GOVERNANCE-RATIO-CI-HAS-NO-POPULATION-WAIVER-CANNOT-COINCIDE`、
  `OMO-DEBT-GOVERNANCE-RATIO-INFLOW-MISROUTED-TO-GOVERNANCE-WORKFLOW`。
- **未豁免、未自签**：`waiver_hits=[]`；本轮没有走 `SWARM_ESCAPE_ID` 逃生口，没有改 `GOVERNANCE_CEILING` /
  `WARN_THRESHOLD` / `GOVERNANCE_*` 任何一项。
- SOFT WARN 一条：`governance-semantic: agent-workflow-status: ['active_runs=1']`（本 run 自身活跃）+ `governance-evolution-packages: ['release_ready=false']`。

## rollback —— 回滚

`git revert -n d791cb0ea24fed2270977e7fd235cdaeccd8a622` 即完全回滚：改动是**纯代码层** ——
给三个函数加 `dry_run` 形参并在写盘点前短路，`main()` 多读一个 `args.dry_run`，输出多一个前缀。
不涉及任何数据迁移、状态面写入、schema 变更或机器级动作；本 BET 全程未执行真实发布/迁移。
回滚后工具恢复「缺陷态」（`--batch` 不再尊重 `--dry-run`）—— 即回到合入前的已知行为，
本仓该行为已由本次交付的 `docs/superpowers/specs/2026-11-29-fix-frontmatter-batch-dry-run.md` 留档。

## cleanup —— 清理与边界

- **未改退出码语义**（有可改项 exit 0 / 无可改项 exit 1）—— `auto-fix-loop` 依赖该契约。
- **未改 `--batch` 的扫描面**，未改 `auto-fix-loop.py` 的调用方式，未改单文件模式 `fix_file()` 的既有语义。
- 未闭任何在册债条，未改任何在册债条的 `lifecycle_state` / `gate_level` / `severity` / `weight` / `evidence_refs`；
  未动门禁阈值；未动治理占比判据面。
- 未动机器级状态（launchd / sudo tmutil 等），未执行真实发布或迁移。
- 未写 `.omo/_knowledge/pitfalls/**` 正文，未写 `docs/pitfalls.md`。
- 未使用 `--no-verify`，未绕过任何钩子（pre-push 的 `submodule-reachability` 实跑 155s 后放行）。

## 已知边界（如实入账）

1. **本轮修的是「接线 + 传播」，不是「防御式断言」**。工具内部仍依赖调用方传对 `dry_run`；
   若未来有人再加一条写盘路径而忘了透传，本轮的不变式不会自动覆盖它 ——
   不变式钉的是**CLI 入口这条路径**，不是「本文件里不存在任何无保护写盘点」这个全称命题。
   后者需要另一种判据（例如 AST 扫描「`write_text` 调用点是否都在 `if not dry_run` 之内」），本轮未做。
2. **前缀断言不是防写盘的闸**。它只保证「干跑的输出形态与实跑可区分」，
   对接线变异无鉴别力（见「tests」段的实测偏差）。真正的闸是逐字节不变式。
3. **`--batch` 的扫描面仍只覆盖 `.omo/_knowledge/` 下的 5 个子目录 + `.jsonl`**，
   本轮未扩面，也未改扫描规则。
4. **治理占比是预存超限**，本轮只做了「含/不含本 run」的双口径量化，没有解决它 ——
   解决它要动 30 天窗口的历史流入分类或阈值，那是 principal 的决策面，本轮不代为开面。
5. **CI 侧治理占比判据空绿**（见「CI」段），本轮未改该判据的可见性 ——
   改它会动 `bin/gac/check-governance-ratio.py` 的读数面，属于另一件事。
