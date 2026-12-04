---
schema: md/v1
schema_version: report/v1
status: active
lifecycle: receipt
owner: governance-agent
last-reviewed: 2026-12-03
type: closeout-receipt
bet_id: BET-Y2Q4-T10-390
title: BET-Y2Q4-T10-390 收口收据 —— 全景对账轻批 E2/E5 十条手术 (原 T389 撞号改道)
---

# 收口收据 — BET-Y2Q4-T10-390 (2026-12-03)

> 主交付 PR: #5761 (分支 agent/governance-agent/bet-y2q4-t10-390, 3 笔分 lane)。
> 原拟 T10-389 号, 因并发会话撞号 (T384/T386/T389 三连) 改道 390。

## fresh_receipt — 判据读数 (worktree 实测)

- `gen-service-configs.py --reality-check`: **E2=0** (原 4 条: agora-sse/
  cockpit-dashboard 双胞胎合并 + scene-signal-poller/qwythos-1m-auxiliary 镜像回填),
  **E5=0** (原 6 条: resident-daemon/lmstudio/lms-pin 镜像修 disabled +
  resident.sediment/monitor/heartbeat 反转修 true); 仅余 E4 类 (27 前缀 +
  6 陈旧 exempt, 留重批 BET#2)
- `--check`: **0 drift** (80 launchd services)
- `--validate`: **0 violations** (violation_count=0)
- `scheduler-compile.py --probe-reality`: services 面无新增 drift (drift: false)
- 本机对账: 93 = workspace 58 + external 5; 测量基座 equal
  (HEAD=72595d6f4, origin/main=72595d6f4)

## live_canary — 真数据消解对照

修复前 (2026-12-03 侦察实测) → 修复后:
- E2 (本机已装而声明缺): 4 条 → **0**
- E5 (物理已禁用而声明 enabled=true): 3+3 六条 → **0**
- services.yaml 条目: 383 → **385** (净增 2 条镜像回填)
- 既有 E1/E3 面零扰动 (drift=0 / lint_debt=0)

## cleanup — 过程事件与清理 (全程透明)

1. **回滚误伤手术 1/2**: 早前「YAML 拼接弄坏 → git checkout 回滚」把已落盘的
   手术 1/2 (双胞胎 label 对齐) 一起冲掉, 重做时漏补。本收口验收暴露
   (E2 剩 2 条), 经判定链排查 (e2_gap = workspace 实测 − declared_labels 裸取
   label 字段) + Python 验尸 services.yaml 确认, 按宿主 plist 实测重做。
2. **worktree 污染清理**: 现场附着外部残留 (8 UU 冲突索引 + 55 staged M +
   10 D + 1 UD 的死索引态, 无 MERGE_HEAD)。全量 diff 备份至 /tmp/t390-rescue/
   (pollution-backup.patch 5967 行 + status-snapshot.txt) 后批量恢复基线,
   仅保留 T390 写面三件套。
3. **老 run 占锁**: GAC-BOOTSTRAP 收口的 governance-state-mutation run
   (20261203T034508Z) 未关闭占 .omo 锁, 其 closeout 因 verify 被工作树未提交
   状态拖红。本批 start bet-execution 实测未被挡 (锁域不同), 新 run
   20261203T070100Z-bet-execution-b5595003 正常启动。
4. 撞号三连 (T384/T386/T389 被并发会话占用) 改道 T390, 台账/spec 同步改号。

## replay — 复现路径

```bash
uv run --with pyyaml python bin/mof/gen-service-configs.py --reality-check
# E2 undeclared=0, E5 无 findings, 仅余 E4 类
uv run --with pyyaml python bin/mof/gen-service-configs.py --check        # 0 drift (80)
uv run --with pyyaml python bin/mof/gen-service-configs.py --validate    # violation_count=0
uv run --with pyyaml python bin/scheduler-compile.py --probe-reality     # services 面 drift=false
```

裁定证据定位: `rg "BET-Y2Q4-T10-390" .omo/_truth/registry/services.yaml`
(双胞胎合并史/wave5 替代关系/disabled 分区约定均在 note/disabled_reason)。
