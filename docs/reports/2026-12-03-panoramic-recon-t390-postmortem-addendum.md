---
schema: md/v1
schema_version: report/v1
status: active
lifecycle: receipt
owner: governance-agent
last-reviewed: 2026-12-03
type: closeout-receipt
bet_id: BET-Y2Q4-T10-390
title: BET-Y2Q4-T10-390 收据订正 —— worktree 验收的 --check 假绿与归因勘误 (深度复盘产出)
---

# 收据订正 — BET-Y2Q4-T10-390 (2026-12-03)

> 本文件是 `2026-12-03-panoramic-recon-light-bet-t390-closeout.md` 的**订正附录**,
> 原收据保持逐字节不动 (台账 completion_evidence 的 sha256 锚定其内容)。
> 订正对象: 原收据 fresh_receipt 节「--check: 0 drift (80 launchd services)」
> 读数有效性的**机理解释**, 与 PR #5764 描述里的错误归因。

## 勘误 1: worktree 验收的「--check 0 drift (80)」是假绿

**原叙事** (PR #5764): worktree 根下无 lib/, 三条 resident 被「程序路径不存在」
归入 bad_services, stderr 被截, 未进 drift 计数 —— 读数不完整。

**订正** (源码验证): 该解释**错误**。真实机理:

- `bin/mof/gen-service-configs.py:60` `services_yaml_path() = workspace() /
  .omo/_truth/registry/services.yaml`, 而 `workspace() = canonical_root()`
  = `~/Workspace` (优先 $OMOSTATION_ROOT)
- `:1041` `--check`/`--write` 的注册表取 `services_yaml_path()` —— **永远读
  canonical 检出, 不读当前检出** (`--registry` 参数只喂 `--reality-check`)
- `:972` `--reality-check` 的注册表取 `local_root` (脚本所在检出)

⇒ worktree 里跑 `--check` 比对的是主仓**手术前旧版注册表** —— 三条 resident
当时仍是 enabled: false, 根本不在比对面。不是「测了没报」, 是**测的不是被改
的文件**。0 drift 是真读数, 但测错了对象。

**不受影响的面**: E2/E5 双清零验收**有效** (reality-check 走 local_root, 读的是
worktree 手术版); `--validate` 0 violations 同样走 local_root, 有效。

**可信基线**: PR #5764 合入后在主仓 (canonical) 实测的
`--check: 0 drift (82 launchd services)`。

## 勘误 2: 同坑二次栽倒 —— pitfalls T265 判据① 42 天前已立案

`docs/pitfalls.md:181` (T265, 2026-10-22) 判据① 白纸黑字:
「`--check`/`--write` 读的注册表是 `services_yaml_path() = canonical_root()`,
**不是当前检出** ⇒ 合入后先快进主检出、再改道」。本战役 worktree 验收时未按此
判据核对测量面 —— CLAUDE.md「历史避坑基因严禁同坑二次栽倒」未生效。复发记录
已追加至该条目。

## 防呆 (已落地)

`--check`/`--write` 在非规范检出运行时, 先向 stderr 自报家门一行「比对的是
<canonical 注册表>, 不是本目录」(不碰 --json 的 stdout 协议);
`tests/unit/test_gen_service_canonical_warning.py` 四钉: 诱饵 canonical 出警告 /
stdout JSON 协议不动 / 规范自跑不误报 / reality-check 不警告。

## replay

```bash
uv run --with pyyaml python -m pytest tests/unit/test_gen_service_canonical_warning.py -q
# 4 passed
sed -n '60p;972p;1041p' bin/mof/gen-service-configs.py   # 双根解析实证
rg -n "canonical_root" docs/pitfalls.md | head -1        # T265 判据①立案行
```
