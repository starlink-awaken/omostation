---
schema_version: specification/v1
spec_version: 1.0.0
title: 宿主探针命令形状守卫 —— 让资产里的 CLI 调用真的能被目标脚本接受
bet_id: BET-Y2Q4-T10-374
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-11-29
---


# 宿主探针命令形状守卫

台账：`docs/plans/3y-bet-ledger.yaml` `BET-Y2Q4-T10-374`

## 背景

### 一个探针调了目标脚本不存在的旗标

`bin/panorama/assets/host/refresh.py.asset:513` 的 `probe_scheduler()`：

```python
obj = json.loads(_run_cmd([PYTHON, "-B", "bin/scheduler-compile.py", "--check", "--json"], timeout=15, cwd=WORKSPACE))
```

而 `bin/scheduler-compile.py` 的 argparse **没有 `--json`**：

```
$ python3 bin/scheduler-compile.py --check --json
usage: scheduler-compile.py [-h] [--check] [--generate {crontab,launchd}] ...
scheduler-compile.py: error: unrecognized arguments: --json
```

`--check` 本身就已经输出 JSON（实测首行即 `{"ok": true, "drift_count": 0, ...}`），
`--json` 是个想当然的旗标。

### 后果：读数面板上这个探针是死的

宿主刷新作业把探针装配成 `PROBES` 字典，`bounded_probe()` 捕获异常后返回错误标记 ——
**不会崩掉整轮刷新**，但 scheduler 那一格拿不到读数：看板上的 scheduler 状态既不是
DEGRADED 也不是 OK，而是「没测成」。这正是本仓反复出现的形状：**量具缺席 ≠ 结论**。

### 这不是孤例，但也不能靠人眼守住

对 `bin/panorama/assets/**/*.asset` 里所有仓内脚本调用做了一次机械扫描
（逐条取目标脚本的 `--help` usage 文本，核对每个旗标是否被 argparse 接受）：

| 目标脚本 | 旗标 | 结论 |
|---|---|---|
| `bin/gac/meta-doctor.py` | `--workspace` `--refs-only` | OK |
| `bin/ssot/service-keeper.py` | （无） | OK |
| `bin/scheduler-compile.py` | `--check` **`--json`** | **BAD（`--json` 不被接受）** |

三处调用，一处坏。**问题是下一次没人会再扫一遍** ——
「资产里的命令串」与「目标脚本的 argparse 契约」之间没有任何机械连接。

## 判据设计

### 交付物

1. **修一处**：`bin/panorama/assets/host/refresh.py.asset` 的 scheduler 探针去掉 `--json`。
   期望读数形态不变（`--check` 已输出同形状 JSON，仍有 `ok` 键）。
2. **加一条守卫**：新增 `tests/unit/test_zhixing_host_probe_cli_shape.py`，
   机械扫 `bin/panorama/assets/**/*.asset` 里对**仓内脚本**的调用，
   逐条用目标脚本的 `--help` usage 文本核对其旗标 —— 断言「每个旗标都被 argparse 接受」。

### 硬不变量

> **资产里的命令串必须被目标脚本的 argparse 接受。**

守卫判据只用 `--help` 的 usage 文本，不执行被调脚本的业务逻辑 ⇒
不读宿主态、不产生副作用（`scheduler-compile --check` 会读 launchd 面，不能进测试）。

### 明确不做

- **不改任何探针的语义**：只去掉一个不存在的旗标，不改超时、不改重试、不改缓存策略。
- **不改目标脚本**：不给 `bin/scheduler-compile.py` 加 `--json`（它已经有等价输出，
  加旗标等于为一份死读数续命）。
- **不下发到宿主**：本轮不动安装位（`~/.local/opt/omostation`）、不动 launchd、
  不执行任何真实发布或迁移。资产改动需下一次宿主同步才生效（机器级动作，留给 principal）。
- **不改 `.asset` 的物化机制**：不碰 `bin/gac/zhixing-host-sync.py`。
- **不扩到非仓内目标**：资产里还有 `/opt/homebrew/bin/*`、`~/.local/bin/*`、
  `/usr/local/bin/*` 这类外部目标 —— 守卫只覆盖仓内脚本（判据可解析、可离线核对）。

## 验收方式

### 用例必须走真实入口

守卫用例要**起真实子进程**跑目标脚本的 `--help`，不能在测试里 import 目标脚本或
复制一份旗标表 —— 复制即漂移（仓内既有教训：「测试绕过接线就钉不住接线」）。

### 必须钉住的面

1. 当前仓内**全绿**：所有资产里对仓内脚本的调用，其旗标都被目标脚本接受
   （修完后 `scheduler-compile` 那条不再是 BAD）；
2. **回归钉住**：用例显式断言 scheduler 探针的命令串**不含** `--json`
   （否则有人「顺手」加回来也无人察觉）；
3. **探针可执行性**：scheduler 探针在**仓根**（非安装位）执行 `--check` 能拿到
   JSON 且含 `ok` 键 —— 这是修复的语义断言（读数形态没变）；
4. 守卫生效性（变异验证）：把资产里的命令改成一个不存在的旗标，用例必须变红。

> 第 3 项依赖仓根执行 `scheduler-compile.py --check`；该命令会读 launchd 面
> ⇒ 用例必须**只断言「能解析出 JSON 且有 ok 键」**，不断言具体门禁数
> （宿主态差异不得让用例变红）。

## 验收条款

见台账 `BET-Y2Q4-T10-374` 的 `done_when`。
