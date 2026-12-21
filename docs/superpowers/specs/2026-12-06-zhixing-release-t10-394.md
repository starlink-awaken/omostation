---
schema_version: specification/v1
spec_version: 1.1.0
title: BET-Y2Q4-T10-394 specification
bet_id: BET-Y2Q4-T10-394
status: accepted
lifecycle: spec
owner: governance-team
last-reviewed: 2026-12-07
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

## 考古终稿 (2026-12-06 21:50 — 推翻「身份轴错位」判断)

**真凶**: migrate() 从不调用 _switch_current (它只在 publish():1108 / restore():1174 被调)。
migrate 改写 plist entrypoint → current/live_server.py, 但 current symlink 从不建立。
宿主 current 缺失时服务重启后 resolve 失败回直跑形态。

**恒 drift 机理链**:
1. 直跑形态 identity 走 git 判定 (resolve_dashboard_code_identity 的非受管分支):
   git rev-parse + 工作树比对 —— 部署根的运行时文件 (revisions/ current.json 等)
   天天变化 ⇒ 恒「脏」⇒ CODE_DRIFT 永真
2. 受管形态走 managed_dashboard_identity (.zhixing-host-release.json + helper)
   ⇒ root_oid 轴, 与 revision producer.root_oid **本来同轴** —— 轴没有断
3. /health 的 producer 全 null 是 CODE_DRIFT 异常的**症状** (非 STALE 异常 ⇒
   producer 字段 null 化返回), 不是原因

**修复**: migrate 在 plist 改写前补 _switch_current(基线目录); rollback 的
_restore_switch_state 已覆盖 current 回滚 (switch_snapshot 在 migrate 开头拍摄)。

**观察项更正**: ZHIXING-IDENTITY-AXIS-MISMATCH 的「架构级身份轴错位」判断作废,
改为「migrate 编排 bug (缺 current 切换)」, 修复量级从架构级降为函数级。

## 考古终稿 v2 (2026-12-06 22:10 — 推翻 v1 的「缺 _switch_current」判断)

**三个被逐一排除的假设**:
1. ~~架构级身份轴错位~~ — 受管形态 managed identity 与 revision 判定同为内容轴
2. ~~migrate 缺 _switch_current~~ — origin/main 版 migrate:101 行已有 (下午死结跑的是
   主树陈旧版/旧 worktree 版, 均缺此行; origin/main 已被并发 PR 修过)
3. ~~producer 绑定失配~~ — producer null 是 CODE_DRIFT 异常的症状 (非 STALE 异常
   ⇒ producer 字段 null 化返回), 不是原因

**终局机理 (实证)**: revision manifest 的 `dashboard_code_oid: None`。
- live_server 判定链: binding[-1] = revision.dashboard_code_oid (期望) vs 服务 probe
  实际身份 (88143d37, 受管基线的 content_oid) ⇒ None != 88143d37 ⇒ CODE_DRIFT 恒真
- 字段供给链: 全量 publisher (collect) 会写 dashboard_code_oid; 但 **republisher
  续期只重打 generated_at/fresh_until, 不写它** ⇒ 我 kick 出的 844c92d0 继承 null
- coordinate_runtime 的 healthy 要求 code_drift=False ⇒ 收敛永死 ⇒ migrate 回滚循环

**修复方向 (待裁定/立项)**: republisher 续期时从 current release 的身份 helper
重算 dashboard_code_oid (续期即重绑, 语义最准); 备选: 编排 kick 改用全量 collect
(慢, 26s+ 且带干净树强校验)。不采纳 live_server 对 None 期望降级 (弱化判据)。

**考古教训**: 三次误判全部源于「在陈旧检出上读码」—— 主树 c670844 落后 origin/main
20+ commits, 读到的 migrate 是旧版。读码判 bug 前必须先确认读的是哪个版本
(本仓 source_tree_probe 的 stale 判定就是在防这个, 结果自己撞上)。


## 考古续记 v3 (2026-12-07 — reload 层修复 + 死结下一层)

**v2 后新进展**:
1. 期望侧昨夜自愈: 活跃 revision 83ad2d3a 的 dashboard 字段已非空
   (code_oid=a165289c, managed_release_manifest 形态) — republisher 断供
   假设对该 revision 不再成立 (来源待查, 大概率某轮 collect 在 current
   在位窗口发布)
2. 轴彻底洗清: 基线 helper 报的身份与 revision 期望四指纹全同
   (a165289c/39eb/f82f/5a74) — 「轴错位」从未成立
3. **reload 层真 bug (本轮修复)**: coordinate_runtime 的 dashboard_restart
   用 kickstart -k — 它按 launchd 内存态重启, 不重读 plist。migrate 改
   entrypoint 后 kick 出的服务仍按旧定义 (直跑路径) 拉起。已提炼
   bind-refresh 的 bootout+bootstrap 模式为 _reload_launch_agent 并替换。
   实测: 服务确实换环境了 (projection_status 从 CODE_DRIFT 变 POINTER_UNAVAILABLE)

**死结下一层 (挂账继续)**: 服务进 release 环境后 pointer 解析失效
(POINTER_UNAVAILABLE) 且 code identity 仍报 88143d37 — CODE_ROOT/STATE_ROOT
来自 runtime_paths.py 的推导 (live_server.asset 只是 import 方), 该层
(env 契约/路径解析) 是考古 v4 的对象。


## 考古终稿 v4 + 死结全破 (2026-12-07 — 四层修复, migrate 六轮实战收口)

**v3 遗留两层的真因与修复** (全在 PR #5924):

1. **POINTER_UNAVAILABLE = migrate 迁 entrypoint 不写 STATE_ROOT env**。
   runtime_paths.py 的 state_root() 在 env 缺失时 fallback 到 code_root;
   服务进 release 目录后找不到 current-revision.json。bind-refresh 的
   plist env 契约 (ZHIXING_DASHBOARD_STATE_ROOT=部署根) 早就写在
   bind-refresh 路径里, migrate 漏了对齐。**修复 C**: migrate 改写 plist
   时同写 `EnvironmentVariables.ZHIXING_DASHBOARD_STATE_ROOT`。
2. **恒 CODE_DRIFT 终极层 = migrate 基线捕获了部署根老版 live_server**。
   部署根 2987 行老版 (8b67dc0c) **无** managed_dashboard_identity 判定
   (以 .zhixing-host-release.json 存在性为门), 身份走 git fallback 会向
   目录树上爬找到部署根 .git, 拿部署根 git 指纹当身份 ⇒ 与 revision 期望
   (基线 content_oid) 恒不等 ⇒ CODE_DRIFT 永真。**修复 D**: migrate 头部加
   adopt 分支 — current 已指向可绑 release (identity helper 验得过) 时跳过
   基线重建, 只迁 plist; 三个路径: already_migrated / adopt / baseline 重建。

**另两层 (实战撞出的)**:
- **修复 A — bootout→bootstrap 竞态**: launchd 杀进程后异步清理域条目,
  零等待 bootstrap 撞 `Bootstrap failed: 5: Input/output error`。加有界
  等待 (≤5s 每 0.2s 探测 `launchctl print`) + bootstrap 单次重试 (间隔 1s)。
- **修复 B — 回滚裸奔**: 回滚只恢复磁盘文件不重载服务, 服务死了没人管
  (实测: 第一轮 migrate 后 launchd 域空、43191 无监听)。回滚路径补
  `_reload_launch_agent` (runtime 非 None 时)。

**回归钉** (tests/unit/test_zhixing_migrate_runtime_convergence.py):
adopt 路径钉 (版本目录数不变 + current 目标不变 + plist 迁受管形态含 env)
+ converge 的 env 断言 + 回滚双 reload 断言 (dashboard_restart 一次 +
rollback 恢复一次) + recovery.ok 断言。

**终态验收 (2026-12-07 03:40 UTC, 六轮 migrate 后)**:
```
/health:   code_drift=False  projection_status=BOUND_FRESH
           dashboard_code_oid=a165289c…  pid=73706
check:     ok=true  28 文件全 in_sync (三宿主资产 SHA 双侧一致)
静态资源:  /ecosystem_ui.js→200  /workbench_ui.js→200  /api/v1/manifest→200
migrate:   already_migrated 幂等收口 (二跑不动 current 不重建基线)
```

**考古 v2「republisher 断供」正式推翻**: renew() 的 basis 继承键含
"dashboard" 整键 (projection-republisher.py), manifest 有值; v3 观察到的
「期望自愈」正是基线被 publish 过一次后 revision 拿到正确身份。死结唯一
真因就是 migrate 编排链四层缺陷, 全部收口于本 spec。观察项
ZHIXING-IDENTITY-AXIS-MISMATCH 随本 PR 收割。
