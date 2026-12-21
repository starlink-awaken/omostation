---
schema_version: specification/v1
spec_version: 1.0.0
title: BET-Y2Q4-T10-382 specification
bet_id: BET-Y2Q4-T10-382
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-02
---



# Studio LAN 地址来源核对与登记

## 目标

在 work-agent 仓库现有单位 Studio 地址待办中，完整列明 `unit-studio-01` 的冲突地址记录、各自来源/语义和未决事项；不把观测值误写成稳定地址。

## 已知来源与边界

- work-agent `config/machine-anchors.json`：`192.168.77.112` 为既有 primary 声明。
- fleet-ops `inventory/hosts.toml`：`192.168.77.112` 为 `ip`，`192.168.77.203` 与 `192.168.77.200` 出现在 `lan_ips`；这些字段不证明 DHCP 保留或静态分配。
- `~/.config/aictl/services.yaml`：`192.168.77.110` 为 `unit_studio` 的 `direct_host` 声明。
- work-agent `tasks/PROGRESS.md` 的 2026-12-01 实测记录：主机名 `unit-mac-02` 当时观察到 `192.168.77.200`。此观测不证明稳定性。

最终修改前须重读当前工作树中的这些来源，若值或语义已有变化，以当前证据为准并停止任何扩大范围的推断。

## 允许改动

仅更新 work-agent 的 `tasks/USER-ACTIONS.md` 中现有单位 Studio 地址登记条目；如原条目已不存在，则不新增平行条目，先检查是否已有等价替代项并在 Bet 记录中说明。

## 禁止事项

- 不改 fleet-ops 的 `inventory/hosts.toml`、work-agent `config/machine-anchors.json`、`aictl` 配置、机器网络/DHCP/SSH/Tailscale 设置。
- 不把 `192.168.77.200` 或任何冲突值宣称为稳定 LAN 地址。
- 不对外连接/探测网络，不在未授权设备上执行命令。
- 不提交、不推送。

## 验收标准

1. 待办逐项记录 `.110`、`.112`、`.203`、`.200`，每项标明记录来源及语义；`.200` 明确是 2026-12-01 观察值而非稳定分配证明。
2. `unit-studio-01` / 观察到的主机名 `unit-mac-02` 的身份表述不混同；待确认事项保留为未决，不给出未经证实的唯一地址结论。
3. 写面严格限于上述现有待办条目；其他 SSOT 与运行配置零变更。
4. 在 work-agent 当前检出上运行适用的文档/合同检查，结果通过；若现有工作树状态使结果无法归因，记录具体限制而不声称通过。
