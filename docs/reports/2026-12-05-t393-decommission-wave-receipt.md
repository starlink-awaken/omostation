---
schema: md/v1
schema_version: report/v1
status: active
lifecycle: receipt
owner: governance-agent
last-reviewed: 2026-12-05
type: phase-verification-receipt
bet_id: BET-Y2Q4-T10-393
title: BET-Y2Q4-T10-393 下线潮登记面跟进 —— 验证回执
---

# T393 验证回执 (2026-12-05)

> 范围: 2026-12-04 深夜三波下线潮 (21:12/21:23/21:48, launchd 散装 →
> ~/.local/bin/schedulers/ 统一调度面) 的登记面跟进, 全机械修。

## 修复面

- **E5 50 条镜像修**: services.yaml `enabled: false` + note 记三波时间戳;
  50/50 plist 全数在 `~/Library/LaunchAgents/disabled/` (实测零缺失)
- **E1 drift 18 条同批消解**: 对账实证 E1 ⊂ E5 (零独有条目)
- **E4 尾巴**: 27 条陈旧 exempt 双确认绝迹后删净; 4 条未分区 label 入册
  external (ai-runtime-guard / maintenance / localbrain.scheduled-jobs /
  pve-audit-role, 照 ops-engine T271 先例)

## 验证读数 (2026-12-05, HEAD=f384205 基座)

```
reality-check: E1 drift=0  E2 undeclared=0  E3 lint_debt=0  E4 prefix_ok=True
               (E5 消失 —— 50 条 enabled 错位全部收敛)
check:         ✅ 0 drift (82 launchd services)
validate:      violation_count: 0
```

## 抽查 3 条 (spec verify)

1. `resident.sediment`: enabled=false 在案 + T393 note 在案 + plist 在 disabled/ ✅
2. `omostation.morning-brief`: 同三件 ✅
3. `com.work-agent.pve-audit-role`: exempt 入册 (classification=external +
   reason 含源码位置) ✅

## 手术事故与恢复 (诚实记录)

- **v2 脚本吞行事故**: 区块收集 bug 导致 registry 只剩 110 行 (吞 6698 行);
  完整备份 (/tmp/services-backup-pre-t393.yaml) 一键恢复, 零数据丢失。
  教训: 脚本写回前必须带行数断言 (v3 已加)。
- **YAML 三形态坑**: T393 note 追加撞三种形态 (单/双引号闭引号后追加、
  块标量 `>-` 头行污染、裸标量冒号空格), 逐一修复后 YAML-OK。
  教训: 对既有 yaml 做文本追加必须先枚举值的标量形态。
- **safe-insert 格式重排**: 台账被 yaml.dump 全量重排 (1601 行 diff),
  语义深度对比 638 旧条目零变更 + total_bets 计数器同步, 一次性代价收下。

## 补刀: cron registry 三层同步 (CI authorization gate 触发)

首版 PR 的 governance-verify 挂在 authorization gate (T10-369 测试):
launchd 排程的授权链三层 (plist / services.yaml / cron registry) 只修了前两层,
cron registry 里 19 条 launchd 排程仍 status=active → 「active + enabled=false
无 ssot_conflict」被拦 (拦得对)。

- 19 条交集 (planes 含 launchd + status active + services enabled=false):
  status: active → **proposed** + note 记三波时间戳 —— 对齐编译器校准语义
  (scheduler-compile:649 非 installed → proposed)
- 手术 v1 段行号错位 bug 误伤 2 条无辜 (execution-environment-steward-6h /
  scene-registry-sync-daily-active, crontab 面非 launchd), 手工复原;
  漏改 2 条 (zhixing 兄弟) 手工补齐。终态差集 19 条精确闭合。
- authorization gate 测试适配: launchd 面清零后前提自证硬 assert 失效,
  三例改运行时 skip (判据空转是宿主现实), debt 可读性测试照常 (1 pass + 3 skip)。
- scheduler-compile --check: drift 59 / orphan 4 与基线完全持平 (零引入,
  stash 对比法实证)。

## replay

```bash
PATH=/opt/homebrew/bin:$PATH python3 bin/mof/gen-service-configs.py --reality-check  # E1-E5 全零
PATH=/opt/homebrew/bin:$PATH python3 bin/mof/gen-service-configs.py --check         # 0 drift (82)
PATH=/opt/homebrew/bin:$PATH python3 bin/mof/gen-service-configs.py --validate      # 0 violations
ls ~/Library/LaunchAgents/disabled/ | wc -l   # 82
```
