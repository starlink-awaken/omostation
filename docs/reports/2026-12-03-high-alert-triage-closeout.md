---
schema: md/v1
status: completed
lifecycle: receipt
type: closeout-receipt
owner: governance-agent
last-reviewed: 2026-12-03
bet_id: BET-Y2Q4-T10-391
---

# 收口收据 — BET-Y2Q4-T10-391 (2026-12-03)

> 主交付 PR: #5768（分支 `agent/governance-agent/high-alert-triage-t390`），squash 合并为
> `git://origin/main@d0fff917706ec8db520ea9f222ed0d9a74680bd3`（合并时刻 2026-12-03T09:40:27Z，
> CI 18 项全绿：15 pass / 3 skipping / 0 fail）。
> 交付面 = 口径规格 + 分类结论报告 + 机器可读证据面；本 BET **不改任何实现**。

## fresh_receipt — 判据读数（canonical HEAD `92b6bf8f3`）

- **12 条 high 债务逐条定案**：**A=4**（真债·当前红）/ **B=6**（真债·当前绿）/
  **C=0** / **D=2**（硬件·权限·观测窗口）/ **E=0**。
  - A 类：仓根 brief 240.8h 未更新 · 治理占比门 43.68% > 40% · 镜像克隆 `FETCH_HEAD`
    187.2h 未更新 · mini 备份 `EPERM`。
  - B 类 6 条里，**SC-1 的绿来自排除而非修复**（详见 live_canary）。
  - D 类 2 条：4.1T 盘当前不在任何一台主机上挂载 ⇒ 掉线频次与热层备份状态**无法观测**，
    按规格约束**不记绿**。
- **48 条可复跑 check**（16 个 check 组：AB-1/PM-1/AS-1/DB-1/DB-2/DI-1/SC-1/RA-1/
  SD-1/VV-1/GR-1/RP-1/HW-1/HW-2/MB-1/CI-1），每条带 `command` + `reading` +
  `observed_at`；另有 **2 段 `revisions`**（基座改判）与 **13 条 `superseded_readings`**。
- **检出级 `make gac-local-gate` 红 3 条**（`check-work-landed` / `check-governance-ratio`
  / `check-evidence-freshness`）；共享主工作树另多 1 条红（`debt-integrity-check`），
  成因是并发 agent 的 staged 删除、**不是检出级缺陷**（干净检出实测为绿）。
- **台账 lint**：唯一 ERROR 落在**他人**条目 `BET-Y2Q4-T10-390` 的 `non_goals[2]`
  （未加引号的冒号），该行在 `origin/main` 上已存在 ⇒ 预存，非本 diff 引入。

## live_canary — 真数据消解对照

本 BET 不做修复，「消解」指的是**把混在一起的东西拆开并让读数可复现**。

| 项 | 分诊前 | 分诊后 |
|---|---|---|
| 12 条 high 债务的形态 | 混在一张清单里，只有 severity 一个维度 | 5 类定案，每类挂处置归属 + ≥1 条可复跑 check |
| 告警总体的读数 | 39/11（冻结镜像克隆，187.2h 未更新） | 50/12（权威面，HEAD `92b6bf8f3`），并记录 M1/M2 两个陈旧装置 |
| SC-1 的绿 | 以为是 `#5764` 修好了漂移 | **绿来自 `generate: false` 排除**：强制回比较面直测三条全部 `equivalent=False`（字段差异 4 项全在）；门禁打印的分母 82 vs 实际比较面 18（**4.5 倍**） |
| SC-1 的真修复路径 | 无从判断 | 同一注册表内六条 `resident.*` 兄弟（`runtime_root: install` + `environment{PATH, OMOSTATION_STATE_ROOT}` + 绝对 `outputs`）已 `equivalent=True` ⇒ 现成写法可抄 |
| RA-1 的误标面 | 「3 条 `bet_id` ≠ 文件名」（错） | 实测 **0**；真实缺口是 **268/642 条无 `bet_id` 键**（判据永远不判）+ 未登记的 `bet:` 别名 **51 条**（判据不可见）+ 8 个 retro 文件名不是台账 BET-ID |
| 跳过杠杆的行号引用 | `:1099-1101`（偏 2 行） | 三个基座（`72595d6f4`/`92b6bf8f3`/`origin/main`）实测为 `:1101-1102`，已全文订正并记入第 13 条 `superseded_readings` |

## diff — 交付面差异

合并提交 `d0fff917706ec8db520ea9f222ed0d9a74680bd3` 相对 `origin/main` 的父提交：

```
docs/plans/3y-bet-ledger.yaml                      |  80 +++-
docs/reports/2026-12-03-high-alert-triage-evidence.json | 477 +++++++++
docs/reports/2026-12-03-high-alert-triage.md       | 237 +++++
docs/superpowers/specs/2026-12-03-high-alert-triage.md | 125 +++++
4 files changed, 918 insertions(+), 1 deletion(-)
```

唯一一处删除是台账 `meta.total_bets` 的 `635 → 636`（本 BET 自身登记）。**无任何实现面改动** ——
没有改 `bin/`、没有改 `projects/omo` / `projects/ecos` 子模块内容、没有改 launchd 排班、
没有新增 CI workflow、没有新增第二个 dispatcher。

收口腿（第二个 PR）在此基础上追加 3 个文件：retro
`.omo/_knowledge/retros/BET-Y2Q4-T10-391.md`、本收据
`docs/reports/2026-12-03-high-alert-triage-closeout.md`、台账条目（`status: done` +
`completion_evidence` 矩阵）。

## rollback — 回滚路径

本 BET 无运行时副作用，回滚只需撤销文档面：

```bash
# 工程腿（已合并）
git -C ~/Workspace revert --no-commit d0fff917706ec8db520ea9f222ed0d9a74680bd3
# 收口腿（retro + 收据 + 台账 done/evidence）
git -C ~/Workspace revert --no-commit <closeout-pr-merge-sha>
```

回滚代价与正向代价对称：4+3 个文档文件、台账少一条 BET、`.omo/_knowledge/retros/` 少一份 retro。
**不涉及任何需要迁移/回滚的运行时状态**（未装 plist、未改 launchd、未改 mini 的 crontab 与 TCC），
故无需按运行态回滚预案执行。

## cleanup — 过程事件与清理（全程透明）

1. **基座三变、两次改判**：`72595d6f4`（07:18，SC-1 绿 B）→ `67064852d`（07:45，SC-1 红 A）
   → `92b6bf8f3`（09:05，SC-1 绿 B）。改判入账于证据面 `revisions`，不覆盖历史读数。
2. **自查纠错三处**（均写入 `superseded_readings` / 改判记录，不静默改写）：
   ① RA-1「3 条不一致」是测量伪影，撤回；② 兄弟条目计数由三条订正为**六条**；
   ③ 共享主工作树的第 4 条红由「检出级缺陷」改判为「并发 agent 的 staged 删除」。
   ④ 收口腿复核时发现跳过杠杆的行号引用偏 2 行（`:1099-1101` → `:1101-1102`），
   已全文订正并作为第 13 条 `superseded_readings` 入账。
3. **契约摩擦**：`WORK_PACKET_SOURCE_DRIFT` —— 台账条目在 run 启动后被修订，
   run 绑定的 work packet 与当前投影不再一致。处置顺序是**先合并 PR #5768**
   （让 ledger/spec 与 `origin/main` 逐字节一致）→ `refresh-packet` 重绑
   （包哈希 `sha256:49bdf3b3…` → `sha256:468b5608…`）→ claim →
   写 retro/回执，不是绕开契约。
4. **共享主工作树残留清理（已执行）**：canonical `docs/plans/3y-bet-ledger.yaml` 里留有本会话早期
   一版 T10-391 的未提交插入（77 行 + `total_bets` 计数，已被合并入 main 的正式版本取代）⇒
   合并后按**路径定点**丢弃（`git restore -- docs/plans/3y-bet-ledger.yaml`），
   该工作树上其他会话的在途改动（evolution-proposal JSON、`debt.yaml`、scene-history 文件、
   task-center INDEX、脏子模块等）**一律未触碰**。丢弃前的完整 diff 备份在
   `/tmp/t391-canonical-ledger-stale.patch`。
5. **本会话不改实现面**：未动 `projects/omo` / `projects/ecos` 子模块内容、未动 launchd
   排班、未动 mini 的 crontab 与 TCC 权限、未新增 CI workflow、未执行任何真实发布或迁移。
6. **未自签豁免**：CI 红灯一律按预存分诊，未使用 `SWARM_ESCAPE_ID` 逃生口。

## replay — 复现路径

```bash
# 分类结论（12 条 / 5 类）
sed -n '/^## 0\./,/^## 1\./p' docs/reports/2026-12-03-high-alert-triage.md

# 证据面（48 条 check，每条自带 command + reading）
python3 -c "import json;d=json.load(open('docs/reports/2026-12-03-high-alert-triage-evidence.json'));\
print(len(d['checks']),'checks |',len(d['superseded_readings']),'superseded |',len(d['revisions']),'revisions')"

# SC-1 的排除杠杆（绿从哪来）
sed -n '1101,1102p' bin/mof/gen-service-configs.py          # if not svc.get("generate", True): continue
python3 bin/mof/gen-service-configs.py --check                # ✅ 0 drift (82 launchd services)

# 「缺席即绿」家族（4 条门禁在 CI 上没有输入）
sed -n '364p' .github/workflows/gac-gate.yml                  # compgen -G '.omo/_delivery/evidence-smoke/*.json'
```

- 分类口径与三条硬约束：见契约
  [`docs/superpowers/specs/2026-12-03-high-alert-triage.md`](../superpowers/specs/2026-12-03-high-alert-triage.md)。
- 逐条结论与证据索引：见
  [`docs/reports/2026-12-03-high-alert-triage.md`](./2026-12-03-high-alert-triage.md)。
- 复盘：见
  [`.omo/_knowledge/retros/BET-Y2Q4-T10-391.md`](https://github.com/starlink-awaken/omostation/blob/main/.omo/_knowledge/retros/BET-Y2Q4-T10-391.md)。
- 延后清单（10 条，含原因、延后到的面、为什么现在不能动）：见报告 §6。
