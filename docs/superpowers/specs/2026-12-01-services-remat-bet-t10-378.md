---
schema: md/v1
schema_version: specification/v1
bet_id: BET-Y2Q4-T10-378
spec_version: 1.0.0
status: accepted
lifecycle: spec
owner: governance-team
last-reviewed: "2026-12-01"
accepted: "2026-12-01 Principal 会话「继续进一步迭代优化，并提交吧」—— 债条铁律第一步 (重物化)"
title: services↔launchd 全景对账重物化 —— E2/E4/E5 现势清单 + 口径方法论
created: "2026-12-01"
---

# BET-Y2Q4-T10-378: services 对账重物化

## 背景与问题

债 SERVICES-REALITY-PANORAMIC-RECON-E2E4E5 铁律: 修复前必须重新物化
清单 (立案计数已过时)。

## 方案

launchctl 全量 label × services.yaml 78 条 launchd 声明, 治理域
前缀集 (声明面反推) 过滤, 三向差集 + E5 定性样例。产出报告
docs/reports/2026-12-01-services-reality-rematerialized.md。

## 验收标准

1. 报告在档, 含 12-01 现势三类计数与成员、口径方法论、复现命令。
2. 债条 history 记录重物化计数 (不沿用旧数)。
3. E4 schema 缺口结论明确 (分区字段不存在, 修复需裁定)。

## 非目标

- 不修 E2/E5 任何一条 (留后续满上下文 BET 按分档执行)。
- 不设计 E4 schema (裁定面)。

## Decision Log

| # | 分叉 | 裁定 | 理由 |
|---|------|------|------|
| 1 | 物化 vs 直修 | 先物化 | 债条铁律; 修本体需逐条实测+裁定 |
| 2 | 治理域判据 | 声明面前缀反推 | 窄 grep 会漏域 (16 条假 E5 实测) |
