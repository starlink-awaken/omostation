---
schema: md/v1
status: active
lifecycle: history
owner: governance-agent
last-reviewed: 2026-11-29
type: report
bet_id: BET-Y2Q4-T10-374
title: BET-Y2Q4-T10-374 closeout — 宿主探针命令形状守卫
---

# BET-Y2Q4-T10-374 收口收据

工程腿 = PR #5705 squash `4452b514ed5a886331ccc8b90f6c2aab68d033f7`（5 件：
`bin/panorama/assets/host/refresh.py.asset`、`tests/unit/test_zhixing_host_probe_cli_shape.py`、
`.github/workflows/governance-check.yml`、`docs/superpowers/specs/2026-11-29-host-probe-cli-shape.md`、
`docs/plans/3y-bet-ledger.yaml`）。
本文件是 completion-evidence-matrix/v1 的 diff / rollback / tests / fresh_receipt / live_canary /
replay / cleanup 七项载体。

**闭包权限声明**：本轮**没有闭任何在册债条**，未改动任何他人在册债条的 `lifecycle_state` /
`gate_level` / `severity` / `weight` / `evidence_refs`；未改门禁阈值；未动治理占比判据面
（`GOVERNANCE_CEILING` / `WARN_THRESHOLD` / `GOVERNANCE_*`）；未动机器级 launchd / crontab；
本轮**未执行任何真实发布或真实迁移**；资产改动**未下发到宿主**（需下一次宿主同步才生效）。

## 交付面

| 件 | 内容 |
|---|---|
| `bin/panorama/assets/host/refresh.py.asset` | `probe_scheduler()` 去掉目标脚本不存在的 `--json` 旗标（`--check` 本身已输出同形状 JSON，读数形态不变） |
| `tests/unit/test_zhixing_host_probe_cli_shape.py` | 5 例形状守卫：用 AST 扫 `bin/panorama/assets/**/*.py.asset` 里对**仓内脚本**的命令列表字面量，逐条起真实子进程跑目标脚本 `--help`，用 usage 文本核对每个旗标；另钉「scheduler 探针命令串不含 `--json`」与扫描器自证 |
| `.github/workflows/governance-check.yml` | 该守卫接入 CI 白名单（§7「判据不被任何 CI 路径跑 = 不存在」） |
| `docs/superpowers/specs/2026-11-29-host-probe-cli-shape.md` | 规格：缺陷背景、机械扫描结论、硬不变量、明确不做、验收条款（含变异验证） |
| `docs/plans/3y-bet-ledger.yaml` | 台账条目 `BET-Y2Q4-T10-374`（含 `accepted_specifications` 绑定） |

## live_canary —— 真机读数

量具 = 资产里那条命令本身（`cd <repo root>` 执行）：

| 时刻 | 命令 | rc | 读数 |
|---|---|---|---|
| 修复前 | `python3 -B bin/scheduler-compile.py --check --json` | **2** | `scheduler-compile.py: error: unrecognized arguments: --json` |
| 修复后 | `python3 -B bin/scheduler-compile.py --check` | **0** | `{"ok": true, "drift_count": 0, "orphan_count": 0, "known_orphan_count": 8, "launchd": {...}}` |

**读数含义**：修复前探针在 argparse 处就死了 ⇒ `bounded_probe()` 捕获后返回错误标记，
scheduler 那一格**永远「没测成」**（既不是 DEGRADED 也不是 OK）；修复后拿到的是含 `ok` 键的
JSON，读数形态与预期一致（`state` 由 `obj["ok"]` 推出：OK / DEGRADED）。

**读数形态不变**：修复只去掉一个**不存在**的旗标，未加任何新输出、未改探针语义
（超时/重试/缓存一律未动）。宿主态数字（`drift_count=0` 等）在本收据里**不作断言** ——
它随宿主变化，不是不变式。

## tests —— 用例与变异对照

```
uv run --with pyyaml --with pytest --with pytest-timeout --python 3.13 \
  python -m pytest tests/unit/test_zhixing_host_probe_cli_shape.py -q
→ 5 passed

uv run --with pyyaml --with pytest --with pytest-timeout --python 3.13 \
  python -m pytest tests/unit/test_zhixing_gantt_brief_asset_contract.py -q
→ 2 passed （既有资产契约用例无回归）

uv run --with pyyaml python bin/plan/bet-ledger.py lint
→ OK -- 622 bets, 17 tracks, no errors
```

**资产面邻近门禁（本地复跑，无回归）**：

```
uv run --with pyyaml --with pytest --with pytest-timeout --python 3.13 python -m pytest \
  tests/unit/test_panorama_gate_projection.py \
  tests/unit/test_scheduler_collector_registry_root.py \
  tests/unit/test_zhixing_external_root_contract.py -q
→ 90 passed
```

**变异验证**（守卫生效性）：

| 变异体 | 实测 | 被谁抓住 |
|---|---|---|
| 资产命令改回 `bin/scheduler-compile.py --check --json` | **2 failed / 3 passed** | usage 文本守卫 + 「回归钉住」用例 |
| 复原 | 5 passed | — |

变异在交付树内做后逐字节复原；两条用例抓住的是同一缺陷的两侧 ——
一条问「目标脚本接受吗」，一条问「那个想当然的旗标还在吗」。

## diff —— 交付面与量级

```
.github/workflows/governance-check.yml             |  14 ++
bin/panorama/assets/host/refresh.py.asset          |   6 +-
docs/plans/3y-bet-ledger.yaml                      |  73 +++++++-
docs/superpowers/specs/2026-11-29-host-probe-cli-shape.md | 109 +++++++
tests/unit/test_zhixing_host_probe_cli_shape.py    | 205 +++++++++++++++++++++
5 files changed, 405 insertions(+), 2 deletions(-)
```

**台账 diff 量级对拍**：`spec-init` 入库时曾把整个 `3y-bet-ledger.yaml` 走了一遍 yaml dump，
diff 涨到 **1330 行**（大量与本轮无关的旧条目被重新折行）。已改为「取回原文件 + 只插入
新增条目块 + 数据等价校验」（逐条 bets 相等、其余顶层键相等、`meta.total_bets` 621→622
单点改），最终 diff 收敛到 **+73/-1**。

## rollback —— 回退路径

- 资产侧：把 `probe_scheduler()` 的命令串改回 `[..., "--check", "--json"]` 即可回到旧读数面
  （旧读数面是「没测成」，不是更坏的状态 —— 回退不会引入新的错误结论）。
- 守卫侧：删除 `tests/unit/test_zhixing_host_probe_cli_shape.py` 并从
  `.github/workflows/governance-check.yml` 的白名单里移除该行（两处需同时回退，否则 CI
  会因文件缺失而红）。
- 台账侧：`BET-Y2Q4-T10-374` 条目的 `status` / `completion_evidence` 是纯状态面，
  回退不影响任何运行时行为。

## replay —— 复现路径

```bash
# 1. 缺陷复现（修复前的命令串）
python3 bin/scheduler-compile.py --check --json        # → error: unrecognized arguments: --json, rc=2

# 2. 修复后读数
python3 bin/scheduler-compile.py --check                # → {"ok": true, ...}, rc=0

# 3. 守卫自证
python3 -m pytest tests/unit/test_zhixing_host_probe_cli_shape.py -q     # → 5 passed

# 4. 变异对照（把资产命令改回带 --json）
#    → 2 failed（usage 文本守卫 + 回归钉住）
```

## cleanup —— 清理面

- 交付树内无残留：变异验证的改动已逐字节复原（`git diff` 干净，除本轮交付的 5 件）。
- 无临时文件、无后台进程、无锁残留；workflow run
  `20261129T063948Z-bet-execution-98a08200` 在 closeout 后置终态。
- worktree `ws-probe-cli` 在收口 PR 合并后由 `gac-worktree.sh release` 释放。
- **未下发宿主**：资产改动需下一次宿主同步才生效（机器级动作，留给 principal）。

## 已知边界（如实入账）

1. 守卫只覆盖**仓内脚本**：资产里还有 `/opt/homebrew/bin/*`、`~/.local/bin/*`、
   `/usr/local/bin/*` 等外部目标，判据无法离线核对，不在本轮判据内。
2. 只覆盖「命令列表字面量」形态的调用；拼装/变量形态的命令不在判据面内。
3. 读宿主态的那条用例（`--check` 输出含 `ok` 键）对**无 PyYAML 或无 launchd 的检出**
   自动 skip —— 宿主态差异不得让用例变红，但那种检出上这条读数形态无人验证。
4. 判据面只覆盖 `bin/panorama/assets/**`，不覆盖 `bin/` 其他目录里的命令串。
5. 修的是**一处**坏调用 + **一条**连接，不是把所有资产命令串一次性清干净
   （本仓机械扫描的三处仓内调用已全部核对为绿）。
6. 资产改动**未下发到宿主**，看板上的 scheduler 格要等下一次宿主同步才会拿到真读数。
