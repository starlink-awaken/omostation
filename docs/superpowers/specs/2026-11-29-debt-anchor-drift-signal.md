---
schema: md/v1
schema_version: specification/v1
spec_version: 1.0.0
title: 债条锚点陈旧信号 —— 让「债条引用的代码位置已不存在」可被机械发现
bet_id: BET-Y2Q4-T10-371
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-11-29
accepted: "2026-11-29 自主立案（仓内读数自洽性，不含外部发布/迁移动作）"
---

# 债条锚点陈旧信号 —— 让「债条引用的代码位置已不存在」可被机械发现

台账：`docs/plans/3y-bet-ledger.yaml` `BET-Y2Q4-T10-371`

## 背景

`bin/gac/check-debt-staleness.py` 已有第一个陈旧信号：「`affected_roots` 自该条
`last_reviewed_at` 之后被 commit 碰过 ⇒ 可能陈旧」。它是**文件级**的粗信号 ——
一个文件被碰过不等于条目错了，所以它 advisory、exit 0。

缺的是第二个、**更精确**的信号：债条正文里通常精确引用了缺陷构造所在的
`路径:行号`，而**没有任何判据把这些锚点回到 main 去核对**。

### 2026-11-29 实测：至少 5 条在册债条的缺陷构造已在 main 修掉，条目仍挂 identified

| 债条 | 缺陷构造 | main 上的修复 | 条目现状 |
|---|---|---|---|
| `LEDGER-SAFE-INSERT-INDENT-BUG` | `ledger-safe-insert.py` 落位骨架 3 空格缩进 | #5600 起改用 `format_entry_as_list_item()` 经 PyYAML 渲染，缩进不再手写 | `identified` |
| `OMO-DEBT-LEDGER-INSERT-SKIPS-ENUM-CHECKS` | 插入器不查 `status_enum`/`tracks`/`windows`/必填字段 | #5600 在 `validate_entry` 里接上 `_ledger_contract().BET_REQUIRED_FIELDS` + 枚举核对 | `identified` |
| `OMO-DEBT-RETRO-ATTRIBUTION-FILENAME-ONLY-NO-CROSSCHECK` | chain 侧只核对 retro 文件存在，不读内容 | #5603 新增 `chain_bind.py::retro_attribution_mismatch()` 并接进两条绑定路径 | `identified` |
| `TESTS-NETWORK-BOUND-DETECTOR-SLOWS-SUITE` | `test_check_submodule_pointer_drift` 真跑 `git fetch` | 检测器支持 `--no-fetch`，用例已带 `--no-fetch` + `stdin=DEVNULL`，并有 `test_no_fetch_skips_the_network_probe` 钉住 | `identified` |
| `GAC-INGEST-LEGACY-REFS-NOT-FOLLOWED` | legacy-drift 探测读数全 0 | `probe_legacy_drift` 已显式区分 `tool_missing` 并把各计数置 `None`，打印「本项读数不可用, 不是「扫了 0 个」」 | `identified` |

危害与债条本身描述的债条文献滞后是同一族：**已经修好的东西仍挂在待办队列里**，
下一个 agent 会照着它重做一遍，或者把它当缺口继续上报。

## 判据设计（信号，不是判决）

在 `check-debt-staleness.py` 里增加第二个信号 **anchor drift**。锚点分**三层**，
各自独立取证、独立分级。

### 层一 · 路径锚点（`路径:行号` 形态）

1. **锚点抽取**：从 `evidence_refs` / `mitigation_refs` 与 `description` /
   `title` / `decision_needed` 里抽 `路径:行号` / `路径:起-止` 形态。
2. **路径解析**（多态，不得把「解析不出」写成「没有死锚点」）：
   - 仓内相对路径直配 → `ok`；
   - 否则按 basename 在 `git ls-files` 索引里做**唯一**后缀匹配 → `ok`；
   - 匹配到多个 → `ambiguous`、零个 → `dead_file`（不判死/判死按下一条）；
   - 仓外路径 → `external`（跳过）。
3. **死锚点判定**（已解析才判）：
   - 引用文件已不存在 → `dead_file`；
   - 引用行号超出该文件当前行数 → `dead_line`。

### 层二 · 代码片段锚点（债条正文里逐字引用的代码）

债条正文常把缺陷构造**逐字抄进反引号**。片段锚点要回答的是：
「这段代码在**实现面**里还认不出来了吗」。

1. **准入门槛**（片段形状必须先过关，否则逐字比对毫无意义）：
   - 长度 12–200、纯 ASCII；
   - 不以 `-` 开头（CLI 参数示例）、不含 `$(`/反引号（shell 展开）；
   - 不含占位符 `<...>` / `...`；
   - `=` 右侧是数字 → 实测读数（`behind_origin_main=25`），不是代码；
   - 不含文件路径 / glob / URL / shell 管道；
   - 不以行号或 shell 命令开头；
   - 不是数据字面量赋值（`lifecycle_state="proposed"` 是**字段取值**不是代码）；
   - 命中代码形状（关键字 / 调用 / 赋值 / 比较）；
   - **必须含至少一个高区分度标识符** —— 短名（`args`）与通用名（`is_file`）
     在任何仓里都搜得到，拿它当锚点会把「重排过的同一份代码」判成消失；
   - 台账/债条 ID（`OMO-DEBT-...`）不是代码符号，排除。
   每条被拒片段都记**理由码**，读数里打出理由分布 —— 被拒不是静默丢弃。
2. **原子序列比对**（不是逐字比对）：片段与候选行各自抽「原子序列」
   （标识符 + 字符串字面量内容，去引号去标点），片段序列按序出现在候选行里即命中，
   **允许跳过至多 2 个原子**（容忍 `item.get("evidence_refs")`、`frozenset({...})`
   这类包裹层，但不容忍隔着半行的同名词拼接）。
   逐字比对会把这些**同一份代码的改写**判成消失（实测 11 个误报里 5 个栽在这上面）。
3. **候选面**：只查**实现面**（`bin/` `src/` `projects/` `tests/` 等代码与配置），
   排除 `docs/` 与 `.omo/` 整棵树 —— 文档与状态面里的代码是**引用**不是实现，
   搜它们会让「片段还在」自证为真。
4. **分级**：
   - 片段仍认得出来 → 不报；
   - 认不出来，且其区分度标识符**在仓内已查无此物** → `dead_snippet_symbol_gone`
     （**强**：债条描述的那个符号整个没了）；
   - 认不出来，但标识符仍在仓内 → `dead_snippet_form_drift`（**弱**：整段写法变了，
     多为重构；读数里带该标识符的命中处数，供判断「概念是否还具体存在」）。

### 层三 · 区分度标识符锚点（层二的取证基础）

片段的区分度标识符按命中处数分层：稀有（个位数）说明概念还在某个具体位置；
高频（数十上百）说明只是同名符号普遍存在，不足以证明「概念还活着」。

### 汇总

逐条债条给出死锚点计数与明细；**无锚点可解析的条目不进「死锚点 0」的分子**
（`no_anchor` 分母显式打出）。

### 诚实性纪律（沿用本工具既有定位）

- git 不可读 / 索引取不到 ⇒ 报 `measured: false`，**不报「零死锚点」**；
- 判据是信号不是判决 ⇒ advisory、exit 0（与既有 `affected_roots` 信号同档）；
- 片段认不出来 ≠ 债条失效 ⇒ 读数末尾必须打出这句话；
- self-test 必须同时含**正例与反例**：有效锚点不得被点名（防「按构造就绿」），
  且反例必须覆盖**改名/改签名**（不是只测「文件没了」）；
- 锚点抽取的覆盖面要显式：读数里打出「有锚点的条目 / 无锚点的条目」两个分母。

### 2026-11-29 实测读数（本仓 HEAD）

| 指标 | 值 |
|---|---|
| identified 条目 | 46 |
| 有死锚点 / 无死锚点 | 3 / 43 |
| 路径锚点 | ok=177、dead_file=0、dead_line=1 |
| 代码片段 | 共 32，仍在仓内 30，已查无此物 2（symbol_gone=0、form_drift=2） |
| 片段被拒 | 815（理由分布见读数输出） |
| 散文里无行号的路径引用（未判定） | 267 |
| 运行时长 | 约 5.7s（批量探针：每仓一次 `git grep`，不是每片段一次） |

3 条候选与人工判读一致：1 条债条引用的**缺陷构造已被修掉**
（`OMO-DEBT-RETRO-ATTRIBUTION-FILENAME-ONLY-NO-CROSSCHECK`，交叉核对已接进
`bin/plan/chain_bind.py`）、2 条**仍然成立**（`OMO-DEBT-WORKFLOW-CLOSEOUT-OK-FIELD-TAUTOLOGY`
—— 主张仍成立，但两处 `cli.py` 行号引用因文件重构而失效；`PANORAMA-LAUNCHD-FACET-SCHEMA-MISMATCH`
—— 生产端 `launchd-health-projection/v1` 与消费端 `launchd-health-observation/v1` 仍不一致）。

> 路径锚点必须认识仓内的 `<name>.py.asset` 资产化文件（30 个）：扩展名表缺 `asset` 时
> 正则会把 `.py.asset` 截成 `.py` ⇒ 把**存在的文件**报成 `dead_file`（实测 1 例误报，
> 修正后 dead_file 归零）。

## 写面

- `bin/gac/check-debt-staleness.py`
- `tests/unit/gac/test_check_debt_staleness.py`
- `docs/superpowers/specs/2026-11-29-debt-anchor-drift-signal.md`
- `docs/plans/3y-bet-ledger.yaml`
- `docs/reports/2026-11-29-debt-anchor-drift-audit.md`
- `.omo/_knowledge/retros/BET-Y2Q4-T10-371.md`

## 非目标（硬边界）

- **不改任何在册债条的 `lifecycle_state` / `gate_level` / `severity` / `weight` /
  `evidence_refs`** —— 闭包是 principal 的权限，本轮只出「可闭候选 + 判据命令 + 读数」。
- **不判「债条是否成立」**：片段锚点只回答「引用的代码还在不在」。引用的代码仍在、
  但债条的**主张**已被推翻（缺陷已修），本层**看不见** —— 那要人读代码。本轮人工
  判读结论写在审计报告里，不进判据。
- 不动治理占比判据面（`GOVERNANCE_CEILING` / `WARN_THRESHOLD` / `GOVERNANCE_*`）。
- 不动门禁阈值；不改既有 `affected_roots` 信号的语义。
- 不动机器级状态，不执行真实发布/迁移。

## 已知边界（写明，避免读数被过度解读）

- 检索面是 **HEAD 的已跟踪文件**（`git grep HEAD`）：未提交的工作树改动不在读数里；
  本仓是浅历史 ⇒ `git log -S` 类历史取证不可靠，本设计不依赖它。
- 片段候选集限于**含该片段区分度标识符的行**：若真实存在的代码行不含该标识符，
  会漏判（记在案，不修 —— 修它要放弃区分度门槛，误报率更高）。
- 原子序列比对容忍至多 2 个被跳过的原子；更松会把手风琴式改写判成同一份代码，
  更紧会把 `gate_checks(strict=True)` 这类简写引用判成消失（实测 gap=1 即误判）。
- 本仓浅历史 + 子模块检出深浅不定 ⇒ 只做**可达性无关**的读数，不做历史断言。
