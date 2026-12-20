---
schema: md/v1
schema_version: specification/v1
bet_id: BET-Y2Q4-T10-362
spec_version: 1.0.0
status: accepted
lifecycle: spec
owner: governance-team
last-reviewed: 2026-11-27
accepted: "2026-11-27 Principal 会话「继续吧」—— T361 CI 三红复盘发现的登记面绕门坑, 当日立条"
title: BET 登记面必须走 ledger-safe-insert —— 手插三红实证立条
created: 2026-11-27
---

# BET-Y2Q4-T10-362: 登记面走命令 —— ledger-safe-insert 立条

## 背景与问题

T361 手动锚点 Edit 登记 BET 条目, CI bet-done-transition 三红:
META_TOTAL_BETS_DRIFT (declared=610 actual=611, GAT-006 禁手改 meta) +
T360/T361 缺 done_when 判据。复盘发现官方工具
`bin/gac/ledger-safe-insert.py` 一直存在 (docstring 明写「解决手工插入
三类事故: 插入点错位 / schema 违规 / id 冲突」, meta.total_bets 由插入后
len(bets) 绝对派生, 禁 old+1)。手插 = 绕过官方命令的裸声明操作。

## 方案

1. 本 BET 条目自身用 ledger-safe-insert 插入 (立条即实测)。
2. pitfalls.md 立条「BET 登记面走命令不走手」+ AGENTS §7 簇列短语。

## 验收标准

1. T362 条目在台账 (由 ledger-safe-insert 落位, meta 自动派生)。
2. 台账 YAML 解析通过, meta.total_bets == len(bets), lint 零 error。
3. pitfall 在档 (rg「ledger-safe-insert」命中)。

## 非目标

- 不改 ledger-safe-insert.py 本身 (纯立条, 工具行为不在本 BET 面)。

## Decision Log

| # | 分叉 | 裁定 | 理由 |
|---|------|------|------|
| 1 | 立条载体 | 独立小 BET | 每个新会话登记 BET 必撞; declare≠execute 家族新实例 |
| 2 | 自我践行方式 | 本条目用 safe-insert 落位 | 立条即实测, 双重验证 |
