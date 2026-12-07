---
schema: md/v1
schema_version: report/v1
status: active
lifecycle: receipt
owner: governance-agent
last-reviewed: 2026-12-07
type: phase-verification-receipt
bet_id: BET-Y2Q4-T10-394
title: BET-Y2Q4-T10-394 织星驾驶舱代码面受管发布 —— 验证回执
---

# T394 验证回执 (2026-12-07)

> 范围: 织星驾驶舱 migrate→publish→重绑→验收 完整发布编排。
> 主货 PR #5924 (merge commit 1f70ead8), 四层死结修复 + 六轮实战 migrate 考古。

## done_when 对账 (spec 1.1.0)

1. **migrate 编排链全通** ✅ — 第六轮 migrate 后 already_migrated 幂等收口
   (current 在位 + plist entrypoint 迁移 + 收敛)。四层死结修复:
   - A: bootout→bootstrap 竞态 (有界等待 + 重试)
   - B: 回滚裸奔 (rollback 补 `_reload_launch_agent`)
   - C: STATE_ROOT env 缺失 (migrate 写 plist env 对齐 bind-refresh 契约)
   - D: 基线捕获部署根老版 live_server (adopt 分支跳过重建)
2. **publish 三宿主资产受管发布** ✅ — SHA 校验过 (见 check 读数)
3. **live server 重绑 + /health 无 code_drift + 静态资源 200** ✅ (读数见下)
4. **check 复核三文件 in_sync** ✅ (读数见下)

## verify 读数 (2026-12-07 03:40-03:42 UTC, pid=73706)

```
/health (身份轴终态, 自 10 月以来首次全绿):
  code_drift: false
  projection_status: BOUND_FRESH
  dashboard_code_oid: a165289c35293a71c04f81afc5cf37288c091770
  projection_generated_at: 2026-12-07T03:40:40Z (lease VALID, fresh_until 03:50:40Z)

check (28 文件):
  ok: true — 28/28 in_sync
  template.html   source_sha=0fd5ce5d… runtime_sha=0fd5ce5d…
  ecosystem_ui.js source_sha=fbe39b55… runtime_sha=fbe39b55…
  workbench_ui.js source_sha=c88c7f8f… runtime_sha=c88c7f8f…

静态资源:
  /ecosystem_ui.js → 200   /workbench_ui.js → 200
  /api/v1/manifest → 200   / → 200 (首页渲染)

scheduler-heartbeats:
  local 2/2 fresh (cron-fast age=9.8min / cron-hourly age=22.8min)
  mini 2/2 undetermined (SSH 超时 — 12-07 会话早前裁定: 网络层不可达,
  不臆断批死, 不立观察项; undetermined ≠ stale)
```

## 六轮 migrate 考古与修复对照

| 轮 | 现象 | 真因层 | 修复 |
|---|---|---|---|
| 1 | bootstrap EIO 5, 服务死 | launchd 域清理竞态 | A: 有界等待+重试 |
| 2 | 回滚后服务裸奔 | rollback 不重载进程 | B: 补 _reload_launch_agent |
| 3 | POINTER_UNAVAILABLE | STATE_ROOT env 缺失 | C: migrate 写 plist env |
| 4-5 | 恒 CODE_DRIFT | 基线含部署根老版 live_server (无 managed 判定, git 判定向上爬) | D: adopt 分支 |
| 6 | already_migrated | (幂等收口, 无缺陷) | — |

v2 考古「republisher renew 断供」结论正式推翻: renew() 的 basis 继承键
含 "dashboard" 整键, manifest 有值; v3 观察到的「期望自愈」是基线被
publish 后 revision 拿到正确身份。死结唯一真因是 migrate 编排链四层缺陷。

## 手术与事故 (诚实记录)

- **plist 手动手术** (第一~三轮间): 备份后改 entrypoint→current/live_server.py
  + WorkingDirectory→current + STATE_ROOT env — 验证受管形态可行的关键一步,
  备份存 /tmp/dashboard-directrun-backup-*.plist。
- **服务起落四轮** (pid 17178→7282→23028→98885→47848→73706): 每轮考古的
  重启痕迹, 终态稳定 73706。
- **Edit 工具空白替换事故**: 一次空 old/new 相同的 Edit 造成测试文件 389 行
  两行粘连 (SyntaxError) — 立即重 Edit 修复。教训: 空替换直接拒。
- **Pyright unbound 变量**: adopt 路径下三变量未绑定但后段引用 — else 分支补算。

## replay

```bash
# 幂等复核 (任何一轮, 已迁移态应 already_migrated):
uv run --with pyyaml python bin/gac/zhixing-host-sync.py migrate
# 预期: {"ok": true, "already_migrated": true}

# 验收读数三连:
uv run --with pyyaml python bin/gac/zhixing-host-sync.py check --json
curl -s http://127.0.0.1:43191/health | python3 -m json.tool | rg "drift|projection_status|oid"
uv run --with "pyyaml" python bin/gac/check-scheduler-heartbeats.py

# 回归钉 (四层修复的行为锁):
uv run --with pytest --with pyyaml --with pytest-timeout python -m pytest \
  tests/unit/test_zhixing_migrate_runtime_convergence.py -v
```

## cleanup

- worktree /tmp/wf-t10394-migrate 随收口 PR 合并后拆除 (分支 work/t10394-closeout
  合并后删)。
- 观察项 ZHIXING-IDENTITY-AXIS-MISMATCH 随本收口收割 (真因已修, 防到期重复裁定)。
- plist 备份 (/tmp/dashboard-directrun-backup-*.plist) 留存至下个发布周期。
