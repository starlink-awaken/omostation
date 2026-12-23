---
schema_version: specification/v1
spec_version: 1.0.0
title: Pre-push gate hard timeout and memory guard
bet_id: BET-Y3H2-T6-34
status: accepted
lifecycle: contract
owner: governance-agent
last-reviewed: 2026-12-23
---
# Pre-push 门禁硬超时与内存闸

> BET: BET-Y3H2-T6-34
> 日期: 2026-12-23
> 面: bin/gac/hook-runner.sh, bin/gac/gac-local-gate.py, bin/ssot/submodule-reachability-gate.py

## 1. 触发事实

2026-12-23 本机发生 4 次内核 panic，签名完全一致：

    panic(cpu N): watchdog timeout: no checkins from watchdogd in 92~94 seconds

三份完整栈快照交叉验证，崩溃瞬间的读数一致：

| 指标 | 实测值 |
|---|---|
| 空闲内存 | 914 页 = 14.3 MB |
| 压缩器 | 打满 100% 硬上限（header 标 BAD） |
| 压缩/解压次数 | 4070 万 / 23.6 万（单向压不还原 = 颠簸） |
| watchdogd 监控线程 | 卡在 `mach_msg receive` 84.6 s，未被调度 |
| 并发 git 进程 | 8~13 个，各映射 ~85~90 GB 文件页（pageIns≈0，全命中页缓存） |

当日 19:49 在现场复现同一形状：两个 git 进程 RSS **40.9 GB / 40.3 GB**、CPU 96.7% / 83.9%；
19:59 空闲内存跌到 **0.04 GB** —— 与 panic 水位同量级。

## 2. 根因

pre-push 门禁（机制 22c hook-runner）逐项执行检查，而检查内部再扇出并发 git。
原实现对每项检查**没有任何墙钟上限**，因此：

1. 门禁可以无限跑；
2. 超时/中断后仍会遗留孤儿 git 继续吃内存；
3. 内存被压到只剩几十 MB，压缩器打满硬上限，watchdogd 拿不到调度 ⇒ 内核 panic。

## 3. 改动

### 3.1 bin/gac/hook-runner.sh —— 真墙钟上限 + advisory 降级

* `run_check` 第 4 参（此前是死参数）升级为**墙钟上限的基数**：墙钟 = 6 × 声明值，夹在 `[60s, 600s]`。
  声明值多是理想耗时，暖态实测远大于它（submodule-reachability 声明 15s、暖态实测 64s+），不能直接当硬超时。
* 用 `gtimeout --kill-after=5s` 执行。GNU timeout 非 `--foreground` 模式会新建进程组并向组发信号
  ⇒ 超时后**整组**被杀，不留孤儿 git。
* 超时语义：**「没跑完」≠「发现违规」** ⇒ 超时降级为 advisory（不阻断 push），
  既不留假失败，也不让 hook 无限跑（fail-open 而非 fail-false）。
* 补 `export PATH`（hook 由 git 拉起时 PATH 不含 homebrew）与 `TIMEOUT_BIN` 解析。

### 3.2 bin/gac/gac-local-gate.py —— 内存闸 + 并发收敛

* 新增 `_available_ram_gb()`：解析 `vm_stat` 空闲页；**取不到返回 -1.0，不猜**。
* `_gate_jobs()` 默认并发 8 → 4；空闲内存 < 4 GB 时打印 WARN 并回退串行。

### 3.3 bin/ssot/submodule-reachability-gate.py —— 同款内存闸

* 同样新增 `_available_ram_gb()`；`_pasw_jobs()` 在空闲内存 < 4 GB 时回退串行。

## 4. 验证

| 验证项 | 方法 | 结果 |
|---|---|---|
| 墙钟上限生效 | 假检查 `sleep 300` + 声明 5s | 60 s 被截断（未跑满 300 s） |
| advisory 不阻断 | 同上 | hook `exit=0`，输出 ⏱ advisory 标记 |
| 无孤儿进程 | 同上后 `pgrep -f "sleep 300"` | 无残留（进程组整体回收） |
| 快检查不误判 | 全快检查 | 0 s 通过，无 ⏱ |
| 内存闸单测 | 伪造 100 页空闲 | `_gate_jobs()`=1、`_pasw_jobs(16)`=1（均回退串行） |
| 既有单测 | `tests/unit/gac/test_gac_local_gate_timeouts.py` 等 | 9 passed, 1 skipped |

## 5. 边界与非目标

* 不改门禁的判定逻辑，只加**时间上限**与**并发上限**。
* 超时按 advisory 处理 ⇒ 门禁**不因超时而失败**，也不因此放过真实违规（真实违规仍由同一检查报出）。
* 不引入新依赖：`gtimeout` 来自已装的 GNU coreutils；缺失时退回旧行为（无上限）并在日志留痕。
* 不动任何 SSOT registry，故无派生文档需要重生成。
