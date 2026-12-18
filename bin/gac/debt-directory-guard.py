#!/usr/bin/env python3
"""
统一债务目录守卫 — 检查 .omo/debt/ 下是否有 staged 删除.

只拦两类: (a) 文件真的没了的删除; (b) canonical 面 (items/ 与未在派生清单里的
路径) 的取消跟踪。债务派生面 (dashboard/dispatch/campaign/reporting/
action-packet/review-queue/owner-routing/reviews 与 registry.yaml, 见 .gitignore)
由 items/ + metrics 重建, 取消跟踪是收敛 tracked-but-ignored 的正当操作 ——
本地文件与 git 历史都还在, 可逆, 故放行。
"""
import subprocess
import sys
from pathlib import Path

DERIVED_CATEGORIES = {
    "dashboard", "dispatch", "campaign", "reporting",
    "action-packet", "review-queue", "owner-routing", "reviews",
}
DERIVED_FILES = {"registry.yaml"}


def _is_derived(path: str) -> bool:
    parts = Path(path).parts
    if len(parts) >= 3 and parts[0] == ".omo" and parts[1] == "debt":
        return parts[2] in DERIVED_CATEGORIES or parts[2] in DERIVED_FILES
    return False


def main() -> int:
    result = subprocess.run(
        ["git", "status", "--short", "--", ".omo/debt/"],
        capture_output=True, text=True, check=True,
    )
    deleted: list[str] = []
    untracked: list[str] = []
    for line in result.stdout.splitlines():
        if not (line.startswith("D") or line.startswith(" D")):
            continue
        path = line[3:].strip()
        if path and _is_derived(path) and Path(path).exists():
            untracked.append(line)
            continue
        deleted.append(line)
    if untracked:
        print("ℹ️ .omo/debt/ 派生面为取消跟踪 (工作树文件保留, 不拦):", file=sys.stderr)
        for line in untracked:
            print(f"   {line}", file=sys.stderr)
    if deleted:
        print("❌ .omo/debt/ 下有关联删除文件:", file=sys.stderr)
        for line in deleted:
            print(f"   {line}", file=sys.stderr)
        print("⛔ 拒绝提交 — 债务文件只能通过 omo debt CLI 管理", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
