---
schema: md/v1
status: active
lifecycle: pattern
owner: governance-team
type: ssot
last-reviewed: 2026-12-12
---
# Pattern: 管道/异常掩盖失败（与"为变绿改断言"同族）

> 与 p73/p74 同级避坑基因; 新进 Agent 通读, 严禁二次栽倒.

## 症状
命令管道 / 异常处理吃掉真实失败 exit code, 让失败看起来像成功 → 循环误判 / 静默漏检.

## 本轮案例 (P84 W2.1 push 循环)
```
# bug: tail 的 exit code (0) 覆盖 git push 的失败
for i in 1 2 3; do
  git push ... 2>&1 | tail -3        # tail exit 0, 非 git push
  rc=${PIPESTATUS[0]}                 # zsh 语法错! zsh 是 $pipestatus[1]
  if [ $rc -eq 0 ]; then ...; fi      # rc 空, [ -eq ] 报错, 循环失灵
done
```
**结果**: git push 实际失败 (reachability gate FAIL), 但循环误判 PUSH_OK 总 break.

## 通用陷阱
1. **管道吃 exit**: `cmd_a | cmd_b` 的 `$?` 是 cmd_b 的 exit, cmd_a 失败被掩盖.
2. **except 吞异常**: `except Exception: pass` (check-work-landed 同族问题, K3 待修), 失败静默.
3. **shell 语法错位**: bash `${PIPESTATUS[0]}` vs zsh `$pipestatus[1]` (0-indexed vs 1-indexed), 跨 shell 脚本易错.

## 处方
- **bash**: `set -o pipefail` (管道任一段失败则整体失败) + `${PIPESTATUS[0]}` 取首段 exit
- **zsh**: `$pipestatus[1]` (1-indexed); 跨 shell 用 `bash -c '...'` 显式
- **python 异常**: `except Exception as e: log(e); raise` (记录 + 重抛, 不吞)
- **验证**: 故意触发失败 (如 push 到不存在 remote), 确认循环/脚本真检测到

## 同族（掩盖失败 = 最高级违规, 与 gaming 同级）
- 为变绿改断言 (改 expected 让 fail 变 pass)
- 调大 timeout 掩盖性能问题
- 往 baseline 塞违规
- `|| true` 绕过门禁
- `except: pass` 吞异常 (check-work-landed K3 待修)
- `cmd | tail` 吃 exit code (本轮 push 循环)

## 后续同类案例 (2026-12-12, CI 门禁系统性清点)

对 `.github/workflows/**` 做了一次「注释声称阻塞 vs 实际 rc」清点, 命中 5 处同族缺陷,
全部已修 (#6140 / #6141 / #6142 / #6143)。形状与判据:

| 形状 | 实例 | 为什么长期没人发现 |
|------|------|------------------|
| `cmd \| tee log` 后无 rc 处理 | `ci-lint.yml` 的 yamllint 步 | 注释写着「非 0 = 有违例」, 实测 67 error 全不可见 |
| `cmd \| tee` + `set +e; EXIT=$?; exit $EXIT` | `mof-update.yml` 的 mof check 步 | 作者**意图正确**, 但 `EXIT` 取到的是 tee 的 0 |
| `cmd --不存在的参数 \| tee` | `mof-update.yml` 的 check-vault-paths 步 | argparse rc=2 被吞 ⇒ 「任一命中即失败」的门从未执行 |
| `cmd \| tee` 且命令本身不存在 | `mof-update.yml` 的 `uv run mof ...` 两步 | `error: Failed to spawn: mof` 被吞, 两步从未执行过 |
| `A \| tee \|\| { fallback }` | `c2g-gc-weekly.yml` 的 dry-run 步 | 见下 |

### 判据 (可直接复用)

1. **CI 日志里的 `shell:` 行是 ground truth**: 本仓实测 `/usr/bin/bash -e {0}`
   —— **没有 `-o pipefail`**。所以 `A | B || C` 里的 `C` 是死代码, 除非显式
   `set -o pipefail` 或先把 rc 取出来。
2. **「命令崩了」与「检查结果为 0」在被吞的 rc 上同形**。要能事后判读, 必须把 rc
   本身打进日志 (`echo "... rc=$rc"`), 否则两者不可区分。
3. **声称阻塞的步骤要能自证**: 注入失败跑一遍, 确认 step 真的会红。本轮每处都做了
   正反两面验证 (干净样本 rc=0 / 注入失败 rc!=0)。
4. **工具本身不返回失败码也算同族**: `mof-scan.py --check-status` 打印「不合规: N」
   但 `main()` 固定 `return None` ⇒ 恒 rc=0; 上游 `| tail -1` 只是让问题更显性。
   **待办**: 工具层补返回码 (ecos 子模块), 否则该检查在任何管道里都不会阻塞。

## 红线
掩盖失败 = 最高级违规. 失败必须**可见 + 可处置** (循环真 break / 异常真抛 / exit code 真传).
