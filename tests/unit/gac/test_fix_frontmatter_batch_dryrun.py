"""Tests for fix-frontmatter.py: --batch must honour --dry-run.

缺陷背景 (BET-Y2Q4-T10-372): 模块 docstring 声明「--dry-run 模式: 只报告不写入」，
但 --batch 分支从不读 args.dry_run —— _batch_fix() 调用的 _resolve_conflicts() /
_fix_frontmatter_fields() 连 dry_run 形参都没有, 内部直接 write_text()。
2026-11-29 实测: `--dry-run --batch .` 落了 10 个文件。

本轮的不变式: `--dry-run --batch ROOT` 之后, 树内每个文件的字节内容必须与执行前
完全一致 (逐文件 sha256 全部不变); 但仍必须报告将要发生的改动计数 (不是静默 no-op)。

用例一律起子进程跑真实 CLI —— 缺陷就在 main() 有没有把 args.dry_run 透传给
_batch_fix() 这一层接线处, 若在测试里 import 函数体直接调, 该缺陷复现不了。
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "bin" / "gac" / "fix-frontmatter.py"

COUNT_RE = re.compile(r"(?:DRY-RUN )?Batch fix: (\d+) conflict-marked, (\d+) field-updated files")

PLAN_MD = """---
schema: md/v1
status: completed
title: plan a
---

body a
"""

# 以 --- 开头但缺闭合 ---
RETRO_MD = """---
schema: md/v1
status: active
"""

# 冲突标记在运行时拼出来 —— 源码里若出现裸标记, pre-commit 的
# check-conflict-markers 会把本文件当成真冲突拦下 (它扫的是
# `^<{7} ` / `^={7}$` / `^>{7} ` 三个行首模式)。
_HEAD = "<" * 7
_SEP = "=" * 7
_TAIL = ">" * 7

# status: accepted → archived (STATUS_MAP), lifecycle 缺失 → 按目录名补
DECISION_MD = "\n".join(
    [
        "---",
        "schema: md/v1",
        "status: accepted",
        f"{_HEAD} HEAD",
        "owner: alice",
        _SEP,
        "owner: bob",
        f"{_TAIL} feature",
        "---",
        "",
        "body c",
        "",
    ]
)

# 已合规: 不应被改
AUDIT_MD = """---
schema: md/v1
status: active
lifecycle: history
owner: someone
---

body d
"""

FEED_JSONL = "\n".join(
    [
        '{"a": 1}',
        f"{_HEAD} HEAD",
        '{"b": 2}',
        _SEP,
        '{"b": 3}',
        f"{_TAIL} feature",
        '{"c": 4}',
        "",
    ]
)


def _build_tree(root: Path) -> Path:
    k = root / ".omo" / "_knowledge"
    (k / "plans").mkdir(parents=True)
    (k / "retros").mkdir(parents=True)
    (k / "audits").mkdir(parents=True)
    (k / "summaries").mkdir(parents=True)
    (k / "decisions").mkdir(parents=True)
    (k / "plans" / "plan-a.md").write_text(PLAN_MD, encoding="utf-8")
    (k / "retros" / "retro-b.md").write_text(RETRO_MD, encoding="utf-8")
    (k / "audits" / "audit-d.md").write_text(AUDIT_MD, encoding="utf-8")
    (k / "decisions" / "decision-c.md").write_text(DECISION_MD, encoding="utf-8")
    (k / "retros" / "feed.jsonl").write_text(FEED_JSONL, encoding="utf-8")
    return root


def _digest_tree(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            out[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        timeout=120,
    )


def _counts(stdout: str) -> tuple[int, int]:
    m = COUNT_RE.search(stdout)
    assert m is not None, f"batch summary not found in stdout: {stdout!r}"
    return int(m.group(1)), int(m.group(2))


def test_batch_dry_run_leaves_tree_byte_identical(tmp_path: Path) -> None:
    root = _build_tree(tmp_path / "tree")
    before = _digest_tree(root)

    proc = _run("--dry-run", "--batch", str(root))
    assert proc.returncode == 0, f"stderr={proc.stderr}"

    after = _digest_tree(root)
    assert after == before, (
        "dry-run modified the tree: "
        f"changed={[k for k in before if before[k] != after.get(k)]} "
        f"appeared={[k for k in after if k not in before]}"
    )


def test_batch_dry_run_still_reports_counts(tmp_path: Path) -> None:
    root = _build_tree(tmp_path / "tree")

    proc = _run("--dry-run", "--batch", str(root))
    assert proc.returncode == 0, f"stderr={proc.stderr}"
    assert "DRY-RUN Batch fix:" in proc.stdout, proc.stdout

    conflicts, fields = _counts(proc.stdout)
    assert conflicts > 0, proc.stdout
    assert fields > 0, proc.stdout


def test_batch_dry_run_and_real_mode_report_same_counts(tmp_path: Path) -> None:
    """干跑与实跑的计数必须同形 —— 否则干跑读数本身在骗人。"""
    dry_root = _build_tree(tmp_path / "dry")
    real_root = _build_tree(tmp_path / "real")

    dry = _run("--dry-run", "--batch", str(dry_root))
    real = _run("--batch", str(real_root))

    assert dry.returncode == real.returncode
    assert _counts(dry.stdout) == _counts(real.stdout)


def test_batch_without_dry_run_actually_writes(tmp_path: Path) -> None:
    """反向面: 去掉 --dry-run 必须真的落盘 —— 否则上面几条是恒真的空转断言。"""
    root = _build_tree(tmp_path / "tree")
    before = _digest_tree(root)

    proc = _run("--batch", str(root))
    assert proc.returncode == 0, f"stderr={proc.stderr}"

    after = _digest_tree(root)
    changed = [k for k in before if before[k] != after.get(k)]
    assert changed, "batch mode without --dry-run changed nothing — fixture is inert"
    # 冲突标记必须被剥掉
    assert "<<<<<<< " not in (root / ".omo/_knowledge/decisions/decision-c.md").read_text(encoding="utf-8")
    assert "<<<<<<< " not in (root / ".omo/_knowledge/retros/feed.jsonl").read_text(encoding="utf-8")
    # status 映射落地
    assert "status: archived" in (root / ".omo/_knowledge/decisions/decision-c.md").read_text(encoding="utf-8")
    assert "status: archived" in (root / ".omo/_knowledge/plans/plan-a.md").read_text(encoding="utf-8")


def test_single_file_dry_run_does_not_write(tmp_path: Path) -> None:
    """回归护栏: 单文件模式的 dry-run 一直是对的, 不能被本轮改动破坏。"""
    target = tmp_path / "plain.md"
    target.write_text("no frontmatter here\n", encoding="utf-8")
    before = target.read_bytes()

    proc = _run("--dry-run", str(target))
    assert proc.returncode == 0, f"stderr={proc.stderr}"
    assert "DRY-RUN would fix" in proc.stdout, proc.stdout
    assert target.read_bytes() == before
