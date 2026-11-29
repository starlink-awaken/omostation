---
schema_version: specification/v1
spec_version: 1.0.0
title: 告警总体读数自带源树出处 —— 让 high 告警可判定真伪
bet_id: BET-Y2Q4-T10-370
status: accepted
lifecycle: contract
last-reviewed: '2026-11-29'
owner: governance-team
---

# 告警总体读数自带源树出处

## 1. 问题（实测，非推演）

`bin/panorama/panorama-collect.py` 的 `collect_debt()` 与 `collect_alerts()` 从
`CODE_ROOT/.omo/debt/items/*.yaml` 读债务总体，但读数里**没有任何源树身份**。
读数落到面板与 agent brief 后，下游无从判断这批告警来自哪棵树、那棵树有多旧。

本机实测（2026-11-29，基线官方 main `b2ef19eed`，逐文件按 `_debt_state` 口径）：

| 读数面 | 镜像 `code-main` 实测 | 规范检出实测 |
|--------|----------------------|--------------|
| 债务条目总数 | 128 | 140 |
| 开放债务 | 39 | 45 |
| 开放且 high | 11 | 11（但**构成不同**，见下） |
| 已在仓内终态却仍记为开放 | 2（`DASHBOARD-TEMPLATE-CONTRACT-GAP`、`OMO-DEBT-CONFLICT-MARKER-LONE-BASE-MARKER-INVISIBLE`，后者 high 且已 closed） | 0 |
| 仓内条目在镜像中缺失 | — | 12（其中 8 条仓内为开放态，含 1 条 high） |

两侧「开放且 high」都是 11，是两组不同条目凑成的同一个数：镜像多一条**已闭**的 high
（假阳性），少一条**真开放**的 high（`RUNTIME-PROJECTIONS-STATE-ROOT-NO-WRITER`，假阴性）。
只看计数永远看不出这件事 —— 这正是本 spec 要解决的问题。

根因是运行期 `PANORAMA_CODE_ROOT=~/.local/share/zhixing-dashboard/code-main`，
该克隆停在 `92183b493`（2026-11-25T21:29:49+08:00），落后官方 main **91** 个提交；
其 `origin` 指向本地只读主仓（`/Users/xiamingxing/Workspace`），因此
`HEAD == refs/remotes/origin/main` 恒成立 —— 这只证明**克隆自洽**，不证明**新鲜度**。面板里的
`code_root_health` 已报 `UNAVAILABLE / repository_identity_mismatch`，但该信号与
「这批告警是陈旧的」之间没有任何字段级连接。

同一形状的三个具体缺陷：

1. **总体无出处** —— 告警读数不携带源树身份，无法判定真伪。
2. **条目不可追溯** —— 债务告警只有截断到 50 字的标题，没有 `id` / `path`，
   分诊无法把一条告警对回一个条目。
3. **截断不可见** —— `collect_alerts` 返回 `alerts[:30]`，`collect_debt` 返回 `debts[:15]`，
   但 `high` 统计的是全量，于是「11 条 high」与「列表里只看得见 8 条」并存且无解释。

## 2. 设计

### 2.1 新增源树身份观测

`collect_debt_source_observation(code_root=None)` —— 沿用仓内既有字段出处约定
（见 `tests/unit/test_panorama_field_provenance.py` 与
`_collect_workspace_hygiene_observation`）：`status` / `value` / `source_digest` /
`observed_at` / `last_attempt_at` / `last_success_at` / `error_class` / `provenance`。

`value` 只陈述可自证的事实：

| 字段 | 含义 |
|------|------|
| `root` | 债务总体所读的树根 |
| `head_oid` / `head_committed_at` | 该树的 HEAD 与其提交时间 |
| `origin_url` / `origin_kind` | `official_github` / `remote_other` / `local_path` / `none` |
| `local_origin_main_oid` | 该树自己的 `refs/remotes/origin/main` |
| `tracking_ref_authoritative` | 仅当 `origin_kind == official_github` 且跟踪引用存在时为真 |
| `tracking_ref_basis` | `upstream_main` / `local_mirror_only` / `absent` |

**判据纪律**：`local_path` 形态的 origin 下，跟踪引用与 HEAD 的一致是**自指**的，
因此 `tracking_ref_authoritative` 必须为假 —— 读数不得把自洽说成新鲜。

### 2.2 告警与债务投影携带出处

- `collect_debt()` 增加 `source`（同一份观测）与 `hidden`（被 `[:15]` 截断掉的条数）。
- `collect_alerts()` 的债务类告警增加 `debt_id` / `debt_status` / `debt_path`；
  返回值增加 `source`（源树身份）与 `hidden`（被 `[:30]` 截断掉的条数）。
- 观测按树根缓存（同一进程内只读一次 git），避免重复 git 调用。

### 2.3 agent brief 的分诊动作带出处

- brief 顶层增加 `debt_source`。
- `triage-high-alerts` 的 detail 带上总体出处（树根 + HEAD 短哈希 + 提交日期）；
  当跟踪引用不自证时，追加一句「该树的跟踪引用只镜像自身，新鲜度未证」。

## 3. 非目标（硬边界）

- 不改 `collect_code_root_health()` 的身份闸门语义 —— 它是对的，缺的是**总体读数**的出处。
- 不做机器级重锚（`code-main` 刷新、launchd plist 改写）—— 属 principal 窗口。
- 不改治理占比判据面（`GOVERNANCE_CEILING` / `WARN_THRESHOLD`）。
- 不改他人债条的 `lifecycle_state` / `severity` / `weight` / `evidence_refs`。

## 4. 验收

- `collect_debt_source_observation()` 在 git 读失败时返回 `status=UNKNOWN` 且
  `value=None`（不编造），在本地路径 origin 下 `tracking_ref_authoritative` 为假。
- 债务告警条目带 `debt_id`；`hidden` 等于总体减截断上限（告警 30、债务列表 15 各报各的）。
- brief 的 `triage-high-alerts` detail 含源树出处。
- 宿主资产镜像与仓内源逐字节一致（既有镜像守卫不回归）。
- 新增单测覆盖上述各条，既有 panorama 单测不回归。
- 本次读出的陈旧总体本身要成为可查的债：新条目
  `.omo/debt/items/PANORAMA-DEBT-POPULATION-SOURCE-STALE.yaml` 经 OMO broker 落地，
  且 `.omo/_truth/registry/debt.yaml` 的 `seed_items` 恰好登记一次
  （登记一条债是两个物理落点，一次命令动两处，手工再补即造重复）。
