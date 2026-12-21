---
schema: md/v1
schema_version: report/v1
status: active
lifecycle: receipt
owner: governance-agent
last-reviewed: 2026-12-04
type: closeout-receipt
bet_id: BET-Y2Q4-T10-392
title: BET-Y2Q4-T10-392 收口收据 —— 全景重批 E4 host 键 + 28 条裁定 + 债 resolved
---

# 收口收据 — BET-Y2Q4-T10-392 (2026-12-04)

> 主交付 PR: #5775 (分支 agent/governance-agent/bet-y2q4-t10-392, 6 笔 + 1 合流)。
> 前批: T390 (#5761/#5763/#5764)。半衰期拦路处置: ecos #101 + #5774。

## fresh_receipt — 判据读数 (T392 worktree 实测, CI 复核)

- `--reality-check`: **E1 drift=0 / E2 undeclared=0 / E3 lint_debt=0 /
  E4 prefix_ok=True / E5 无 findings, exit 0** —— host 轴绿 (mbp-7 匹配),
  unparseable_exempted=10 透明观测
- `--check`: **0 drift (82 launchd services)**
- `--validate`: **0 violations** (violation_count=0)
- host 轴四钉: 4 passed (匹配绿/缺失红/不匹配红/scutil 失败 fail-closed)
- `check-debt-closure-discipline`: ✅ 合规 (147 项扫描, closed_at 已补)

## live_canary — 真数据消解对照

修复前 (2026-12-03 主仓 reality-check) → 修复后 (T392 worktree):
- E4 未分区 label: 27 条 → **0** (28 条裁定收编: 25 external + 2 owned
  + 1 新装 acme-renew 移动靶)
- E4 陈旧 exempt: 6 条 → **0** (fleetops×2/concept-weave/funes-push/
  phosphene/quota-monitor, launchctl=0 + plist 无双确认绝迹后删)
- E4 host 键: 缺失 → **mbp-7 显式化** (工具三态判定上线)
- E3 lint_debt: 0 → 0 (10 条 exempt 格式债从阻断转透明观测)
- exempt_labels: 14 → **36** 条; services.yaml 顶层 +host 键
- **全景债 SERVICES-REALITY-PANORAMIC-RECON-E2E4E5: resolved**
  (closed_at 2026-12-04, close_reason 三链: T378 重物化 + T390 轻批 + T392 重批)

## cleanup — 过程事件与清理 (全程透明)

1. **先例修正**: localbrain 4 条原拟 owned, 落盘核对发现同前缀 ops-engine
   T271 principal 指定 external 先例 (其注记「待署名 #13-#16」正是本 4 条),
   spec v1.0.1 修订跟先例, digest 双同步。
2. **移动靶**: 验收时 16:33 实测新装 com.work-agent.acme-renew (侦察清单外),
   宿主 local-ops/work-agent 安装器活跃写入 —— 按生态先例第 28 条即时收编。
3. **收口纪律**: 债条 resolved 漏 closed_at, check-debt-closure-discipline
   只报不修 (凭空补写即伪造); owner 真实记录补齐 (收口日 + 三链证据)。
4. **时间红拦路**: X2-C04 四协议 181d>180d 跨线阻塞全仓 PR —— principal
   拍板全套复审, ecos #101 (half_life 180→365 逐条证据) + 根仓 bump #5774。
5. CI 首轮两红 (governance-verify/interface-check): interface-check 定位为
   债条收口纪律 C 类 (closed_at 缺失), 修复后重跑。
6. worktree uv 环境残 (无 pytest), 测试经主仓环境跑 (杂交环境下一处
   test_canonical_self_no_warning 假阳性 —— CI 实证绿, 非 T392 写面缺陷)。

## replay — 复现路径

```bash
uv run --with pyyaml python bin/mof/gen-service-configs.py --reality-check
# E1-E5 全清 exit 0; host 轴绿; unparseable_exempted=10
uv run --with pyyaml python bin/mof/gen-service-configs.py --check     # 0 drift (82)
uv run --with pyyaml python bin/gac/check-debt-closure-discipline.py  # 合规
rg -n "^host: mbp-7" .omo/_truth/registry/services.yaml               # 单机契约
```

裁定证据定位: `rg "2026-12-04" .omo/_truth/registry/services.yaml`
(28 条 reason 逐条带源码位置与先例引用)。
