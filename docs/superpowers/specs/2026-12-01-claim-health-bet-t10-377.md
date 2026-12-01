---
schema: md/v1
schema_version: specification/v1
bet_id: BET-Y2Q4-T10-377
spec_version: 1.0.0
status: accepted
lifecycle: spec
owner: governance-team
last-reviewed: "2026-12-01"
accepted: "2026-12-01 Principal 会话「go」—— 债 1 修复 (decision_needed 选 A: 健康自检)"
title: claim 子模块健康自检 —— 污染指纹自动恢复 + 非指纹红字报告
created: "2026-12-01"
---

# BET-Y2Q4-T10-377: claim 子模块健康自检

## 背景与问题

WORKTREE-CLAIM-SUBMODULE-INIT-POLLUTION 债: init rc=0 不等于产出干净
(t362 三子模块 370/1261/301 staged-D + 指针漂 + 对象缺失), 污染潜伏到
pre-commit 才炸。

## 方案

init 成功后三查 (staged-D / HEAD vs pin / 污染指纹), 指纹匹配
(浅 reflog + 纯删零增 + pin 可达) 自动恢复到 pin, 不匹配红字报告
(可能是真实工作不动), 纯指针漂 checkout pin, 缺对象给 fetch 指引。

## 验收标准

1. tests/test_gac_worktree_claim_pasw.py 全绿 (含 heals + 安全边界两 case)。
2. 污染指纹 (纯 D 行) claim 时刻自动恢复, staged 清零。
3. 混工作区变更的 staged-D 只报告不恢复 (安全边界)。

## 非目标

- 不修 claim 的 init 污染根因 (远端 EOF 网络层, 不在工具面)。

## Decision Log

| # | 分叉 | 裁定 | 理由 |
|---|------|------|------|
| 1 | 修复路径 | 选 A 健康自检 | decision_needed 二选一; 治果不治网络因 |
| 2 | 自动恢复边界 | 指纹限定 | 浅 reflog+纯删零增不可能匹配真实工作, 误伤面零 |
| 3 | reflog 阈值 | <=2 | 覆盖 clone+checkout 双条; t362 单条 |
