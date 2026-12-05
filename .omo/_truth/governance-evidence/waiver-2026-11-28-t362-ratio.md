---
schema: md/v1
status: active
lifecycle: history
owner: principal
created: 2026-11-28
last-reviewed: 2026-11-28
type: workflow-waiver
value_indicator_policy: false
granted_by: laowang (engineering-agent)
pr_numbers:
  - 5679
waiver_scope: PR #5679 single merge (T362 登记面立条 —— ledger-safe-insert 实测)
expires: 2027-05-28
---

# Waiver — T362 登记面立条 ratio 红 (PR #5679)

## 红源定性

1. **check-governance-ratio**: 本 PR 全部为治理文档交付 (pitfall 一则 +
   AGENTS §7 短语 + 台账 T362 + spec + retro), 无代码/测试面变更 ——
   与 T356~T361 同族 docs-only ratio 红。
2. **doc-governance (warning_budget_exceeded)**: waiver 老文档超 90d SLA
   超预算 —— 预存时间型红, 主仓 HEAD 同红, 非本 diff 引入。

## 证据

- 治理链: run 20261128T120945Z-bet-execution-6c2156d2, claim 4 路径全投影。
- safe-insert 实测: dry-run → 真插 → 613=613 派生一致。
- retro: .omo/_knowledge/retros/BET-Y2Q4-T10-362.md (含子模块 init 污染记录)。
