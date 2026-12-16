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
| cwd | `projects/omo`（该 step 在 `cd projects/omo` 之后执行，路径才写成 `https://github.com/starlink-awaken/omostation/blob/main/tests/...`） | `cd projects/omo && pytest https://github.com/starlink-awaken/omostation/blob/main/tests/<files>` |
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

## 慢用例（5–28s）接线判据（2026-12-06，#5834/#5837/#5845 实证）

`>5s` 不是「不可接」的充分证据 —— 快慢与「是否宿主态」是两件事：

- **逐个在 CI 口径实测**，而不是看本机计时。本机计时受负载影响；本机绿也可能是假绿。
- **真实宿主态**（实测后剔除，附根因）：`cpu_count`（本机 18 核 / runner 4 核）、PATH 组成、
  `install_root()`、`canonical_root()`、需 `pydantic`/`rich`/`pytest-asyncio` 等 CI 依赖面没有的包、
  需 `omo` src 但未在 sys.path。
- **`rc≠0` / `rc=5` 不等于不可接**：`rc=5` 是「无测试被收集」，常见于 `allow_module_level`
  skip（依赖不在 sys.path）—— 换 cwd 就可能成立（#5833：仓根 rc=5、`cd projects/omo` 下 2 passed）。
  反之 `importorskip` 依赖**子模块**的（`projects/runtime`、`projects/aetherforge`）在递归检出的
  CI 里才会真跑。
- **取舍**：单件 ≤30s 且覆盖此前完全不在 CI 的面，可接（累计 +3 分钟量级）；>30s 先不接。
- **判据**：接线后必须跑**全量**复跑（新增件可能引入顺序/污染红，#5824/#5830 都遇到过），
  且**复跑期间不动 git index**（`git add` 会让「staged diff 为空」类用例当场翻红，见
  `docs/pitfalls.md`「复跑验证期间不要动 index」）。

