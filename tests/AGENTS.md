# AGENTS.md — tests

## Scope

`tests/` 存放根仓级测试与治理验证脚本。该目录属于交付质量基线，不做业务逻辑开发。

## 编辑规则

1. 先读根仓 [`../AGENTS.md`](../AGENTS.md) 与本目录相关流程。
2. 新增测试文件时保持命名清晰、可重放，避免与子项目测试重叠。
3. 对失败风险高的测试变更同步更新说明与执行命令。

## 常用命令

- `bash tests/integration/run-all.sh`
- `make gac-local-gate`
- `make ci-local`

## 发布检查

- 文档类变更：优先跑文档 SSOT 校验；
- 涉及交付门禁：按 `make gac-local-gate --scope files --file tests` 进行文件级检查。

## CI 接线的本地验证口径（2026-12-06, #5824 实证）

把 `tests/` 用例接进 `governance-check.yml` 的 `interface-check` 时，本地验证必须**复刻
CI 的两个条件**，否则会漏检：

| 条件 | CI 实际值 | 本地复跑写法 |
|------|-----------|--------------|
| cwd | `projects/omo`（该 step 在 `cd projects/omo` 之后执行，路径才写成 `../../tests/...`） | `cd projects/omo && pytest ../../tests/<files>` |
| 依赖面 | `uv run --with pytest-timeout pytest` + `pip install pyyaml`（**不含** pytest-asyncio / rich） | `uv run --no-project --with pytest --with pytest-timeout --with pyyaml python -m pytest ...` |

**反例**：#5824 首跑用「空 HOME + 无 `OMOSTATION_*` + 工作树根 cwd」跑 342 件全绿，CI 却
17 failed + 5 errors —— 差异全部来自 cwd 与依赖面：用例内的相对仓内路径（如
`bin/gac/xxx.py`）按 `projects/omo` 解析即错位；缺 pytest-asyncio 时 async 用例直接 failed。

**判据**：

- 「未接线」不能由「workflow 清单差」直接得出 —— 被**评估后剔除**的文件同样不在清单里，
  差集混入已判定项会虚增候选池（#5824 收敛后的「135 件未接线」里，最快的 17 件全是上一轮
  剔除件）。判据是「不在清单 **且** 未被剔除记录点名」。
- 接线后首跑红 ≠ 接线错。先分「宿主态依赖」（本机有、runner 没有）与「真缺陷」：前者剔除
  并在 workflow 注释里逐条留根因，后者修。#5824 的 12 件红里 5 件是裸仓 HEAD 指向
  `init.defaultBranch` 的同根因（真缺陷，已修），其余为宿主态。

