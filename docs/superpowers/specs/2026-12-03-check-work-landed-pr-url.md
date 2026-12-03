---
schema_version: specification/v1
spec_version: 1.1.0
title: BET-Y2Q4-T10-389 specification
bet_id: BET-Y2Q4-T10-389
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-03
---

# check-work-landed 的 GitHub PR URL 识别

## 目标

修复 `bin/gac/check-work-landed.py` 对 GitHub pull-request URL 的提取，使已合并 PR 的 URL 能作为落地凭证；为 URL、`#N` 与 `PR #N` 形式补回归测试。用旧 workflow run 中的 PR #5553 URL 作真实证据核实，不改写历史 run 记录。

## 根因与范围

当前 `PR_RE` 只匹配 `#<number>`，而旧 run 的 evidence 引用 `https://github.com/starlink-awaken/omostation/pull/5553`；URL 中没有 `#`，故该 PR 没进入 landing lookup，已合并 PR 被误报 blocking。URL 自带 owner/repo，不能丢弃并把同号的其他仓库 PR 当成本仓凭证。因此只接受 owner/repo 与当前 workspace `origin` GitHub remote 一致的 URL；其他仓库的 URL 不作为本仓落地引用。`#<number>` / `PR#<number>` 的既有全局编号行为和 SHA 提取及 `_refs_landed` 判据保持不变。

## 范围扩展授权

2026-12-03，用户明确授权修订此前的 no-commit/no-push 边界，并在规格修订后继续完成选择性 commit、push 与 PR 创建，以及可审计的运行证据。此授权不包含合并 PR；`merged_reachable_commit` 只有在用户另行授权合并且合并可验证后才能成立。历史 workflow run、历史 evidence 与历史授权均不得修改。

## 允许改动

- `bin/gac/check-work-landed.py`：PR 引用提取规则。
- `tests/test_gac/test_check_work_landed.py`：URL、仓库作用域和既有引用形式的回归测试。
- `docs/plans/3y-bet-ledger.yaml`：BET-389 的范围、规格绑定、完成证据与写面登记。
- 本规格、执行计划、workflow waiver 记录及 BET-389 复盘。

## 禁止事项

- 不修改任何历史 run YAML/JSON/evidence；不伪造或追加历史授权。
- 不改 `check-work-landed` 的既有裸 PR 编号、SHA、窗口或 blocking 判据。
- 不改 `check-governance-ratio` 的阈值、分母、豁免或数据入口。
- 不改 bin quota 基线、不删除/迁移任何脚本。
- 不扩大到 BET-382/383/388 的交付，不合并 PR。

## 验收标准

1. `/pull/5553` 只在 URL owner/repo 等于 workspace `origin` repo 时提取为 `pr:5553`；其他仓库的 URL 不成为本仓落地凭证。
2. 既有 `#521` / `PR#522`、issue-number handling 与 SHA 判据继续通过；URL-backed merged PR 不再假 blocking，genuinely unlanded SHA 仍 blocking。
3. 使用当前 `origin/main` 核实 PR #5553；不编辑历史 run 记录。
4. 当前 CLI canary、fresh receipt、replay 和 cleanup 的实际命令、时间、退出状态与结果摘要写入 BET-389 复盘；不得把本地 CLI canary描述成生产部署。
5. 仅提交 BET-389 登记的文件；push 当前隔离分支并创建 PR。commit、push、PR 均不等同于 merge。
6. 不合并 PR；BET 完成矩阵若仍要求 `merged_reachable_commit`，在取得单独合并授权并提供可达证据前保持未完成。
