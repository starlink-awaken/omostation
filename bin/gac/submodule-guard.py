#!/usr/bin/env python3
"""
统一子模块守卫 — 检查子模块指针变更的 fast-forward 一致性.

使用:
  python bin/gac/submodule-guard.py --staged    # pre-commit 模式
  python bin/gac/submodule-guard.py --merge     # pre-merge-commit 模式 (跳过祖先检查)

退出码:
  0 = 合规
  1 = 不合规
"""

import argparse
import os
import subprocess
import sys


def get_submodules(root: str) -> list[str]:
    """从 .gitmodules 获取子模块路径."""
    gitmodules = os.path.join(root, ".gitmodules")
    if not os.path.exists(gitmodules):
        return []
    result = subprocess.run(
        ["git", "config", "--file", gitmodules, "--get-regexp", "path"],
        capture_output=True, text=True,
    )
    # 空 .gitmodules (子模块全部解耦后) 会让 --get-regexp 以 exit 1 结束且无输出,
    # 这是「本仓无子模块」的正常终态, 不是错误。
    if result.returncode != 0:
        return []
    paths = []
    for line in result.stdout.splitlines():
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) == 2:
            paths.append(parts[1])
    return paths


def get_staged_submodules(root: str) -> list[str]:
    """获取 staged 的子模块变更: gitlink(160000) 变更路径 ∪ .gitmodules 登记匹配.

    机制 22c 迁移 (2026-09) 曾缩为"仅 .gitmodules 登记", 忘登记的裸 gitlink
    漏网 (clone 后 init 不了, 最危险状态) — 2026-10-13 恢复 7d4c83944 老内联
    的 fail-closed 语义: staged gitlink 一律纳入, 未初始化由 check_submodule 拒。
    """
    known = set(get_submodules(root))
    diff = subprocess.run(
        ["git", "diff", "--cached", "--name-only"],
        capture_output=True, text=True, check=True,
    )
    changed = [line for line in diff.stdout.splitlines() if line.startswith("projects/")]
    # index 中全部 gitlink 路径 (mode 160000), 含未登记 .gitmodules 的裸 gitlink
    ls = subprocess.run(
        ["git", "ls-files", "--stage"],
        capture_output=True, text=True, check=True,
    )
    gitlinks = {
        path
        for line in ls.stdout.splitlines()
        if "\t" in line
        for meta, _, path in (line.partition("\t"),)
        if meta.startswith("160000 ") and path.startswith("projects/")
    }
    staged: set[str] = set()
    for line in changed:
        if line in gitlinks:
            # gitlink 变更 (登记或裸) 一律检查
            staged.add(line)
        else:
            # 登记子模块的内部文件变更 → 检查其所属子模块
            for sub in known:
                if line == sub or line.startswith(sub + "/"):
                    staged.add(sub)
                    break
    return sorted(staged)


def check_submodule(sub_path: str, root: str, merge_mode: bool) -> tuple[bool, str]:
    """检查单个子模块. 返回 (ok, message)."""
    full_path = os.path.join(root, sub_path)

    # 校验 1: 子模块目录必须已初始化
    if not os.path.exists(os.path.join(full_path, ".git")) and not os.path.isdir(os.path.join(full_path, ".git")):
        return False, f"{sub_path} 子模块未初始化 (请先: git submodule update --init {sub_path})"

    # merge 模式下跳过祖先检查
    if merge_mode:
        return True, f"{sub_path} merge 模式, 跳过祖先检查"

    # 校验 2: fast-forward 一致性
    staged_result = subprocess.run(
        ["git", "ls-files", "--stage", "--", sub_path],
        capture_output=True, text=True, check=True,
    )
    staged_sha = ""
    for line in staged_result.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0] == "160000":
            staged_sha = parts[1]
            break

    base_result = subprocess.run(
        ["git", "rev-parse", "-q", "--verify", f"HEAD:{sub_path}"],
        capture_output=True, text=True,
    )
    base_sha = base_result.stdout.strip()

    if not base_sha or not staged_sha or base_sha == staged_sha:
        return True, f"{sub_path} 无变更或新增"

    # 检查 fast-forward
    env = os.environ.copy()
    env.pop("GIT_DIR", None)
    env.pop("GIT_WORK_TREE", None)
    env.pop("GIT_INDEX_FILE", None)
    env.pop("GIT_OBJECT_DIRECTORY", None)
    env.pop("GIT_ALTERNATE_OBJECT_DIRECTORIES", None)

    anc_result = subprocess.run(
        ["git", "-C", full_path, "merge-base", "--is-ancestor", base_sha, staged_sha],
        capture_output=True, env=env,
    )

    if anc_result.returncode != 0:
        # Freshness bump: staged 等于子模块自身 origin/main 时放行
        # (根 pin 对齐远端 main；旧 pin 可能是已废弃侧支，FF 判定不适用).
        env2 = env.copy()
        remote_main = subprocess.run(
            ["git", "-C", full_path, "rev-parse", "-q", "--verify", "origin/main"],
            capture_output=True, text=True, env=env2,
        )
        if remote_main.returncode == 0 and remote_main.stdout.strip() == staged_sha:
            return True, f"{sub_path} 对齐 origin/main ({staged_sha[:12]})"
        # 检查 known-debt 指纹
        import hashlib
        fingerprint = hashlib.sha256(f"{sub_path}\n{base_sha}\n{staged_sha}".encode()).hexdigest()[:16]
        debt_path = os.path.join(root, ".omo/_truth/registry/gate-known-debt.yaml")
        if os.path.exists(debt_path):
            with open(debt_path, encoding="utf-8") as f:
                if fingerprint in f.read():
                    return True, f"{sub_path} known-debt 豁免 ({fingerprint})"
        return False, f"{sub_path} 不是 fast-forward (base={base_sha[:12]}, staged={staged_sha[:12]})"

    return True, f"{sub_path} fast-forward 校验通过"


def main() -> int:
    parser = argparse.ArgumentParser(description="统一子模块守卫")
    parser.add_argument("--staged", action="store_true", help="检查 staged 子模块变更 (pre-commit)")
    parser.add_argument("--merge", action="store_true", help="merge 模式 (跳过祖先检查)")
    args = parser.parse_args()

    root = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()

    merge_mode = args.merge

    if args.staged:
        submodules = get_staged_submodules(root)
    else:
        submodules = get_submodules(root)

    if not submodules:
        return 0

    failed = 0
    for sub in submodules:
        ok, msg = check_submodule(sub, root, merge_mode)
        if not ok:
            print(f"❌ {msg}", file=sys.stderr)
            failed += 1
        else:
            print(f"✅ {msg}", file=sys.stderr)

    return 1 if failed > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
