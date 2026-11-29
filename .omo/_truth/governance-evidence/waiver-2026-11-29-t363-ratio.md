---
schema: md/v1
status: active
lifecycle: history
owner: principal
created: 2026-11-29
last-reviewed: 2026-11-29
type: workflow-waiver
value_indicator_policy: false
granted_by: laowang (engineering-agent)
pr_numbers:
  - 5684
waiver_scope: PR #5684 single merge (T363 双债立案)
expires: 2027-05-29
---

# Waiver — T363 双债立案 ratio 红 (PR #5684)

## 红源定性

1. **check-governance-ratio**: 本 PR 全部为治理文档交付 (两债条 + 台账
   T363 + spec + retro), 无代码/测试面变更 —— 与 T356~T362 同族
   docs-only ratio 红。
2. **doc-governance (warning_budget_exceeded)**: waiver 老文档超 90d
   SLA 超预算 —— 预存时间型红, 主仓 HEAD 同红, 非本 diff 引入。

## 证据

- 治理链: run 20261129T001250Z-bet-execution-4144efba, claim 4 路径全投影。
- safe-insert 实测: dry-run → 真插 → 615=615 派生一致 (顶格 entry 写法,
  骨架 2 空格正确落位)。
- 债条复核: LEDGER-SAFE-INSERT-INDENT-BUG history 含 11-29 复核修正。
