---
schema: md/v1
status: active
lifecycle: history
type: execution-receipt
owner: governance-agent
last-reviewed: 2026-12-04
bet_id: BET-Y2Q4-T10-279
title: compute-i9-01 CR-3/CR-5 执行回执 —— 节点复活后的 rootless 迁移与作业面基建
---

# CR-3/CR-5 执行回执 (2026-12-04)

> 前提: T279 授权记录 2026-11-25 (reports/COMPUTE-I9-01-PHASE0-PHASE1-20261029.md §5)
> 逐条批准 CR-3/CR-5「授权执行」, 本授权不因等待失效。
> 节点 2026-12-04 15:00 上电 (principal 确认常驻), root ssh 免密可达, 前置满足。

## 执行时序 (每项独立回执 + 回滚路径)

| # | 动作 | 结果 | 回滚 |
|---|------|------|------|
| 0 | 基线快照 (只读) | up 20min, Ubuntu 24.04.5, lb-worker active, app.py sha256 前缀 `4e6eea40f201e8ac` 与矩阵一致 | 只读无回滚 |
| 1 | D-6 定性 (只读) | `/opt/respire` 空目录; compose 实位于 `/root/respire-{build,deploy}`; **docker ps -a 零容器** (栈未运行); 仅冷卷 `respire-deploy_respire-pg` (47M) | 只读 |
| 2 | pg 卷快照 (CR-3 前置) | `respire-pg-snapshot-20261204.tar.gz` 7,082,141 B, sha256 前缀 `b30c680fcd6e8122`, 双留档 (节点 /root/ + 本机 ~/.local/state/omostation-backups/) | 见 snapshots/README.md |
| 3 | 剥 ops sudo | **无事可剥** —— 主 sudoers 无 ops 条目, sudoers.d 仅 README 与 work-agent-observe (组限定单观察命令, 与 ops 无关), ops 不在 sudo/docker 组 | 验证性通过 |
| 4 | dockerd-rootless | **发现已部署且 active** (15:01:02 上电自启, 早于本轮动作; install 幂等重跑确认); ops 侧 `docker version` rootless-ok 29.9.2; slirp4netns 1.2.1 补装, uidmap/dbus/rootless-extras 本在, subuid ops:100000:65536 双侧已配 | rootless 本就在跑, 无需回滚 |
| 5 | compose 迁出 /root/ | `/root/respire-{build,deploy}` → `/home/ops/respire/` (ops:ops 属主); **/root/ 原位保留作回滚源** | cp 回 /root/ + 权限 |
| 6 | pg 数据恢复 rootless 侧 | rootless 卷 `respire-deploy_respire-pg` 从快照恢复, 47M, rootless 存储位 `/home/ops/.local/share/docker/volumes/` | rootful 原卷未动 (双源并存) |
| 7 | rootful 退役 | `systemctl disable --now docker docker.socket` → inactive (rootful 侧零容器零负载, 栈已迁 rootless) | `systemctl enable --now docker docker.socket` |
| 8 | CR-5 基建 | `lbworker` 专用账号 (uid 1001, 无特权组) + `/srv/workers/lbworker` (lbworker 属主) | userdel -r lbworker + rmdir |

## D-5 现状 (CR-5 白名单前置)

**静默**: `39.105.203.11:8443` 无活跃连接 (ss) / app.py 与 unit 无引用 / journal 2h 无命中
—— 出站归属未定位, 白名单暂无可落对象; 待其再现时于 journal/conntrack 定性后补
(不阻塞作业面基建腿)。

## 未完腿 (归 Phase 2/3)

- CR-1 (a) 的 Phase 2 契约改造: lb-worker 按 TaskEnvelope/Claim/Lease 重造
- CR-5 作业面: 并发 ≤2 / 同仓写 ≤1 的执行面 (依赖 Phase 2 契约)
- Phase 3 八项验证 + Golden Slice 人工验收 (闸 2, principal)

## 环境注记

- root ssh 免密通道 (100.99.19.109, tailscale0); 远端无 rg, 脚本用 grep
- CR-2 已由 12-02 会话完成 (unit 绑 tailscale0 + /root/ 备份 + 本仓镜像 ops/compute-i9-01/lb-worker/), 本轮实测监听面仅 100.99.19.109:8080, tailnet 侧 health ok
