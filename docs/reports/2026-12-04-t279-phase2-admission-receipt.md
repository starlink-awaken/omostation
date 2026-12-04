---
schema: md/v1
schema_version: report/v1
status: active
lifecycle: receipt
owner: governance-agent
last-reviewed: 2026-12-04
type: phase2-progress-receipt
bet_id: BET-Y2Q4-T10-279
title: BET-Y2Q4-T10-279 Phase 2 进度收件 —— 本仓侧 TaskObject admission 闭环 (两增量)
---

# Phase 2 进度收件 — T279 本仓侧增量 (2026-12-04)

> 范围: Phase 2「复用 OMO TaskEnvelope/Claim/Lease」的**本仓侧已完成增量**。
> 不声称 T279 完成 —— Phase 3 八项验证与 Golden Slice 人工验收 (闸 2) 未开,
> 台账保持 in_progress。

## fresh_receipt — 本仓侧交付与读数

- **CR-1a 入仓镜像**: `ops/compute-i9-01/lb-worker/` (app.py 981→1050 行 + unit + README)
- **第一增量 (#5783)**: `POST /tasks` TaskObject v1.0 admission —— 校验对齐
  `projects/runtime/src/runtime/taskobject_adapter.py` (id/intent/target.service/tool
  必填 + intent ∈ {run,query,control,custom}), 转换后落回 `/jobs` 同一守卫/
  白名单/幂等/并发链; 签名对原始信封字节验 (格式与鉴权解耦)
- **第二增量 (#5784)**: E2E 实证修复 —— 信封顶层租约三字段
  (epoch/lease_id/lease_expires_at) 透传 + data_class 安全默认 public

## live_canary — 节点端到端实测 (2026-12-04, compute-i9-01)

| 形态 | 结果 | 证明 |
|---|---|---|
| 坏 intent | 400 invalid taskobject | 转换校验活 |
| 合法信封无 token | 401 unauthorized | auth 闸不放宽 |
| 带 token 无租约 | 409 lease_required | lease 闸不放宽 |
| 白名单外 tool (echo) | 400 cmd not allowed | 白名单闸不放宽 |
| 带租约信封 python3 真执行 | **202 → succeeded → stdout 'taskobject'** | 全链闭环 |
| 同 idempotency 重投 | **200 原结果幂等回放** | 幂等链复用 (不重放副作用) |

节点部署: `/opt/lb-worker/app.py` (回滚源 `app.py.bak-20261204-preTaskObject`);
rootless 栈 (CR-3 已收) 上 root 运行; health `taskobject_admission: true`。

## Claim/Lease 契约化路线裁定 (侦察结论)

- lb-worker 系**舰队级组件**: bot-01…04 全跑同款 `/opt/lb-worker/app.py`
  (work-agent 私有上游); 上游已有 **lb-task/0.2 P1 协议演进**在跑 (第二十三轮锚点实证)
- 裁定: 深契约化是**跨仓对齐活** —— 本仓单侧推 = 自造协议分叉 (反指标);
  正路 = 等上游 0.2 契约面稳定后, 本仓适配层按 0.2 收口
- 本仓侧 admission 面已闭环 (上述两增量), 不阻塞 Phase 3 验证面准备

## cleanup — 过程透明

1. 第一版分支序位 bug (Pyright unbound 抓出) —— 重排修复后才部署
2. staged 区三次并发污染 (debt.yaml/README 混入) —— 逐次清干净单文件过钩
3. E2E 是唯一可信验收: 仓内 6 PASS 校验矩阵全绿仍漏了租约透传缺陷 ——
   第四形态实测才暴露 (教训同 pitfalls「变异反证是唯一手段」族)

## replay

```bash
# 仓内校验矩阵
python3 -c "import ast; ast.parse(open('ops/compute-i9-01/lb-worker/app.py').read())"
# 节点三闸 + 全链 (需节点 auth-key)
curl -s http://100.99.19.109:8080/health | python3 -m json.tool | rg taskobject
# 详录: ops/compute-i9-01/lb-worker/README.md「Phase 2 第一增量」节
```
