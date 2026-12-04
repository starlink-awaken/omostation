---
schema: md/v1
schema_version: report/v1
status: active
lifecycle: receipt
owner: governance-agent
last-reviewed: 2026-12-04
type: phase3-verification-receipt
bet_id: BET-Y2Q4-T10-279
title: BET-Y2Q4-T10-279 Phase 3 验证回执（部分）—— lb-worker HTTP 面 + cgroups 六项实证
---

# Phase 3 验证回执（部分）— T279 (2026-12-04)

> 范围: Phase 3 八项验证中可经 lb-worker HTTP 面与 cgroups 实证的**六项**
> （V2/V3/V4/V5/V6/V8）。
> 不声称 Phase 3 完成 —— 第 1/7 两项未开（见「未开两项」节），闸 2
> Golden Slice 人工验收在 principal 手里，台账保持 in_progress。

## 已实证六项（2026-12-04, compute-i9-01, lb-task/0.1）

### V2 · 授权任务启动、完成与独立报告 ✅

- 提交 `python3 -c "verification-V2-<ts>"`（带 epoch/lease 三字段 + HMAC 签名）
  → **202 running**，返回 job_id
- 回读 `GET /jobs/<job_id>`（注意: 路径 id 是 job_id，**不是** idempotency_key）
  → **succeeded / exit_code 0 / stdout 原样回传**

### V3 · Worker 超时与 Lease 回收（超时腿）✅

- 提交 `sleep 30` 任务但 `timeout=2` → 终态 **failed / exit_code -1 /
  stderr "Job timed out after 2 seconds"**，进程被杀、health `running` 归零，无泄漏
- Lease 闸的 epoch/409 语义已于 Phase 2 六形态实证（stale_lease/lease_required）；
  深租约回收属 Claim/Lease 契约化，按裁定等上游 lb-task/0.2

### V4 · 并发写入冲突阻断 ✅（三形态）

1. 真并发同键抢跑: T0 提交获 job_id `18b2bbb4e826`，running 期 T2 同
   idempotency_key 重投 → **同 job_id 归并，不建新 job**（冲突阻断）
2. 完成后同键重投 → `deduplicated: true` 原快照回放
3. 终态只执行一次: **succeeded / exit 0 / stdout '42\n'**（副作用不重放）

### V6 · 未授权宿主机及外部访问拒绝 ✅（三形态）

- 坏 key → 401 `missing_or_invalid_token`
- 对 key 坏签名 → 401（HMAC compare_digest，不泄露哪一环错）
- 无任何鉴权头 → 401
- 累计 `metrics.rejected=9`（本轮全部 401 计数）；监听面仅 100.99.19.109:8080
  （CR-2 已收，tailscale0 专属）

### V8 · 失败恢复、清理与回滚 ✅

- 超时失败 job 后 health `ok=true / running=0`（失败不拖垮服务、槽位回收）
- 回滚源在位: `/opt/lb-worker/app.py.bak-20261204-preTaskObject` (40896B)
- 白名单收口: `by_cmd` 仅 `python3`，白名单外 tool 在 Phase 2 已实证 400

## V5 · CPU 超额限制（后续补证 2026-12-04 晚）✅

- **CPU 腿实证**: 32 进程（multiprocessing）各 spin 2.5s（需求 80s CPU）→
  墙钟 **2.52s** succeeded；cgroups `cpu.stat` 读数
  **`nr_throttled=24` / `throttled_usec=9,285,257`** —— CPUQuota 2800%（28 核）
  限流实打实触发，超额进程被节流且**任务不死、服务无恙**（限流不致死语义）
- **TasksMax 闸**: 受控 fork 500 子进程任务 succeeded，job 收口后
  `TasksCurrent=1`（闸外零泄漏）
- **内存配额在位**: cgroup 实读 `memory.high=24G / memory.max=26G / pids.max=2000`
- **明示不跑**: 内存打满形态（26G 推向 swap 风暴风险，常驻节点不值当）；
  两次踩坑如实记录: threading 32 线程受 GIL 束缚是串行假打满（读数作废）；
  `mp.Pool.map` 不收 lambda（pickle 报错），改脚本文件经 `python3 -c exec(...)` 提交
- 判定: V5 按「CPU 超额触发限流」实证收口；内存腿以配额在位 + 不打满裁定记录

## 未开两项

| # | 项 | 前置 |
|---|-----|------|
| 1 | 节点断网与重连 | 上线腿已由今日全天在线间接实证；断网/重连需动节点网络，未授权不动 |
| 7 | 独立测试报告与人工审批 | 闸 2 Golden Slice，principal 手里 |

## 签名算法备忘（本次踩坑）

- HMAC key = auth-key 文件内容 **strip 后的 UTF-8**（非原始字节）
- 消息 = `key_id + ":" + raw_body`（key_id 即 key 内容，**有冒号前缀**）
- 实证方法: 节点内跑批（key 不出节点），全程零密钥外泄

## replay

```bash
ssh root@100.99.19.109   # 节点内:
KEY=$(cat /etc/lb-worker/auth-key)
# 签名: hmac_sha256(key, key+":"+body)
# 冒烟: POST /jobs → job_id → GET /jobs/<job_id> → succeeded/stdout
# 全指标: GET /metrics → {total,succeeded,failed,rejected,by_cmd}
```
