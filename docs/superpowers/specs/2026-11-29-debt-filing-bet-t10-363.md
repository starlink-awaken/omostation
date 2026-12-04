---
schema: md/v1
schema_version: specification/v1
bet_id: BET-Y2Q4-T10-363
spec_version: 1.0.0
status: accepted
lifecycle: spec
owner: governance-team
last-reviewed: "2026-11-29"
accepted: "2026-11-29 Principal 会话「继续吧。按照最优方案执行」—— 实战债趁热立案"
title: 双债立案 —— worktree claim 子模块污染 + safe-insert 缩进错位
created: "2026-11-29"
---

# BET-Y2Q4-T10-363: 双债立案

## 背景与问题

T362 战役现形两个工具层缺陷 (evidence 在 BET-Y2Q4-T10-362 retro):
1. worktree claim 子模块 init 系统性污染 (三子模块 staged-D 批量假删除
   + clone 版本漂移 + 对象缺失, 修复全手工无自动收敛)。
2. ledger-safe-insert 骨架 3 空格缩进错位 (语法侥幸语义错位, lint 过
   但 complete 读不到轴; 骨架准入与终态校验间有契约缝隙)。

## 方案

两债条落 .omo/debt/items/ (WORKTREE-CLAIM-SUBMODULE-INIT-POLLUTION +
LEDGER-SAFE-INSERT-INDENT-BUG), 台账 T363 登记, 修复本体留后续 BET。

## 验收标准

1. 两债条 YAML 在档且解析通过, evidence_refs 指向真实文件。
2. 台账 T363 由 ledger-safe-insert 落位, meta == len(bets)。
3. debt-staleness / gac 检查对新债条零红。

## 非目标

- 不修 claim 脚本与 safe-insert 本体 (债条 decision_needed 留选型)。

## Decision Log

| # | 分叉 | 裁定 | 理由 |
|---|------|------|------|
| 1 | 立案时机 | 趁热 (隔夜) | evidence 在 retro 新鲜; 隔夜细节失真 |
| 2 | 修不修本体 | 不修, 只立案 | 修复需选型 (decision_needed); 本 BET 面是登记面 |
