---
schema_version: specification/v1
spec_version: 1.0.0
title: 下线潮登记面跟进 —— E5 50 条镜像修 + E1 18 同批 + E4 尾巴收口
bet_id: BET-Y2Q4-T10-393
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-05
---


# BET-Y2Q4-T10-393: 下线潮登记面跟进 —— E5 50 条镜像修 + E1 18 同批 + E4 尾巴收口

## 背景与问题

2026-12-04 深夜 21:12/21:23/21:48 三波原子搬迁（launchd 散装 → `~/.local/bin/schedulers/`
统一调度面）：主目录 plist 34→21，disabled/ 涨至 82。宿主侧战役已收工静默（21:48 后无动作，
principal 2026-12-05 确认），仓内登记面零跟进——reality-check 复测爆出：

- **E5 = 50 条**（声明 enabled=true 本机未装）：50/50 全数躺在 `~/Library/LaunchAgents/disabled/`
  （2026-12-05 实测零缺失），性质与 Q6/Q7 先例完全同款——镜像修 enabled=false
- **E1 drift = 18 条**：对账实证 E1 ⊂ E5（零独有），镜像修 enabled 一并消解 drift
- **E4 尾巴**：4 条未分区 label（com.local.ai-runtime-guard / com.local.maintenance /
  com.localbrain.scheduled-jobs / **com.work-agent.pve-audit-role 新面孔**）+
  27 条陈旧 exempt（不在本机双确认后删）

注：SERVICES-REALITY-PANORAMIC-RECON-E2E4E5 债已由 T390/T392 于 12-03/12-04 收口 resolved；
本 BET 是**新漂移事件**（下线潮副作用），非旧债复活。E2 已清零（调度器战役自带登记）。

## 修复方案（全机械修，零逐条裁定）

1. **E5 50 条镜像修**：services.yaml 对应条目 `enabled: false` +
   note 记「2026-12-04 下线潮（21:12/21:23/21:48 三波，迁 ~/.local/bin/schedulers/ 统一调度面），
   plist 在 disabled/ 子目录，BET-Y2Q4-T10-393」；清 disabled_reason 为空者不补
2. **E4 4 条未分区**：照 T392 external/owned 裁定形态逐条定性（pve-audit-role 需查源码位置）
3. **E4 27 条陈旧 exempt**：双确认（disabled/ 与主目录皆无 + 本机 launchctl 皆无）后从 exempt_labels 删
4. **不碰**：E6/E7（require_kernel_root_match / require_state_root_partitioned 均为非阻塞
   观测项，historical 基线如此，本 BET 不扩权）

## done_when

1. `--reality-check` E1=0 且 E5=0（E2/E3 保持 0）
2. E4 prefix_ok=True（4 未分区入 exempt 带 classification/reason + 27 陈旧删净）
3. `--check` 0 drift · `--validate` 0 violations
4. 改动走 PR + CI 全绿 + squash merge；台账 T393 登记绑定全链（spec-init + safe-insert + done 转换）

## verify

- 工具三连全零出口（reality-check / check / validate）
- 抽查 3 条（1 条 com.l4.resident.* + 1 条 com.omostation.* + pve-audit-role）：enabled=false
  在案 + note 时间戳在案 + plist 确在 disabled/
