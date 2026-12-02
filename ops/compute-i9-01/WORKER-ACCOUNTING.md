# compute-i9-01 · 受限作业面 (CR-5 登记面)

> T279 授权 2026-11-25 CR-5: 建专用非 root 账号 + `/srv/workers/<id>`，
> 作业面并发 ≤2、同仓写 ≤1。2026-12-02 执行。

## 物理层 (2026-12-02 实测)

| 项 | 值 | 验证 |
|----|-----|------|
| 专用账号 | `lbjob` (uid 999, 系统账号, `/usr/sbin/nologin`) | `id lbjob` ✓ |
| sudo 面 | **无** (not allowed to run sudo) | `sudo -l -U lbjob` ✓ |
| 作业目录 | `/srv/workers/lbjob` (700, lbjob:lbjob) | `ls -ld` ✓ |

## 预算 (治理层约束, Phase 2 物理化)

| 约束 | 值 | 物理化路径 |
|------|-----|-----------|
| 作业面并发 | ≤2 | Phase 2 TaskEnvelope/Claim 契约的调度器侧强制 (lb-worker LB_MAX_CONCURRENCY 与此独立——那是节点级 cgroups 28 核守卫) |
| 同仓写并发 | ≤1 | Phase 2 Lease 语义 (per-repo 写锁) |

## D-5 出站侦察结论 (2026-12-02)

`39.105.203.11:8443` 无活跃出站 (ss/lsof 双空, respire 配置无该地址)——
discovery 时点的历史观察, 当前无持续出站; **出站白名单无对象, 暂不配置**
(出现新出站时按 CR-5 原案落白名单)。

## 关联

- 授权记录: `reports/COMPUTE-I9-01-PHASE0-PHASE1-20261029.md` §授权表
- 服务面: `ops/compute-i9-01/lb-worker/README.md` (T380)
- 节点登记: `.omo/_truth/registry/compute/nodes.yaml::compute-i9-01`
