---
schema_version: specification/v1
spec_version: 1.0.0
title: 把「CI 接线语义 / 诚实闭环」这一组根仓判据接入 CI 白名单
bet_id: BET-Y2Q4-T10-379
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-01
---

# 规格 — CI 接线语义判据的 CI 可见性（BET-Y2Q4-T10-379）

## 背景

### 根仓 `tests/unit/**` 不在任何 CI 路径里 —— 只有显式白名单

本仓根仓的 `tests/unit/**` **不构成** CI 面：`ci-python-coverage.yml` 只跑
`projects/{omo,model-driven,l4-kernel,aetherforge,bus-foundation}`，其余 CI 面全部通过
`.github/workflows/governance-check.yml` 里的**逐文件显式白名单**接入（**交付前** 106 条
`python3 -m pytest ...`），另有 4 个文件分别被 `hook-regression.yml` /
`integration.yml` / `worktree-hygiene.yml` 以路径触发器引用。

实测盘点（2026-12-01，**交付前基线** `main@0ac652670`，根仓 `tests/unit/`）：

| 项 | 数量 |
|---|---|
| `tests/unit/**/test_*.py` 总数 | **274** |
| 被任一 CI 路径引用 | 131 |
| **未被任何 CI 路径引用** | **143** |

> 上表是**交付前基线读数**，本 BET 落地后的读数见文末「交付后实测」。

「未被任何 CI 路径引用」的判据 = 在 `.github/workflows/*.yml` 全文里搜不到该文件路径。
这 143 个文件里有相当一部分是**该跑在 CI 里却只在本地跑**的判据。

### 号段说明

本 BET 原拟 `BET-Y2Q4-T10-378`；该号于 2026-12-01 已被并行 run 占用
（objective: services↔launchd 全景对账重物化），故本 BET 改号为 `BET-Y2Q4-T10-379`。

### 但本轮只做「元规则那一组」

143 个孤儿里有一类特殊：**它们守的正是「声明 vs 执行」「测没测成」这类元规则** ——
即本仓反复吃亏的那几族：

| 族 | 守什么 | 文件 |
|---|---|---|
| CI 接线语义 | 登记面（`ci-surfaces.yaml`）里声明的 workflow 与实际执行面是否一致；「wired 计数偏低」是否被说明；「未接线」是否点名 | `test_ci_surfaces_check_tool_scope.py`、`test_ci_surfaces_false_wiring_invocation.py`、`test_ci_surfaces_wired_count_note.py`、`test_ci_surfaces_wired_semantics.py` |
| 断口与跳过 | 门禁「坏了/不可用」时是否被静默 skip 掉 | `test_gate_broken_skip_report.py` |
| `not_measured` 诚实闭环 | 「没测成」必须显式报出，不得静默当绿 | `test_not_measured_reason_vocabulary.py`、`test_check_evidence_honest_closure_not_measured.py`、`test_check_severity_registry_not_measured.py`、`test_check_work_landed_not_measured.py`、`test_gac_local_gate_not_measured.py`、`test_dependency_baseline_not_measured.py`、`test_doc_link_check_not_measured.py` |

**元规则从不被 CI 跑** ⇒ 这些判据本身只在本机存在一次运行，PR 上看不出回归。
本轮把这 12 个文件接入 CI 白名单。

### 为什么不是一次性接入 132 个

143 个里混着三类不可接入或需另行设计的文件：
① **断言宿主运行态**的（如 `test_scheduler_compile_launchd_plane.py` 读
`~/Library/LaunchAgents`；CI 是 ubuntu-latest，该目录根本不存在 ⇒ 接入即红）；
② **需要 macOS 工具链**的（`launchctl` / `plistlib` / `tmutil`）；
③ **长耗时**的（整仓级扫描）。

一次性接入会把 CI 变成「大部分红、且红的原因与 PR 无关」。本轮把「元规则这一组」
（全部 hermetic、纯文本/纯仓库读数、合计 46 例）先接进来，其余 131 个按族逐批评估，
不在本轮判据面内。

## 硬不变量

1. **判据不被任何 CI 路径跑 = 不存在。** 本轮交付的这 12 个文件，每个都必须出现在
   `.github/workflows/governance-check.yml` 的显式白名单里。
2. **「接线」这件事本身也要被钉住。** 新增一个判据文件，断言上述 12 个文件
   （含它自己）都出现在该 workflow 文本里 —— 否则「接入了」只是一句口头声明，
   下一次有人删掉某一行 step，无人察觉。
3. **不动判据逻辑。** 本轮只做**接线**（workflow 文本），不改任何被接线的判据文件内容、
   不断言任何具体计数、不改 `bin/gac/check-ci-surfaces.py` 的口径。

## 设计

### 接线形态

沿用该 workflow 既有形态：**一个文件一个 step**，每步带
`- name: <语义> gate` + 一行注释（钉什么 + 实测 pass 数）+ `run: python3 -m pytest <path> -q`。
不合并成一条多路径命令 —— 该 workflow 现有 106 条全部是单文件形态，混用会让
「某个判据是否在 CI 里」难以逐条审阅。

### 接线自证（新增判据）

新增 `tests/unit/gac/test_ci_surface_judges_wired.py`：逐条断言 13 个路径
（12 个既有 + 它自己）都出现在 `.github/workflows/governance-check.yml` 文本中。
它与被钉的 12 个一起接入 CI —— 同一个 step 集合既**跑**判据，又**钉住接线**。

### 不改注册表

`.omo/_truth/registry/ci-surfaces.yaml` 登记的是 `bin/**` 工具面，不是测试文件；
本轮不新增工具面 ⇒ 注册表不动。（`ci-surfaces.yaml` 的既有内容会因本 workflow
新增 step 而被 `check-ci-surfaces.py` 重新扫一遍，属既有判据的自证行为，不是本轮改动。）

## 明确不做

- **不做交付前基线那 143 个孤儿的一次性接入。** 宿主态断言、macOS 专属、长耗时三类不在本轮判据面内。
- **不改任何被接线判据文件的内容。** 本轮是接线，不是修判据。
- **不改 `bin/gac/check-ci-surfaces.py` 的口径**，不改 `ci-surfaces.yaml` 的任何条目。
- **不改门禁阈值**（`GOVERNANCE_CEILING` / `WARN_THRESHOLD` / `GOVERNANCE_*`）。
- **不动机器级 launchd / crontab，不执行任何真实发布或真实迁移。**

## 验收

1. 12 个既有判据文件 + 1 个新接线判据文件，在干净检出里全部通过
   （实测：12 个既有文件合计 46 例通过；新判据 1 例通过）。
2. `.github/workflows/governance-check.yml` 出现 13 条新的 pytest step，路径逐条可核。
3. **变异验证**：从 workflow 文本里删掉其中任一 step 的 pytest 路径 ⇒
   新判据 `test_ci_surface_judges_wired.py` 必须变红；复原 ⇒ 转绿。
4. `bin/gac/check-ci-surfaces.py` 在改动后无新增红（登记面口径未被本轮改动影响）。
5. `make gac-local-gate` 无新增红（预存失败另记）。
6. CI 上 PR 的 `gac-gate` / `governance-verify` 等 job 全绿。

## 交付后实测

合并 commit：`9cfef2969b3070e7131f7d41098b3b9772881b7d`（PR #5721 squash）。
基线 `main@0ac652670` → 交付后 `main@9cfef2969`，同一测量口径（文件路径出现在
`.github/workflows/*.yml` 全文即算「被引用」）：

| 项 | 交付前基线 | 交付后 |
|---|---|---|
| `tests/unit/**/test_*.py` 总数 | 274 | 275（+1 = 新增接线判据本身） |
| 被任一 CI 路径引用 | 131 | **144**（+13 = 12 个既有判据 + 新接线判据） |
| **未被任何 CI 路径引用** | 143 | **131**（−12） |
| `governance-check.yml` 可执行 pytest step 数 | 106 | **119**（+13） |

**仍未接入的 131 个孤儿**：宿主态断言、macOS 工具链、长耗时三类未在本轮判据面内，
按族逐批评估（见「明确不做」）。

## 规格修订记录

| 日期 | 修订 | 原因 |
|---|---|---|
| 2026-12-01 | 交付后读数补入「交付后实测」；基线数字显式标注为 `main@0ac652670`；「现有 103 条」订正为 **106 条** | 原文「当前 106 条」在本 BET 落地后即失效；「103 条」与同文「106 条」自相矛盾，且与实测（106 条可执行 pytest step）不符。修订后台账 `accepted_specifications.content_digest` 已同步指向修订后字节的 sha256。 |
