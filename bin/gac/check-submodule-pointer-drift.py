#!/usr/bin/env python3
"""子模块指针漂移检测 (BET-Y1Q2-T1-05).

比对根仓 index/HEAD gitlink vs 子模块 origin/main HEAD, 检测指针错位.
错位场景: 根仓指针指向 side branch commit, 子模块 main 已前进但根仓未跟进.

用法:
  python3 bin/gac/check-submodule-pointer-drift.py           # 检测 (读 index)
  python3 bin/gac/check-submodule-pointer-drift.py --from-head  # 检测 (读 HEAD)
  python3 bin/gac/check-submodule-pointer-drift.py --fix      # 自动对齐 (dry-run)
  python3 bin/gac/check-submodule-pointer-drift.py --fix --apply  # 实际修改 index
  python3 bin/gac/check-submodule-pointer-drift.py --json      # JSON 输出
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def _git_local_env_vars() -> frozenset[str]:
    """Return Git variables that must not cross repository boundaries."""
    result = subprocess.run(
        ["git", "rev-parse", "--local-env-vars"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    return frozenset(result.stdout.split())


def _git_env(cwd: Path | None) -> dict[str, str]:
    """Clear superproject-local Git state before entering a submodule.

    Git hooks export GIT_DIR/GIT_WORK_TREE for the superproject. Merely changing
    ``cwd`` is therefore insufficient and makes every submodule command resolve
    against the root worktree.
    """
    env = os.environ.copy()
    if cwd is None or cwd.resolve() == REPO_ROOT.resolve():
        return env
    for name in _git_local_env_vars():
        env.pop(name, None)
    return env


def _git(*args: str, cwd: Path | None = None) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=cwd or REPO_ROOT,
        env=_git_env(cwd),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return ""
    return result.stdout.strip()


class GitLayoutError(RuntimeError):
    """The selected root surface could not be measured."""


def _checked_git(*args: str, allow_no_matches: bool = False) -> str:
    try:
        result = subprocess.run(
            ["git", *args], cwd=REPO_ROOT, env=_git_env(None),
            capture_output=True, text=True, check=False, timeout=15,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise GitLayoutError("GIT_LAYOUT_UNAVAILABLE") from exc
    if result.returncode != 0:
        if allow_no_matches and result.returncode == 1 and not result.stdout and not result.stderr:
            return ""
        raise GitLayoutError("GIT_LAYOUT_READ_FAILED")
    return result.stdout


def get_submodules(from_head: bool = False) -> list[str]:
    # Read declarations from the same selected root surface as the pointers.
    # Missing/malformed input is not equivalent to a valid empty declaration list.
    ref = "HEAD:.gitmodules" if from_head else ":.gitmodules"
    _checked_git("cat-file", "-e", ref)
    output = _checked_git(
        "config", "--null", "--blob", ref, "--get-regexp", r"^submodule\..*\.path$",
        allow_no_matches=True,
    )
    paths = []
    for row in output.split("\0"):
        if not row:
            continue
        if "\n" not in row:
            raise GitLayoutError("GIT_DECLARATION_MALFORMED")
        _, path = row.split("\n", 1)
        candidate = Path(path)
        if (not path or candidate.is_absolute() or candidate.as_posix() != path
                or any(part in {".", ".."} for part in path.split("/"))
                or "\n" in path or path in paths):
            raise GitLayoutError("GIT_DECLARATION_MALFORMED")
        paths.append(path)
    return paths


def get_gitlink_inventory(from_head: bool = False) -> dict[str, str]:
    """Checked snapshot of actual 160000 entries. Neither error nor conflict is empty."""
    output = _checked_git("ls-tree", "-r", "-z", "HEAD") if from_head else _checked_git("ls-files", "--stage", "-z")
    links = {}
    for row in output.split("\0"):
        if not row:
            continue
        try:
            meta, path = row.split("\t", 1)
            mode, value, last = meta.split()
        except ValueError as exc:
            raise GitLayoutError("GIT_LAYOUT_MALFORMED") from exc
        if not from_head and last != "0":
            raise GitLayoutError("GIT_INDEX_UNMERGED")
        if mode != "160000":
            continue
        if from_head and value != "commit":
            raise GitLayoutError("GIT_LAYOUT_MALFORMED")
        sha = last if from_head else value
        if len(sha) != 40 or any(c not in "0123456789abcdef" for c in sha) or path in links:
            raise GitLayoutError("GIT_LAYOUT_MALFORMED")
        links[path] = sha
    return links

def get_gitlink(sub_path: str, from_head: bool = False) -> str | None:
    if from_head:
        output = _git("ls-tree", "HEAD", "--", sub_path)
        if not output:
            return None
        parts = output.split()
        if len(parts) >= 3 and parts[0] == "160000":
            return parts[2]
        return None
    output = _git("ls-files", "--stage")
    for line in output.splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        mode, sha1, stage, path = parts[0], parts[1], parts[2], parts[3]
        if mode == "160000" and stage == "0" and path == sub_path:
            return sha1
    return None


def get_submodule_origin_main(sub_path: str, *, fetch: bool = True) -> str | None:
    sub_dir = REPO_ROOT / sub_path
    if not (sub_dir / ".git").exists() and not (sub_dir / ".git").is_file():
        return None
    if fetch:
        try:
            subprocess.run(
                ["git", "fetch", "origin", "--quiet"],
                cwd=sub_dir,
                env=_git_env(sub_dir),
                capture_output=True,
                check=False,
                timeout=15,
            )
        except subprocess.TimeoutExpired:
            # A stale remote probe must not wedge pre-push; use the last fetched ref.
            pass
    sha = _git("rev-parse", "origin/main", cwd=sub_dir)
    return sha if sha else None


def is_ancestor(commit: str, ancestor: str, sub_path: str) -> bool:
    sub_dir = REPO_ROOT / sub_path
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", commit, ancestor],
        cwd=sub_dir,
        env=_git_env(sub_dir),
        capture_output=True,
        check=False,
    )
    return result.returncode == 0


def _is_shallow(sub_path: str) -> bool:
    sub_dir = REPO_ROOT / sub_path
    if (sub_dir / ".git").is_file():
        git_dir = (sub_dir / ".git").read_text().split("gitdir: ")[-1].strip()
        shallow = Path(sub_dir) / git_dir / "shallow"
    else:
        shallow = sub_dir / ".git" / "shallow"
    return shallow.exists()


# 声明面: 指针相同(aligned)不等于内容相同 —— 判据只比指针时, 一次 re-pin 就能让
# 声明面里「pin 缺席而 origin/main 存在」的条目从根仓可见面消失且门禁仍绿
# (债 OMO-DEBT-SUBMODULE-DRIFT-GATE-SILENCED-BY-POINTER-MOVE)。这里在 behind 分支
# 附上声明面文件集差, 让「指针落后」与「内容缺口」分开可见。
DECLARATION_SURFACES = {
    "projects/ecos": "src/ecos/ssot/mof/m1/governance",
}


def declaration_surface_drift(sub_path: str, gitlink: str, origin_main: str) -> dict | None:
    """比对 pin 与 origin/main 在声明面上的文件集 (fail-safe: 取不到即 unverifiable)。"""
    decl = DECLARATION_SURFACES.get(sub_path)
    if not decl:
        return None
    sub = REPO_ROOT / sub_path

    def names(commit: str) -> set[str]:
        out = _git("ls-tree", "-r", "--name-only", commit, "--", decl, cwd=sub)
        return {line for line in out.splitlines() if line.strip()}

    try:
        pin, main = names(gitlink), names(origin_main)
    except Exception:  # noqa: BLE001 — 对象缺失/浅克隆时不下结论
        return {"unverifiable": True}
    if not pin and not main:
        # 子仓未检出/对象缺失时 ls-tree 返回空集, 与「两侧都无声明」同形 —— 必须报
        # unverifiable, 否则「没核对」会被读成「无漂移」。
        return {"unverifiable": True}
    missing, extra = sorted(main - pin), sorted(pin - main)
    if not missing and not extra:
        return None
    return {"missing_in_pin": missing, "extra_in_pin": extra}


def check_drift(sub_path: str, from_head: bool = False, *, fetch: bool = True) -> dict | None:
    gitlink = get_gitlink(sub_path, from_head=from_head)
    if not gitlink:
        return None

    origin_main = get_submodule_origin_main(sub_path, fetch=fetch)
    if not origin_main:
        return {"submodule": sub_path, "status": "skip", "reason": "no origin/main"}

    if gitlink == origin_main:
        return {"submodule": sub_path, "status": "aligned", "gitlink": gitlink[:12]}

    if is_ancestor(gitlink, origin_main, sub_path):
        result = {
            "submodule": sub_path,
            "status": "behind",
            "gitlink": gitlink[:12],
            "origin_main": origin_main[:12],
            "detail": "gitlink is ancestor of origin/main (stale but reachable)",
        }
        drift = declaration_surface_drift(sub_path, gitlink, origin_main)
        if drift is not None:
            result["content_drift"] = drift
        return result

    if is_ancestor(origin_main, gitlink, sub_path):
        return {
            "submodule": sub_path,
            "status": "ahead",
            "gitlink": gitlink[:12],
            "origin_main": origin_main[:12],
            "detail": "gitlink is ahead of origin/main (local has unpushed commits, non-blocking)",
        }

    # shallow clone (CI fetch-depth:1) 无法判断祖先关系 → 两者 is_ancestor 均 False.
    # gitlink 是 checkout 出来的有效 commit (一定存在于本地), 非 bug → 视为 OK (不可判断).
    if _is_shallow(sub_path):
        return {
            "submodule": sub_path,
            "status": "unverifiable",
            "gitlink": gitlink[:12],
            "origin_main": origin_main[:12],
            "detail": "shallow clone (CI fetch-depth:1) — ancestry cannot be verified, non-blocking",
        }

    return {
        "submodule": sub_path,
        "status": "DIVERGED",
        "gitlink": gitlink[:12],
        "origin_main": origin_main[:12],
        "gitlink_full": gitlink,
        "origin_main_full": origin_main,
        "detail": "gitlink NOT on origin/main - code may be invisible from root",
        # 可归因性 (债 OMO-DEBT-SUBMODULE-DRIFT-VERDICT-FLIPS-ON-EXTERNAL-PUSH 选项 ①):
        # 两向都不是祖先时, 先回答「是子仓动了还是我动了」再决定处置。
        "hint": (
            "常见成因: 子仓侧把该分支 squash 落地成兄弟提交 (ahead → DIVERGED 翻转)。"
            "若本 PR 未改 gitlink, 红来自子仓侧事件; 解除方式: 子仓真合并, 或把 root 指针"
            "改成 origin/main tip。采样时刻见 sampled_at。"
        ),
    }


def fix_pointer(sub_path: str, apply: bool = False, *, fetch: bool = True) -> str:
    sub_dir = REPO_ROOT / sub_path
    origin_main = get_submodule_origin_main(sub_path, fetch=fetch)
    if not origin_main:
        return "skip: no origin/main"

    if apply:
        _git("update-index", "--cacheinfo", f"160000,{origin_main},{sub_path}")
        subprocess.run(
            ["git", "checkout", "--detach", origin_main],
            cwd=sub_dir,
            env=_git_env(sub_dir),
            capture_output=True,
            check=False,
        )
        return f"fixed -> {origin_main[:12]}"
    return f"would fix -> {origin_main[:12]}"


def report_layout_failure(args: argparse.Namespace, reason: str) -> int:
    if args.json:
        print(json.dumps({
            "results": [], "diverged": 0, "behind": 0, "scope_status": "INCOMPLETE",
            "coverage": None, "source_verification": "NOT_MEASURED", "reason": reason,
        }, indent=2))
    else:
        print(f"  INCOMPLETE: selected root Gitlink layout not measured ({reason})")
    return 2


def main() -> int:
    parser = argparse.ArgumentParser(description="子模块指针漂移检测")
    parser.add_argument("--fix", action="store_true", help="显示修复建议")
    parser.add_argument("--apply", action="store_true", help="实际执行修复")
    parser.add_argument("--json", action="store_true", help="JSON 输出")
    parser.add_argument("--strict", action="store_true", help="behind 也算 drift")
    parser.add_argument("--from-head", action="store_true", help="读 HEAD 而非 index")
    parser.add_argument(
        "--no-fetch",
        action="store_true",
        help="跳过逐子模块 git fetch，只用最近一次 fetch 到的 refs（测试用；网络慢时省 15s×N）",
    )
    args = parser.parse_args()

    try:
        submodules = get_submodules(args.from_head)
        gitlinks = get_gitlink_inventory(args.from_head)
        if set(gitlinks) - set(submodules):
            raise GitLayoutError("UNDECLARED_GITLINK")
    except GitLayoutError as exc:
        return report_layout_failure(args, str(exc))
    results = []
    diverged = []
    behind = []
    # 采样时刻: 判决依赖「查子仓 origin/main 的那一刻它在哪」, 不带时刻的红无法归因。
    # pre-push 钩子需兼容 Python 3.9, 而 datetime.UTC 是 3.11+ ⇒ 用 timezone.utc
    sampled_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")  # noqa: UP017

    for sub in sorted(submodules):
        if sub not in gitlinks:
            r = {
                "submodule": sub, "status": "skip", "layout": "DETACHED_DECLARATION",
                "reason": "gitlink pointer not applicable; source lock verification is separate",
            }
        else:
            r = check_drift(sub, from_head=args.from_head, fetch=not args.no_fetch)
            if r is None or (r.get("gitlink") is not None and r["gitlink"] != gitlinks[sub][:12]):
                return report_layout_failure(args, "GITLINK_SNAPSHOT_CHANGED_OR_UNAVAILABLE")
            r["layout"] = "GITLINK"
        r["sampled_at"] = sampled_at
        results.append(r)
        if r["status"] == "DIVERGED":
            diverged.append(r)
        elif r["status"] == "behind":
            behind.append(r)

    # Before scoring or any write, make sure the selected root surface did
    # not change during the external child probes.
    try:
        if get_submodules(args.from_head) != submodules or get_gitlink_inventory(args.from_head) != gitlinks:
            return report_layout_failure(args, "GITLINK_SNAPSHOT_CHANGED_OR_UNAVAILABLE")
        targets = diverged + (behind if args.strict else [])
        if args.apply and targets:
            index_links = get_gitlink_inventory(False)
            if any(index_links.get(r["submodule"]) != gitlinks[r["submodule"]] for r in targets):
                return report_layout_failure(args, "FIX_INDEX_GITLINK_MISMATCH")
    except GitLayoutError as exc:
        return report_layout_failure(args, str(exc))
    if args.fix or args.apply:
        for r in targets:
            fix_msg = fix_pointer(r["submodule"], apply=args.apply, fetch=not args.no_fetch)
            r["fix"] = fix_msg

    measured = sum(r["layout"] == "GITLINK" and r["status"] not in {"skip", "unverifiable"} for r in results)
    coverage = {
        "root_surface": "HEAD" if args.from_head else "INDEX",
        "declared_count": len(submodules),
        "gitlink_count": len(gitlinks),
        "detached_declaration_count": len(submodules) - len(gitlinks),
        "measured_gitlink_count": measured,
        "unmeasured_gitlink_count": len(gitlinks) - measured,
    }
    scope_status = "NOT_APPLICABLE" if not gitlinks else ("MEASURED" if measured == len(gitlinks) else "PARTIAL")
    if args.json:
        print(
            json.dumps(
                {
                    "results": results, "diverged": len(diverged), "behind": len(behind),
                    "scope_status": scope_status, "coverage": coverage, "source_verification": "NOT_MEASURED",
                },
                indent=2,
            )
        )
    else:
        for r in results:
            status = r["status"]
            sub = r["submodule"]
            if status == "aligned":
                print(f"  OK {sub}: {r['gitlink']}")
            elif status == "behind":
                print(f"  WARN {sub}: {r['gitlink']} <- origin/main {r['origin_main']} ({r.get('detail', '')})")
            elif status == "ahead":
                print(f"  OK {sub}: {r['gitlink']} (ahead of origin/main {r['origin_main']}, non-blocking)")
            elif status == "unverifiable":
                print(f"  UNMEASURED {sub}: {r['gitlink']} (shallow — ancestry unverifiable, non-blocking)")
            elif status == "DIVERGED":
                print(
                    f"  FAIL {sub}: {r['gitlink']} NOT on origin/main {r['origin_main']}"
                    f" (sampled_at={r.get('sampled_at', '?')})"
                )
                print(
                    f"       full: gitlink={r.get('gitlink_full', r['gitlink'])}"
                    f" origin/main={r.get('origin_main_full', r['origin_main'])}"
                )
                print(f"       hint: {r.get('hint', '')}")
            elif status == "skip":
                print(f"  SKIP {sub}: {r.get('reason', 'skipped')}")
            if "fix" in r:
                print(f"       -> {r['fix']}")

        print()
        total = len(results)
        aligned = sum(1 for r in results if r["status"] == "aligned")
        ahead_n = sum(1 for r in results if r["status"] == "ahead")
        unverifiable_n = sum(1 for r in results if r["status"] == "unverifiable")
        print(
            f"  Total: {total} declarations | {len(gitlinks)} Gitlinks | "
            f"{coverage['detached_declaration_count']} detached declarations | "
            f"{aligned} aligned | {ahead_n} ahead | {unverifiable_n} unverifiable | "
            f"{len(behind)} behind | {len(diverged)} DIVERGED"
        )
        print(f"  Gitlink coverage: {scope_status} ({measured}/{len(gitlinks)} measured); source verification NOT_MEASURED")

    if diverged:
        if not args.json:
            print(f"\n  {len(diverged)} DIVERGED - root pointer targets side branch, code may be invisible!")
            if not args.fix and not args.apply:
                print("  Run --fix for fix suggestions, --fix --apply to execute")
        return 1

    if behind and args.strict:
        if not args.json:
            print(f"\n  {len(behind)} behind (strict mode)")
        return 1

    if not args.json:
        if scope_status == "NOT_APPLICABLE":
            print("\n  NOT_APPLICABLE: no actual Gitlink pointer to compare")
        elif scope_status == "PARTIAL":
            print("\n  PARTIAL: no measured divergence; some applicable Gitlinks are unmeasured")
        elif all(r["layout"] != "GITLINK" or r["status"] == "aligned" for r in results):
            print("\n  ALL APPLICABLE GITLINKS ALIGNED")
        else:
            print(f"\n  No divergence ({len(behind)} behind, other reachable pointers non-blocking)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
