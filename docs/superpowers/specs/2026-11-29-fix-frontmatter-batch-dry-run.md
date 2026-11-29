---
schema: md/v1
schema_version: specification/v1
spec_version: 1.0.0
title: fix-frontmatter --batch 忽略 --dry-run —— 让「只报告不写入」的契约真实成立
bet_id: BET-Y2Q4-T10-372
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-11-29
accepted: "2026-11-29 自主立案（仓内工具缺陷修复，不含外部发布/迁移动作）"
---

# fix-frontmatter --batch 忽略 --dry-run —— 让「只报告不写入」的契约真实成立

台账：`docs/plans/3y-bet-ledger.yaml` `BET-Y2Q4-T10-372`

## 背景

`bin/gac/fix-frontmatter.py` 的模块 docstring 把四条护栏写在最前面，其中第 4 条是：

> `--dry-run 模式: 只报告不写入`

单文件模式兑现了这条契约 —— `fix_file(filepath, dry_run=True)` 在写盘前 `return True`
并只打印 `DRY-RUN would fix: ...`。

**但 `--batch` 模式没有兑现。** `main()` 的 batch 分支从不读 `args.dry_run`：

```python
if args.batch:
    root = Path(args.batch)
    c_fixed, f_fixed = _batch_fix(root)          # ← dry_run 没有透传
    print(f"Batch fix: {c_fixed} conflict-marked, {f_fixed} field-updated files")
    return 0 if (c_fixed + f_fixed) > 0 else 1
```

`_batch_fix()` 内调用的两个写盘函数**连 dry_run 形参都没有**：

- `_resolve_conflicts(path)` —— 内部直接 `path.write_text(...)`（4 处写点）
- `_fix_frontmatter_fields(path)` —— 内部直接 `path.write_text(...)`（2 处写点）

### 2026-11-29 实测：干跑模式落了 10 个文件

在 `BET-Y2Q4-T10-371` 收口途中执行

```bash
python3 bin/gac/fix-frontmatter.py --dry-run --batch .
```

命令按「只报告不写入」的语义返回，随后 `git status --short` 显示工作树多出 **10 个
被修改的 `.omo/_knowledge/**` 文件**，其 mtime 与执行时刻一致（12:42:11 +0800）。
这 10 个文件的内容改动是本轮并未打算做的（`status` / `lifecycle` 字段映射 +
补 closing `---`），已用 `git checkout --` 按精确路径逐个还原。

## 危害

这不是「顺手修个 bug」，而是**判据自身在撒谎**族 —— 与工作区已登记的
「`2>/dev/null` 把『仪器根本没跑』洗成『零命中』」同族：**输出形态宣称未发生的事，
实际发生了**。具体后果：

1. **「先 dry-run 再写」这条标准动作在本仓失效**。AGENTS.md 与多个 skill
   （如 `setup-pre-commit`、`doc-coauthoring`）把 dry-run 当作安全阀。凡是把这个
   工具的 dry-run 当安全阀用的场合，阀门是漏的。
2. **审阅者对读数的信任被反向训练**。干跑输出「Batch fix: N conflict-marked,
   M field-updated files」并 exit 0，读者据此认为「已查明将要改什么、树未动」。
   实际上树动了 —— 而这条读数恰恰是本工具唯一的价值主张。
3. **把 `--batch` 加进 auto-fix-loop 的修复命令时会静默扩大爆炸半径**。
   `bin/gac/auto-fix-loop.py` 现在用的是 `fix-frontmatter.py --batch .`（不带 dry-run），
   行为正确；但任何人想给它加一层「先看看会改什么」的闸门，都会拿到一个假闸门。
4. **缺陷的隐蔽性**：单文件模式有 `dry_run` 形参、batch 模式没有 —— 代码形态上
   两种模式「长得不一样」，读者容易假定 batch 只是批量版的单文件逻辑，
   而不会去追 `args.dry_run` 有没有被消费。

## 判据设计

### 不变式（本轮唯一需要被钉死的东西）

> 对同一棵树，`--dry-run --batch ROOT` 执行之后，**树内每个文件的字节内容必须与
> 执行前完全一致**（逐文件 sha256 全部不变）。干跑模式可以**报告**将要发生的改动，
> 但不得**发生**任何改动。

### 改法

1. `_resolve_conflicts(path, dry_run: bool = False)` —— 把「算 new_text」与「写盘」
   拆开：dry_run 时只算不写，但**仍返回「是否会改」**（否则调用方拿不到可报告的计数）。
2. `_fix_frontmatter_fields(path, dry_run: bool = False)` —— 同上。
3. `_batch_fix(root, dry_run: bool = False)` —— 透传给上述两个。
4. `main()` 的 batch 分支 —— 传 `args.dry_run`；打印时区分前缀
   （`DRY-RUN Batch fix: …` / `Batch fix: …`），让读数形态本身能区分两种模式。

### 明确不做

- **不改退出码语义**：现状是「有可改项 ⇒ exit 0，无可改项 ⇒ exit 1」
  （`return 0 if (c_fixed + f_fixed) > 0 else 1`）。这是既有契约
  （auto-fix-loop 依赖「0 = 有活可干」），本轮**原样保留**，只让 dry_run 影响
  「是否写盘」与「输出前缀」。
- **不改 `--batch` 的扫描面**：仍只扫 `.omo/_knowledge/{plans,retros,audits,
  summaries,decisions}` 下的 `*.md` 与 `.omo/_knowledge` 下的 `*.jsonl`。
- **不改单文件模式**：`fix_file()` 的 dry_run 行为已经是对的，只加回归护栏。
- **不改 `auto-fix-loop.py`**：它的调用方式（不带 dry-run）本来就是对的。

## 验收方式

### 行为等价（人工判读 + 用例钉住）

- 去掉 `--dry-run` 时，`--batch` 的写盘行为与改前**逐字节一致**（回归）。
- 加上 `--dry-run` 时，树的逐文件 sha256 全部不变（新增保证）。

### 用例必须走真实入口

用例要**起子进程跑 CLI**（`python3 bin/gac/fix-frontmatter.py --dry-run --batch <tmp>`），
而不是在测试里 import 函数体直接调。

理由（与本仓既有教训同形）：`tests/unit/test_gac_guard_submodules.py` 曾从生产脚本
**抽函数体直接调**，于是派发层的 CLI 入口被替换掉时用例全程绿 —— **测试绕过接线就
钉不住接线**。本轮的缺陷恰恰就在「`main()` 有没有把 `args.dry_run` 传给
`_batch_fix()`」这一层接线处，若在测试里直接调 `_batch_fix(root, dry_run=True)`，
该缺陷必然复现不了。

### 变异验证

把 `main()` batch 分支的 `dry_run=args.dry_run` 去掉（回到缺陷态），用例必须变红。
只有「缺陷态会红、修复态会绿」的用例才叫钉住了缺陷。

## 验收条款

见台账 `BET-Y2Q4-T10-372` 的 `done_when`。
