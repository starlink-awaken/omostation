---
schema: md/v1
status: active
lifecycle: history
type: report
owner: governance-agent
created: 2026-11-29
last-reviewed: 2026-11-29
bet_id: BET-Y2Q4-T10-371
---

# 债条锚点回放审计 · 2026-11-29

**结论一句话**：新增的锚点回放信号在本仓 HEAD 上读出 46 条 identified 债条，其中 **3 条**有死锚点 ——
**1 条**主张已被推翻（缺陷构造已实现，债条仍挂 identified）、**1 条**主张仍然成立（不得闭）、
**1 条**主张仍成立但**证据引用已失效**（行号越界，债条需重新指位，不是闭）。**本清单不构成闭包授权。**

台账：`docs/plans/3y-bet-ledger.yaml` `BET-Y2Q4-T10-371`
判据实现：`bin/gac/check-debt-staleness.py`（anchor 段）
判据设计：`docs/superpowers/specs/2026-11-29-debt-anchor-drift-signal.md`

## 一、读数（可复现）

```bash
python3 bin/gac/check-debt-staleness.py            # 人读
python3 bin/gac/check-debt-staleness.py --json     # 机器读
python3 bin/gac/check-debt-staleness.py --self-test # 判据自证
```

| 指标 | 值 |
|---|---|
| identified 条目 | 46 |
| 有死锚点 / 无死锚点 | **3** / 43 |
| 路径锚点 | ok=177、dead_file=0、dead_line=1、ambiguous=0 |
| 代码片段 | 共 32，仍在仓内 30，已查无此物 2（symbol_gone=0、form_drift=2） |
| 片段被拒 | 815（理由分布见读数输出） |
| 散文里无行号的路径引用（未判定） | 267 |
| 运行时长 | 约 5.7s |

与既有 `affected_roots` 信号的对比：后者在同样 46 条上点名 32 条（**无区分度** ——
文件被碰过不等于条目错了）；锚点回放点名 3 条，且每条都能指到具体位置。

## 二、3 条候选逐条判读

判读纪律：**锚点消失 ≠ 债条失效**。判读分三问 —— 引用的代码还在吗？债条的主张还成立吗？
主张成立但引用失效的，是**重新指位**，不是闭。

### 候选 1 · `OMO-DEBT-RETRO-ATTRIBUTION-FILENAME-ONLY-NO-CROSSCHECK` —— 主张已不成立

| 项 | 内容 |
|---|---|
| 锚点 | `dead_snippet_form_drift`（弱信号）· description 里 `if retro_required and not retro_present: reasons.append('missing_retro')` |
| 判据命令 | `command grep -n "retro_attribution_mismatch" bin/plan/chain_bind.py` |
| 读数 | `bin/plan/chain_bind.py:133` 定义 `retro_attribution_mismatch()`；`:385` / `:426` 两处绑定路径已接入 |
| 判读 | 债条主张「chain 侧只核对 retro 文件存在，不读内容」已被 #5603 修掉 —— **交叉核对已实现**，主张不再成立 |
| 建议 | **可闭候选**（需 principal 授权；本轮未动 `lifecycle_state`） |

注意：片段层给的是**弱信号**（标识符 `missing_retro` 等仍在仓内），真正判「主张失效」靠的是读代码 ——
这正是本判据的能力边界（见第四节）。

### 候选 2 · `OMO-DEBT-WORKFLOW-CLOSEOUT-OK-FIELD-TAUTOLOGY` —— 主张仍成立，证据引用失效

| 项 | 内容 |
|---|---|
| 锚点 | `dead_line` · evidence_refs 里 `projects/omo/src/omo/cli.py:516` |
| 判据命令 | `git -C projects/omo show HEAD:src/omo/cli.py \| wc -l`；`git -C projects/omo grep -n '"ok": status == "ok"' -- src/omo/workflow/lifecycle.py` |
| 读数 | `src/omo/cli.py` 现为 **502 行** ⇒ 第 516 行越界；closeout CLI 已从 `cli.py` 抽到 `src/omo/workflow/cli.py`（`:517` 分支、`:535` 仍是 `return 0 if report["ok"] else 1`）；而 `lifecycle.py:1715` 与 `:1739` **仍是** `"ok": status == "ok"` —— 债条引的那两行原样还在 |
| 判读 | **主张仍然成立**（ok 字段仍是输入 status 的恒等式）。失效的只是**两处 cli.py 行号引用** —— 文件被重构（子命令抽成 `cli_*` 模块）后行号不再指向 closeout 分支 |
| 建议 | **不闭**。需要把 `evidence_refs` 里 `projects/omo/src/omo/cli.py:516` / `:535` 重新指到 `projects/omo/src/omo/workflow/cli.py:517` / `:535` |

### 候选 3 · `PANORAMA-LAUNCHD-FACET-SCHEMA-MISMATCH` —— 主张仍成立

| 项 | 内容 |
|---|---|
| 锚点 | `dead_snippet_form_drift`（弱信号）· description 里 `if value.get("schema") != "launchd-health-observation/v1": return None` |
| 判据命令 | `git grep -n "launchd-health-projection" -- bin/panorama/`；`git grep -rn "launchd-health-observation" -- projects/ tests/` |
| 读数 | 生产端 `bin/panorama/panorama-collect.py:1940`、`:2017` 写 `"schema": "launchd-health-projection/v1"`；消费端契约要求 `launchd-health-observation/v1`（`tests/unit/gac/test_panorama_facet_consumer_contract.py:11`）⇒ 契约仍不一致，该 facet 仍被整块丢弃 |
| 判读 | **主张仍然成立**。引用的片段认不出来只是因为消费端代码已被重写（`if not isinstance(value, Mapping) or ...`），不代表契约对齐 |
| 建议 | **不闭**。契约修好前必须保持 `identified` |

## 三、被点名后又排除的 1 例（判据自身缺陷的修正记录）

首版实现把 `PANORAMA-DEBT-POPULATION-SOURCE-STALE` 报成 `dead_file`
（`bin/panorama/assets/host/panorama-collect-main.py` 不存在）。**这是判据缺陷不是债条缺陷** ——
仓内有 30 个 `<name>.py.asset` 资产化文件，扩展名正则把 `.py.asset` 截成 `.py`，
把**存在的文件**报成死锚点。修正：扩展名表加入 `asset`，该条随即回到 `ok`（dead_file 1 → 0）。

记录在此，是因为它正是「判据报警先看原始行」那条纪律的实例：报警本身要先证伪。

## 四、本判据的已知边界（不覆盖什么）

1. **只回答「引用的代码还在不在」，不回答「债条主张是否还成立」。**
   主张被推翻但引用代码仍在的债条，本层**看不见**。已知的 4 例（本轮人工判读，未被点名）：
   - `LEDGER-SAFE-INSERT-INDENT-BUG` —— 缺陷构造已改用 `format_entry_as_list_item()`，债条正文无片段锚点；
   - `OMO-DEBT-LEDGER-INSERT-SKIPS-ENUM-CHECKS` —— 引用 `COMPLETION_MATRIX_REQUIRED_STATUSES = {in_progress, review}`，
     仓内现为 `frozenset({"in_progress", "review"})` ⇒ **引用仍在**，但枚举核对已接上、主张已失效；
   - `TESTS-NETWORK-BOUND-DETECTOR-SLOWS-SUITE` —— 检测器已支持 `--no-fetch`，引用代码仍在；
   - `GAC-INGEST-LEGACY-REFS-NOT-FOLLOWED` —— 读数口径已改，引用代码仍在。
   ⇒ 这 4 条**仍然该闭**，但闭的理由来自读代码，不来自本工具。
2. **检索面是 HEAD 的已跟踪文件**（`git grep HEAD`）：未提交的工作树改动不在读数里。
3. **本仓是浅历史** ⇒ 本设计不做任何历史断言（不依赖 `git log -S`）。
4. **片段候选集限于含该片段区分度标识符的行**：真实存在的代码行若不含该标识符，会漏判（记录在案）。
5. **散文里无行号的路径引用 267 处未判定**（只计入覆盖面分母，不判死）—— 多数是示例名而非实现位置。

## 五、这份清单不构成闭包授权

- 本轮**未改任何在册债条的** `lifecycle_state` / `gate_level` / `severity` / `weight` / `evidence_refs`。
- 闭包是 principal 的权限。候选 1 需要 principal 显式授权后才可改状态；候选 2 / 3 明确**不该闭**。
- 本报告的读数是**信号**，不是判决：锚点消失只说明「引用的位置变了」，可能是重构，也可能是债条该改了。
