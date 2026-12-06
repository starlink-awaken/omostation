---
schema_version: specification/v1
spec_version: 1.0.0
title: BET-Y2Q4-T10-394 specification
bet_id: BET-Y2Q4-T10-394
status: accepted
lifecycle: spec
owner: governance-team
last-reviewed: 2026-12-06
---


# 织星驾驶舱代码面受管发布 — migrate→publish→重绑→验收 (T10-394)

## 背景与现状 (2026-12-06 实证)

数据链已于同日修复 (refresh-pipeline 批 crontab 重挂, revision ba4dda9f 发布,
43191 错误从 projection_stale 转 projection_code_drift)。剩余代码面:

- 三宿主资产 drifted (source_sha ≠ runtime_sha):
  template.html / ecosystem_ui.js / workbench_ui.js
- `zhixing-host-sync` 的 capture/restore 为 G0/M0 硬封锁
  (`g0_m0_hold_release_bet_required`) — 生产发布必须走单独 release BET, 即本 spec。
- migrate 拒绝原因 `runtime_coordination_unavailable` / `runtime_identity_will_break`:
  切 current 后运行中的 live server 仍钉旧 release ⇒ /health 报 code_drift +
  静态资源 503 — **工具在要求完整发布编排 (重绑定 + 收敛验收), 不是拒绝发布**。
- 服务现状: launchd `com.omostation.zhixing-dashboard`, entrypoint 直跑
  `~/.local/share/zhixing-dashboard/live_server.py` (未走 releases/current);
  releases/ 目录存在历史版本但 current symlink 缺失
  (.current-history.json: previous_version 8f43efed)。
- migrate 实测两侧 `code_bundle_sha256` 相同 (71e0c194…) — 内容一致,
  差异仅 git 指纹, 重绑风险低。

## 目标

1. releases 结构重建 + current symlink 在位 (受管发布形态)
2. 三宿主资产受管发布 (版本目录 + SHA 校验 + 原子切换)
3. live server 重绑定到 current/live_server.py 并收敛:
   /api/v1/identity 无 code_drift / projection_stale, 静态资源 200
4. 全程从干净 worktree (origin/main) 执行 — 源 git commit 干净

## 编排 (按序, 任一步失败即停并回滚)

| 步 | 动作 | 验收 |
|---|---|---|
| 1 | `zhixing-host-sync.py migrate` (worktree 内跑) | ok=true, releases/ 结构 + current 在位 |
| 2 | `publish --file template.html --file ecosystem_ui.js --file workbench_ui.js` | ok=true, 三文件 SHA 校验过 |
| 3 | live server 重绑 (launchctl 重载 plist → current/live_server.py) | 进程起来, 端口 43191 监听 |
| 4 | 收敛验收: /api/v1/identity + 静态资源 + 心跳工具 | 无 code_drift / 200 / 4/4 fresh |
| 5 | check 复核: 三文件 in_sync, source_tree 干净 | drift=0 |

## 写面

- 宿主: `~/.local/share/zhixing-dashboard/` (releases/, current, 三资产,
  live_server.py 副本), `~/Library/LaunchAgents/com.omostation.zhixing-dashboard.plist`
- 仓内: docs/plans/3y-bet-ledger.yaml (本 BET 条目 + done 转换), 本 spec

## 风险与回滚

- 回滚单位: 步 2 前无破坏 (migrate 只建结构); 步 3 重绑失败 → plist 恢复
  直跑形态 (entrypoint 指回 runtime_root/live_server.py, 备份先行);
  publish 自带回滚 (失败恢复 previous current)
- 服务窗口: 步 3 重载瞬间 43191 秒级中断 — 本机单用户驾驶舱, 可接受
- 不碰: crontab refresh-pipeline 批 (数据链已活), mini 面, 主树并发会话现场

## 决策记录

- 发布源 = worktree (origin/main 最新) 而非主树 (陈旧指针 c670844, 判 stale)
- G0/M0 封锁的正路 = 本 BET (工具语义设计如此, 不硬撬常量)
- 台账号 T10-394 (T10-393 为下线潮登记, 340401/340402 为异常号不接续)

## 执行记录与死结分析 (2026-12-06 13:00 更新)

### 已完成
- ADR-0203 start 闭环 (run 20261206T122126Z-bet-execution-0d534774)
- 工具解锁两处 (本 worktree, 已提交):
  1. `_runtime_coordination_available` 认 crontab 批形态 (T393 后刷新作业迁移)
  2. `coordinate_runtime` 加 crontab kick 分支 (republisher --force 强制续期)
- migrate 两轮: prepare 基线 (a165289c) + 切 current + plist 迁移 + 服务重启均执行;
  republisher kick 成功发新 revision (844c92d0, producer 完整绑定)

### 死结 (身份轴错位, 架构级)
- 服务侧上报: 内容寻址 code_oid (88143d37…) — release_identity helper 的轴
- revision 绑定: root_oid (a165289c…) — 版本目录名/git 指纹的轴
- live_server 判定: 期望(root_oid) vs 观测(code_oid) ⇒ 恒 CODE_DRIFT ⇒
  coordinate_runtime 的 healthy(code_drift=False) 永不满足 ⇒ migrate 回滚循环
- /health 实证: dashboard_code_sha256 == expected_dashboard_code_sha256 (代码轴一致)
  但 code_drift=true — drift 判的是身份轴非代码内容
- 修复面: live_server.asset 的绑定轴统一 / collect+republisher 的绑定语义 —
  超出本 BET appetite (2h), 升格裁定

### 遗留状态
- current/plist 每轮 migrate 后已回滚 (直跑形态, 服务健康, 数据链活)
- 死结挂观察项 ZHIXING-IDENTITY-AXIS-MISMATCH, 到期由人裁定
- 本 BET 保持 in_progress, 待身份轴裁定后继续编排 步2-5
