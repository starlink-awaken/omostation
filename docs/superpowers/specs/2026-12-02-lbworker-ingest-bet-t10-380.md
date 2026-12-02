---
schema: md/v1
schema_version: specification/v1
bet_id: BET-Y2Q4-T10-380
spec_version: 1.0.0
status: accepted
lifecycle: spec
owner: governance-team
last-reviewed: "2026-12-02"
accepted: "2026-11-25 principal 逐项授权 CR-1(a) + 2026-12-02 节点恢复可达"
title: lb-worker 入仓登记 (CR-1a) + CR-2 收紧形态同步入册
created: "2026-12-02"
---

# BET-Y2Q4-T10-380: lb-worker 入仓登记

## 背景与问题

T279 CR-1(a) 授权: 取回 app.py 入仓登记为服务面。2026-12-02 节点
恢复可达 (up 23h), CR-2 (绑 tailscale0) 已先行完成, 本 BET 将
app.py + 收紧后 unit 入仓。

## 方案

ops/compute-i9-01/lb-worker/ 目录: app.py (原样取回 981 行) +
lb-worker.service (CR-2 后形态) + README (运行态/回滚/登记面关联)。

## 验收标准

1. 三文件在档, python3 -m py_compile app.py 通过。
2. README 含 CR-2 回滚命令与登记面关联。
3. 台账 T380 由 safe-insert 落位。

## 非目标

- 不做 Phase 2 契约改造 (TaskEnvelope/Claim/Lease)。
- 不做 CR-3 rootless 迁移 (授权在手, 独立执行)。

## Decision Log

| # | 分叉 | 裁定 | 理由 |
|---|------|------|------|
| 1 | 入仓路径 | ops/compute-i9-01/lb-worker/ | 自描述 + 好整份 revert (CR-4 同判据) |
| 2 | unit 形态 | CR-2 收紧后 | 入仓即生产形态, 镜像不落后现实 |
