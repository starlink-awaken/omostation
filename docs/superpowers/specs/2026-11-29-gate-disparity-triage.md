---
schema: md/v1
schema_version: specification/v1
spec_version: 1.0.0
title: 门禁快照与物理实测的差异分诊器 —— 把 gate-reading-alignment/v1 的第二轨真正执行起来
bet_id: BET-Y2Q4-T10-373
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-11-29
accepted: "2026-11-29 自主立案（仓内只读诊断工具，不含外部发布/迁移动作）"
---

# 门禁快照与物理实测的差异分诊器

台账：`docs/plans/3y-bet-ledger.yaml` `BET-Y2Q4-T10-373`

## 背景

### 契约已经写好，第二轨从来没跑过

`bin/panorama/materialize-agent-brief.py:144-159` 在物化 agent-brief 时把健康读数
**显式拆成两轨**：

```python
health["snapshot"] = {
    "gates_total": health.get("gates_total"),
    "gates_pass": health.get("gates_pass"),
    "gates_failing": list(health.get("gates_failing") or []),
    "snapshot_at": generated_at,
}
health["reading_alignment"] = {
    "schema": "gate-reading-alignment/v1",
    "rule": "快照与物理实测双轨并列; 当快照滞后时以底层物理探针实测为准",
    "disparity_identified": bool(health.get("gates_failing")),
    "note": "Serena 仪表板快照包含历史定期读数；即时门禁状态由底层探针实时保障",
}
```

契约明确要求「以底层物理探针实测为准」，并在有失败集时置
`disparity_identified: true`。

**但这个第二轨没有任何执行面。** 仓内与它相关的只有三样：

| 位置 | 作用 | 缺什么 |
|------|------|--------|
| `bin/panorama/panorama-collect.py:866-870` `GATE_REVERIFY_SCRIPTS` | 门禁 id → 它自己的判据源脚本 | 只是映射表，不执行 |
| 同文件 `:873-881` `gate_reverify_hint()` | 在行动项文本里点名该跑哪个脚本 | 只输出**命令串**给人看 |
| 同文件 `:884-905` `failing_gates_recheck_detail()` | 把失败集渲染成行动项文案 | 只渲染文案 |

三样都停在「告诉人该跑什么」，**不跑、不判定、不留结构化结果**。

### 后果：三种性质完全不同的失败被压平成一行红字

2026-11-29 实测（物化 brief `health.snapshot.gates_failing = ["A4", "A6", "A9"]`，
`snapshot_at = 2026-11-29T05:25:00Z`）：

| 门禁 | 物理实测（2026-11-29 当日实测） | 真实性质 |
|------|-----------------------------------|---------|
| **A4** | `bin/gac/gate-health-check.py --json` → `A4 Scheduler ok=true` | **已自愈**（快照滞后，无事可做） |
| **A6** | `bin/gac/orca-r0-verify.py --json` → rc=1, `probes.passed=3`, `runtime_ready=false`；失败探针 detail = `runtime_unavailable: Could not read Orca runtime metadata ... Start the Orca app first.` | **真红**，且根因在宿主（Orca 应用未运行） |
| **A9** | `bin/panorama/panorama-collect.py --gates --json` → 抛 `RuntimeError: projection_code_root_not_current_main`（共享主树 HEAD ≠ origin/main 且工作树脏） | **既不能证真也不能证伪** —— 探针根本跑不成 |

快照把这三种压成同一行「Resolve failing gates: A4, A6, A9」。照单执行的人会：

- 对 **A4** 去做无效修复（它已经绿了）；
- 对 **A9** 去找「A9 坏了」的根因 —— 而 A9 的物理探针压根没跑起来，
  任何「A9 有问题」的结论都是无源之水（这正是本仓
  「陈旧检出会伪造结论」族）；
- 只有 **A6** 是真正该动的，且它的根因是宿主态而非仓库缺陷。

### 覆盖面缺口（仓内已自认）

`bin/panorama/panorama-collect.py:860-865` 的注释写得很直白：

> 准入类门禁的判定源不在 gate-health-check.py: 它只产 A1..A5 ...
> Brief 若只点名它, 复检既不能证真也不能证伪 —— 2026-11-23 实测 A7/RF0 的
> verifier 均 ok:true, 却因采集整轮抛 projection_code_root_not_current_main
> 而回落成 NOT_ADMITTED 发布为红。

`bin/gac/gate-health-check.py` 覆盖 A1..A5 与两个 A1.3，A6/A7/A8/A9/RF0/RC-DL
这 6 个门禁**没有机械复检路径**。agent-brief 的失败集一旦落在这 6 个里，
行动项文案只能给出「跑某个命令」，没有任何工具把结果收回来。

## 判据设计

### 交付物

新增只读诊断工具 `bin/gac/gate-disparity-triage.py`：

1. 读 agent-brief 物化快照的失败集（`health.snapshot.gates_failing`，
   兼容 `health.gates_failing`）。
2. 对每个失败门禁，按**它自己的判据源**做物理实测：
   - A1..A5 → `bin/gac/gate-health-check.py --json`（一次调用，按门禁 id 映射）
   - A6 / A7 / RF0 / RC-DL → 各自 verifier `--json`
     （A6/A7/RF0 复用 `GATE_REVERIFY_SCRIPTS` 的映射，RC-DL 用
     `bin/gac/reference-cell-dl-verify.py`）
   - A8 / A9 → `bin/panorama/panorama-collect.py --gates --json`
3. 输出**每个门禁的分类 + 证据**，并给出一句人读结论。

### 分类词表

| 分类 | 含义 | 是否绿 |
|------|------|--------|
| `self_healed` | 快照判红，物理实测 PASS —— 快照滞后，无事可做 | 是 |
| `real_failing` | 物理实测**跑成了**且判红 —— 真问题，需要修 | 否 |
| `probe_unavailable` | 探针本体缺失 / 超时 / 输出不可解析 —— 测量没做成 | **否** |
| `precondition_blocked` | 探针跑起来了但按契约**拒绝执行**（具名前置条件，如 `projection_code_root_not_current_main` / `projection_code_root_dirty` / `projection_dashboard_identity_unbound`）—— 测量没做成 | **否** |

### 硬不变量

> **探针没跑成 ≠ 绿。**

只有底层探针**真的产出了读数**才可能判 PASS。以下三种情况一律不是绿：

1. 探针脚本不存在；
2. 探针超时 / 崩了 / 输出不可解析；
3. 探针按契约前置条件拒绝执行。

另外，`DEFERRED`（宿主过载，采集器**有意跳过**）按仓内既有语义
（`DEFERRED_REASON`：「a deferral is never reported as a source failure」）
归入 `probe_unavailable`，不冒充真红，也不冒充绿。

### 明确不做

- **不改任何门禁的判定阈值**：本工具不判红也不判绿，只**复检并归因**。
- **不把本工具接成阻断门禁**：退出码默认恒 0（advisory）；是否升阻断属
  registry 裁决（沿用 `ci-surfaces` 的 `gate:` 标注表达，不靠退出码隐式承载）。
- **不改 `gate-health-check.py` / 各 verifier 的行为**：本轮只消费它们的读数。
- **不改 `materialize-agent-brief.py` 的物化内容**：契约文本不动，只在物化块里
  加一行「第二轨的执行入口」，让契约可被发现。
- **不写 brief / 不改 brief**：只读。
- **不动机器级 launchd / crontab，不执行真实发布或迁移。**

## 验收方式

### 用例必须走真实 CLI

用例要**起子进程跑 `bin/gac/gate-disparity-triage.py`**，而不是在测试里 import
函数体直接调。

理由与本仓既有教训同形（`tests/unit/test_gac_guard_submodules.py` 曾从生产脚本
抽函数体直接调，派发层 CLI 入口被替换掉时用例全程绿 —— **测试绕过接线就钉不住
接线**）。本工具的缺陷风险恰恰在接线层：门禁 id → 判据源 → 读数 → 分类的映射，
若在测试里直接调分类函数，映射接错了也照样绿。

测试用**构造的假 code root**（tmp 目录下放会输出罐头 JSON 的假探针脚本）
喂给工具的 `--code-root`，这样既走真实 CLI 与真实 subprocess 接线，
又不依赖宿主态的 A4/A6/A9 真实读数。

### 必须钉住的面

1. 探针输出 `ok:true` → `measured_verdict=PASS` / `class=self_healed`；
2. 探针输出 `ok:false` → `measured_verdict=FAIL` / `class=real_failing`；
3. 探针脚本不存在 → `measured_verdict=UNMEASURED` / `class=probe_unavailable`，
   **且 `measured_verdict` 绝不为 PASS**；
4. 探针输出不可解析 → 同上；
5. 探针抛具名 `RuntimeError` → `measured_verdict=UNMEASURED` /
   `class=precondition_blocked`，且 `blocker` 记下前置条件名；
6. 探针 `DEFERRED` → `class=probe_unavailable`；
7. 探针表与 `panorama-collect.py` 的 `GATE_REVERIFY_SCRIPTS` **逐字镜像**
   （仓内既有「由一条逐字镜像测试钉住」惯例）—— 防止两处映射漂移；
8. 判据表里的每个脚本路径在仓内真实存在（防拼写漂移 / 死路径）；
9. brief 缺失 / 不可解析 → 工具**明确报错**，不静默输出「无失败门禁」。

### 变异验证

把「探针没跑成 ≠ 绿」这条守卫去掉（让 UNMEASURED 也映射成 `self_healed`），
用例必须变红。只有「缺陷态会红、修复态会绿」的用例才叫钉住了缺陷。

## 验收条款

见台账 `BET-Y2Q4-T10-373` 的 `done_when`。
