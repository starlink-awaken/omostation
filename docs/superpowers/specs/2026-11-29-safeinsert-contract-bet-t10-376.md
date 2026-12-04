---
schema: md/v1
schema_version: specification/v1
bet_id: BET-Y2Q4-T10-376
spec_version: 1.0.0
status: accepted
lifecycle: spec
owner: governance-team
last-reviewed: "2026-11-29"
accepted: "2026-11-29 Principal 会话「继续吧，全力推进」—— 债 2 复核后的真缝修复"
title: safe-insert 准入-终态契约对齐 —— 轴 evidence 键准入即校验
created: "2026-11-29"
---

# BET-Y2Q4-T10-376: safe-insert 契约对齐

## 背景与问题

LEDGER-SAFE-INSERT-INDENT-BUG 债复核后再收窄: dump 渲染 (f0a798243 起)
天然归一缩进, 「entry 缩进无归一」定性不成立。真缝 = validate_entry 只查
「axes must be exactly」不查各轴 evidence 键形态 —— T362 实证: value 轴
只有 policy: false 的骨架过准入, complete 时炸 COMPLETION_AXIS_EVIDENCE。

## 方案

validate_entry 复刻 bet-ledger.py complete 的 COMPLETION_AXIS_EVIDENCE
最小集: 三轴各需 evidence 为 mapping (骨架写 `evidence: {}`)。
测试加 T362 实证形态 case (value 缺 evidence 键 → dry-run 红)。

## 验收标准

1. tests/unit/gac/test_ledger_safe_insert*.py 全绿 (含新 case)。
2. 修复前红复现: value 缺 evidence 键在 dry-run 被拦且台账无副作用。
3. 债条 LEDGER-SAFE-INSERT-INDENT-BUG history 记录修复, 缩进之谜留档。

## 非目标

- 不动 3 空格之谜 (bets_item_indent edge case 未复现, 留债条疑点)。

## Decision Log

| # | 分叉 | 裁定 | 理由 |
|---|------|------|------|
| 1 | 校验复用方式 | 同源复刻最小集 | import bet-ledger 私有函数风险大; 三行复刻 + 注释指源 |
