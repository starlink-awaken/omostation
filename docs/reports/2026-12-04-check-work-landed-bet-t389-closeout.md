---
schema: md/v1
schema_version: report/v1
status: active
lifecycle: receipt
owner: governance-agent
last-reviewed: 2026-12-04
type: closeout-receipt
bet_id: BET-Y2Q4-T10-389
title: BET-Y2Q4-T10-389 收口收据 —— check-work-landed PR URL 修复 + 死会话接手与老账订正
---

# 收口收据 — BET-Y2Q4-T10-389 (2026-12-04)

> 主交付 PR: #5771 (c4be983ae, 原执行会话完成)。本收据由接手会话补齐
> (原会话 run blocked 后无活动, 2026-12-04 接手处置收尾)。

## fresh_receipt — 判据读数 (2026-12-04 主仓实测)

- `check-work-landed --json`: **ok=True, blocking=0, settled=233** (接手前
  blocking=1: 2ee737cc 老账)
- PR URL 判定 (#5771): `PR_URL_RE` 命中后与 `_origin_repo_slug()` 比对,
  仅同仓 URL 计入 `pr:N` 凭证 —— 跨仓 PR URL (如 ecos #101) 不再误作本仓落地
- `tests/test_gac/test_check_work_landed.py`: 在 main (#5771 随附)

## live_canary — 老账订正对照

订正前 → 订正后:
- blocking: **1 → 0** (2ee737cc: 20261124T233717Z-governance-state-mutation)
- 3 个 unlanded sha (1a250e91a/be254bf2f/d07dd2397) 真相: 原会话按 principal
  决定「未 push 未开 PR」, 本地 3 commit 后工作经 **#5575 (35787f9fb, 批次20
  四条入库 seed_items+4) 等效交付** —— 三债条 (DRIFT-GATE-SILENCED /
  CLOSEOUT-OK-TAUTOLOGY / VERIFY-VACUOUS-OK) 现存 .omo/debt/items/ 且
  identified 在案。旧 sha 为失效凭证副本, run evidence 已订正引真实落地锚
  (#5575 / 35787f9fb) + 缘由注记
- settled: 229 → **233**

## cleanup — 接手处置 (全程透明)

1. 死 run 42e6f234 (原执行会话, blocked 无活动) closeout 释放 scope
   (bin/gac/check-work-landed.py + tests) —— verify 4 项全 ok
2. 2ee737cc 老账订正: evidence 追加落地锚 (任一 land 即 settled 判定语义),
   非伪造 —— 工作确实经 #5575 落地, 旧 claimed_refs 指向被丢弃的本地副本
3. 本地 gate 终态: check-work-landed ✅ / evidence-freshness ✅ (score 100,
   12-04 报告重生成) / 剩 governance-ratio 44.39%>40% (结构性读数: 全景战役
   高密度治理活动的真实占比, 30 天窗自然回落, 不篡改不豁免)

## replay — 复现路径

```bash
uv run --with pyyaml python bin/gac/check-work-landed.py --json
# ok=true blocking=0 settled=233
rg -n "_origin_repo_slug|slug == origin_slug" bin/gac/check-work-landed.py
# PR URL 同仓判定实现 (#5771)
rg -n "落地订正" .omo/_delivery/agent-workflows/runs/20261124T233717Z-*.yaml
# 老账订正注记 (本地运行态面)
```
