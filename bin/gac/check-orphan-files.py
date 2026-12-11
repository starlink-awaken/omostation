#!/usr/bin/env python3
"""check-orphan-files.py — 检测孤立文件

BET-Y1Q4-T10-148 (repo hygiene): 检测 .omo/ 和 bin/ 中未被任何文档
或配置文件引用的文件，标记 warning。

用法:
  python3 bin/gac/check-orphan-files.py
  python3 bin/gac/check-orphan-files.py --json
  python3 bin/gac/check-orphan-files.py --workspace /path/to/repo
  python3 bin/gac/check-orphan-files.py --dirs .omo bin
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections import deque
from collections.abc import Iterator
from pathlib import Path

DEFAULT_SCAN_DIRS = [".omo", "bin"]
# 文件扩展名白名单（扫描这些类型的文件）
SCAN_EXTENSIONS = {".py", ".yaml", ".yml", ".json", ".md", ".txt",
                   ".sh", ".bash", ".zsh", ".toml", ".cfg", ".ini"}


def get_workspace() -> Path:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, check=True,
        )
        return Path(result.stdout.strip())
    except subprocess.CalledProcessError:
        print("ERROR: 不在 git 仓库中", file=sys.stderr)
        sys.exit(1)


def scan_files(workspace: Path, dirs: list[str]) -> list[str]:
    """扫描指定目录下的文件"""
    files = []
    for d in dirs:
        dir_path = workspace / d
        if not dir_path.exists():
            continue
        for root, _dirs, fnames in os.walk(dir_path):
            for fname in fnames:
                if Path(fname).suffix in SCAN_EXTENSIONS:
                    rel = str(Path(root, fname).relative_to(workspace))
                    files.append(rel)
    return sorted(files)


class _AhoCorasick:
    """多模式**字面量子串**匹配（Aho-Corasick）。

    为什么自己实现: 债 CHECK-ORPHAN-FILES-UNUSABLE-COST 的实测 ——
    本仓 8,235 个候选去重后 14,267 条模式, 旧实现逐文件两次 `git grep -l` 约 1.6 万次
    子进程, 780s 被 timeout 杀死; 换成一次 `git grep -F -o -f <全部模式>` **仍然跑不完**
    (280s 只产出 5,794 行, 600s 未结束) —— git 的多模式匹配本身贵, 与调用次数无关。
    AC 是单遍线性: 建自动机 O(Σ|pattern|), 扫描 O(|text| + 命中数)。

    匹配语义从「git grep 的 BRE 正则」收成**字面量子串**: 后者是前者的意图
    (「有没有被引用」), 正则形态是 `git grep` 的副作用 (`.` 会匹配任意字符)。
    """

    __slots__ = ("goto", "fail", "out")

    def __init__(self, patterns: list[str]) -> None:
        self.goto: list[dict[str, int]] = [{}]
        self.fail: list[int] = [0]
        self.out: list[list[int]] = [[]]
        for pid, pat in enumerate(patterns):
            state = 0
            for ch in pat:
                nxt = self.goto[state].get(ch)
                if nxt is None:
                    nxt = len(self.goto)
                    self.goto[state][ch] = nxt
                    self.goto.append({})
                    self.fail.append(0)
                    self.out.append([])
                state = nxt
            self.out[state].append(pid)
        queue = deque(self.goto[0].values())
        while queue:
            r = queue.popleft()
            for ch, s in self.goto[r].items():
                queue.append(s)
                f = self.fail[r]
                while f and ch not in self.goto[f]:
                    f = self.fail[f]
                self.fail[s] = self.goto[f].get(ch, 0)
                if self.out[self.fail[s]]:
                    self.out[s] = self.out[s] + self.out[self.fail[s]]

    def iter_matches(self, text: str) -> Iterator[int]:
        """产出 text 里出现过的模式 id（同一模式在同一 text 里可能重复产出）。"""
        state = 0
        goto, fail, out = self.goto, self.fail, self.out
        for ch in text:
            while state and ch not in goto[state]:
                state = fail[state]
            state = goto[state].get(ch, 0)
            yield from out[state]


def _tracked_files(workspace: Path) -> list[str]:
    """引用检索面 = 已跟踪文件（与 `git grep` 同口径: 未跟踪/被 ignore 的不算）。"""
    r = subprocess.run(
        ["git", "ls-files", "-z"],
        capture_output=True, text=True, check=True, cwd=workspace,
    )
    return [p for p in r.stdout.split("\0") if p]


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def find_references(workspace: Path, file_path: str) -> list[str]:
    """查找引用该文件的路径（排除自身）。

    单文件查询只要两条模式, 直接子串扫描即可 —— 不必为它建全仓索引。
    """
    filename = Path(file_path).name
    basename = Path(file_path).stem
    patterns = [filename] if filename == basename else [filename, basename]
    refs = set()
    for tracked in _tracked_files(workspace):
        if tracked == file_path:
            continue
        text = _read_text(workspace / tracked)
        if any(p in text for p in patterns):
            refs.add(tracked)
    return sorted(refs)


def run_checks(workspace: Path, dirs: list[str]) -> dict:
    """执行所有检测 —— 一次自动机 + 一遍全仓扫描（旧实现是 1.6 万次子进程）。"""
    files = scan_files(workspace, dirs)
    owners: dict[str, list[int]] = {}
    for idx, f in enumerate(files):
        name = Path(f).name
        stem = Path(f).stem
        owners.setdefault(name, []).append(idx)
        if stem != name:
            owners.setdefault(stem, []).append(idx)

    patterns = list(owners)
    ac = _AhoCorasick(patterns)
    referenced = [False] * len(files)
    last_seen = [-1] * len(patterns)

    for tid, tracked in enumerate(_tracked_files(workspace)):
        text = _read_text(workspace / tracked)
        if not text:
            continue
        for pid in ac.iter_matches(text):
            if last_seen[pid] == tid:
                continue
            last_seen[pid] = tid
            for idx in owners[patterns[pid]]:
                if files[idx] != tracked:
                    referenced[idx] = True

    orphaned = [
        {"path": f, "level": "warning"}
        for f, ok in zip(files, referenced)
        if not ok
    ]
    return {
        "total_files": len(files),
        "referenced": len(files) - len(orphaned),
        "orphaned_count": len(orphaned),
        "orphaned_files": orphaned,
    }


def print_human_report(results: dict) -> None:
    """人类可读报告"""
    print("=" * 60)
    print("  Orphan Files Report")
    print("=" * 60)
    print(f"\n  扫描文件数: {results['total_files']}")
    print(f"  被引用文件: {results['referenced']}")
    print(f"  孤立文件:   {results['orphaned_count']}")
    print()

    if results["orphaned_files"]:
        print("  ⚠️  孤立文件 (未被引用):")
        for item in results["orphaned_files"]:
            print(f"    {item['path']}")
        print()
        print("  建议: 检查是否可归档或删除")
    else:
        print("  ✅ 无孤立文件")


def main():
    parser = argparse.ArgumentParser(
        description="检测孤立文件"
    )
    parser.add_argument("--workspace", type=str, default=None,
                        help="workspace 根目录")
    parser.add_argument("--json", action="store_true", help="JSON 输出")
    parser.add_argument("--dirs", nargs="+", default=DEFAULT_SCAN_DIRS,
                        help=f"扫描目录 (默认: {' '.join(DEFAULT_SCAN_DIRS)})")
    args = parser.parse_args()

    workspace = Path(args.workspace) if args.workspace else get_workspace()
    results = run_checks(workspace, args.dirs)

    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    else:
        print_human_report(results)


if __name__ == "__main__":
    main()
