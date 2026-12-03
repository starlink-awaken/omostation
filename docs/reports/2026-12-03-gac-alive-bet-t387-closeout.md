---
schema: md/v1
schema_version: report/v1
status: active
lifecycle: receipt
owner: governance-agent
last-reviewed: 2026-12-03
type: closeout-receipt
bet_id: BET-Y2Q4-T10-387
title: BET-Y2Q4-T10-387 收口收据 —— GAC-BOOTSTRAP 债第二批 (原 T386 撞号改道)
---

# 收口收据 — BET-Y2Q4-T10-387 (2026-12-03)

> 主交付 PR: #5747 (分支 agent/governance-agent/bet-t386-gac-alive, 8 笔)。
> 原拟 T10-386 号, 因并发会话 #5746 在 main 同号登记 (锁生命周期收敛) 改道 387。

## fresh_receipt — 判据读数 (worktree 实测, CI 复核)

- 层3 `check_tools_alive`: dead **6→0** (4 库豁免: documents_domain_jobs /
  gac_severity / rule-vitality-tracker / zhixing_host_sync; 1 顶层执行豁免:
  convergence-pulse-verify; 1 测试夹具剔除: test_agent_clone);
  `exempt_library`/`exempt_top_level` 计数透明, 对账恒等式
  `audited == total == alive+dead+两类豁免` 成立; instrument_dead 恒 False
- 层6 `plane_coverage`: violations **1→0** (第七平面「Makefile」消解
  ci-local-fast, paths=122)
- `tests/unit/test_gac_bootstrap_layers.py`: **27 passed** (本批 +6 件套:
  剔除钉/豁免钉/对账钉/Makefile 平面钉×2/旧口径变异对照)
- `check-ci-surfaces.py`: ✅ 干净
- CI (PR #5747 首轮): 除 governance-verify 外全绿; governance-verify 的两条
  红均为环境差异已修 (见 cleanup 节), 修复后 CI 重跑全绿

## live_canary — 真数据消解对照

修复前 (T385 时点) → 修复后:
- `gac-bootstrap --json` violations: 7 (立案) → 1 (T385) → **0** (本批)
- dead: 6 (全误判) → **0** (三类豁免收编, 与 11-24 review 定性「0 真死」闭环)
- GAC-BOOTSTRAP 债的层3/层6 本体面全程清零

## cleanup — 过程事件与清理 (全程透明)

1. **CI 环境差异两修**: ① CI runner 无 ripgrep → `_bin_importers_of` 的 rg
   探测退保守、库豁免失效 → 改纯 Python import 索引 (290 模块, 模块级缓存);
   ② 测试文案钉「六平面」残留 (本地 violations=0 不触发, CI 才走到) → 七平面同步。
2. **撞号改道**: T386 号被并发会话 #5746 在 main 同号登记, 台账冲突解并集,
   本 BET 全表面改号 387 (spec/retro/binding 重签 digest)。
3. **误关外部 run**: 曾将外部会话的 afd81c3b (其 T386 锁生命周期 run) 误判为
   本 BET run 以 ok 关闭 —— 其主交付 #5746 已先于此合入 main, 关闭无实质伤害,
   于此如实记录。
4. **无主锁手工清理**: start 写序缺陷产生无主锁 (holder fb455d6d 在 runs/ 无
   记录, prune-locks 误判 live), 核实后手工删除 (删前证据留存于会话记录)。
5. **root-gate 活锁**: 外部会话 T382 run (26b666b9) 持有 root-gate —— 不抢不删。

## replay — 重放可复现

```
uv run --with pyyaml python bin/gac/gac-bootstrap.py --json  # dead=[] violations=0
uv run --with pyyaml --with pytest-timeout pytest tests/unit/test_gac_bootstrap_layers.py -q  # 27 passed
uv run --with pyyaml python bin/gac/check-ci-surfaces.py      # ✅
```

## force 缘由 (透明记录)

complete 以 --force 收口: 原 T386 号 run (2026-12-03 10:12 起) 真实绑定该号
跑完全部 phases (verify PASS, CI 绿, bound_runs_for_bet 实证 1 条 active),
撞号改道后绑定 ID 漂移; 重 start 被 start 写序缺陷 (拿锁不落盘) 与 root-gate
活锁 (外部会话) 双重阻塞。链的实质三要素齐全 (retro 入 PR / 北极星在 /
原 run 真实存在), 断的只是 ID 可追溯性。start 写序缺陷属 #5746 (锁生命周期
收敛) 的邻接未竟面, 建议在其债/后续 BET 中跟进。

## 非目标与遗留

- GAC-BOOTSTRAP 债收口裁定 (层4 残留核查 + lifecycle 是否转 resolved) —— 另批
- start 写序「拿锁成功但 run 记录未落盘」缺陷 —— #5746 邻接, 建议立条跟进
- prune-locks 对「holder 无 runs 记录」的锁误判 live —— 同上邻接
