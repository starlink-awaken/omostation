---
schema: md/v1
schema_version: report/v1
status: active
lifecycle: receipt
owner: governance-agent
last-reviewed: 2026-12-03
type: closeout-receipt
bet_id: BET-Y2Q4-T10-385
title: BET-Y2Q4-T10-385 收口收据 —— GAC-BOOTSTRAP 债第一批
---

# 收口收据 — BET-Y2Q4-T10-385 (2026-12-03)

> 主交付 PR: #5736 (squash c5f615e49, 2026-12-03 09:23 入 main)。
> 基线: main@2e111acdd → 交付 7 笔 (5 lane 笔 + 2 CI 修复笔)。

## live_canary — 宿主面双服务活性 (2026-12-03 09:4x 实测)

```
$ launchctl list | grep -E 'cross-domain-trend|predictive-governance'
-	0	com.omostation.cross-domain-trend
-	0	com.omostation.predictive-governance
```

- 注册于 gui/501, exit status 0; interval 21600s (6h), run_at_load=false。
- kickstart 首跑日志双落:
  - `~/.local/log/cross-domain-trend.log` — governance 域
    `insufficient_data` (新投影无历史, 诚实报数, 非错误)
  - `~/.local/log/predictive-governance.log` —
    `insufficient_history: 1 < 5` (同上)
- `gen-service-configs.py --check` → **0 drift (80 launchd services)**
  (合入前 2 drift: 两 plist 缺席 —— 本批补装后消)。

## fresh_receipt — 门禁读数 (main@c5f615e49 复核)

- `gac-bootstrap.py --json` plane_coverage: **violations 7 → 1**
  (组A 两条经第六平面「launchd 已装机」消解; 组B 三条 + documents_domain_jobs
  撤登记转 orphan 不再入判; 余 ci-local-fast 一条, manual 豁免机制显式 non_goal)
- `launchd` plane: `{paths: 20, available: true}` (本机 49 个 enabled+launchd
  服务中 20 个 .py entrypoint)
- `tests/unit/test_gac_bootstrap_layers.py` — **21 passed**
  (含 launchd 三件套 + 变异钉「拆掉 services.yaml 读取接线当场红」)
- `tests/unit/test_writeplane_root_pin.py` — **16 passed**
  (SPEC_MARKER_READINGS `_truth` 162→163 订正, SERVICES_REGISTRY 新站点)
- PR #5736 CI: 17 pass / 0 fail (interface-check 6m4s 转绿)
- `check-ci-surfaces.py` — ✅ CI 平面干净 (无新增 trigger-drift)

## cleanup — 清理面

- worktree `ws-bet-t385-gac-plane` + 分支: 由 `gac-worktree.sh merge` 于合并时
  一体释放 (2026-12-03, 输出「✅ worktree 释放 / ✅ claim 已清」)。
- 主仓工作树: 无本 BET 残留 (squash 单提交入 main, 主仓 ff 到位)。
- host 侧: 两 plist 是**交付物本体** (非残留), 由 services.yaml #5710 声明
  驱动, gen-service-configs --check 0 drift 即其治理凭证。

## replay — 重放可复现

全部判据可在任意 canonical 完整检出 (submodule init 后) 复现:

```
uv run --with pyyaml python bin/gac/gac-bootstrap.py --json   # violations=1
uv run --with pyyaml python bin/mof/gen-service-configs.py --check  # 0 drift
uv run --with pyyaml --with pytest-timeout pytest tests/unit/test_gac_bootstrap_layers.py -q  # 21 passed
uv run --with pyyaml --with pytest-timeout pytest tests/unit/test_writeplane_root_pin.py -q   # 16 passed
```

宿主面: `launchctl list | grep projection-fullrefresh` 同族方式可验双服务。
CI 等价环境 (Linux) launchd 平面 `available:false` 降级 device_unavailable
(设计行为, 见 spec「宿主域缺席降级」节)。

## 非目标与遗留 (显式)

- 层3 入口判据修正 (库豁免/顶层执行/test_* 剔除) —— GAC-BOOTSTRAP 债后续批次
- 层6 manual 豁免机制 (ci-local-fast 的 make 通道) —— 另批
- writeplane spec §1 其余四桶读数滞后 (103/78/62/50 vs 实际 94/71/60/45)
  —— 既有账面债, 已在 spec 注记定性
