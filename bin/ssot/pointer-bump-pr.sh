#!/usr/bin/env bash
# pointer-bump-pr.sh — 子模块指针抬升 orchestrator (一条命令: 指针提交 + 派生文档 + PR + 可选自动合并)
#
# 用法: bin/ssot/pointer-bump-pr.sh <submodule-path> [--sha <sha>] [--merge] [--timeout <sec>=900]
#
# 背景 (#5879/#5888): 每次指针抬升被 pre-commit 钩子咬 3-4 轮 —
#   漏 fetch origin main (submodule-guard freshness 红) / 派生文档与 bos-registry
#   镜像漂移 / lane 混提交。本命令把全部前置步骤固化:
#
# 流程:
#   1. 拒检: 根仓必须干净 (除目标子模块路径外) — 否则 exit 2
#   2. git -C <sub> fetch origin main  (对象 + origin/main 刷新 ⇒ submodule-guard ff 校验放行)
#   3. 无 --sha 时取 git ls-remote origin refs/heads/main tip (唯一远端真相源);
#      有 --sha 时校验对象存在 (cat-file -e)
#   4. git update-index --cacheinfo 160000,<sha>,<sub> → commit #1 (仅 gitlink, lane=submodule_pointer)
#   5. agora 时: uv run --with pyyaml python bin/ssot/sync-bos-registry.py --write
#      然后 make sync-all-docs; 有变更 → commit #2 (lane=docs/docs_data)
#   6. push + gh pr create (--base main)
#   7. --merge: 轮询 statusCheckRollup 全 COMPLETED 且无失败 → gh pr merge --squash --admin
#      超时 --timeout 秒 → exit 3
#
# 退出码: 0 成功 | 2 脏树/用法错 | 3 CI 轮询超时 | 4 PR 命令失败
set -euo pipefail

ROOT="$(git rev-parse --show-toplevel)"
cd "$ROOT"

sub=""
sha_arg=""
do_merge=0
timeout_sec=900

while [ "$#" -gt 0 ]; do
  case "$1" in
    --sha)       sha_arg="${2:-}"; shift 2 ;;
    --sha=*)     sha_arg="${1#--sha=}"; shift ;;
    --merge)     do_merge=1; shift ;;
    --timeout)   timeout_sec="${2:-}"; shift 2 ;;
    -h|--help)   sed -n '2,20p' "$0"; exit 0 ;;
    *)           [ -z "$sub" ] && sub="$1" && shift || { echo "用法: $0 <submodule-path> [--sha <sha>] [--merge] [--timeout <sec>]" >&2; exit 2; } ;;
  esac
done
[ -n "$sub" ] || { echo "用法: $0 <submodule-path> [--sha <sha>] [--merge] [--timeout <sec>]" >&2; exit 2; }
case "$timeout_sec" in (*[!0-9]*|"") echo "❌ --timeout 需要正整数" >&2; exit 2;; esac

# gh 不在默认 cron PATH — 前置兜底 (照 cron_pr_publish.py)
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$HOME/.local/bin:$PATH"

# ── 1. 拒检: 干净树 (允许仅目标子模块变更) ────────────────────────────
if [ -n "$(git status --porcelain | grep -v "^.. $sub\$")" ]; then
  echo "❌ 工作树不干净 (存在 $sub 之外的变更) — 在干净 worktree 运行" >&2
  git status --porcelain | grep -v "^.. $sub\$" | head -10 >&2
  exit 2
fi

sub_url=$(git config --file .gitmodules --get "submodule.$sub.url" || true)
[ -n "$sub_url" ] || { echo "❌ 找不到子模块 $sub 的 URL 配置" >&2; exit 2; }

sub_name="$(basename "$sub")"
branch="chore/bump-${sub_name}-$(date +%y%m%d%H%M)"

# ── 2. fetch origin main (freshness 通道: staged == 子模块 origin/main 时放行) ──
if ! git -C "$sub" fetch origin main 2>/dev/null; then
  echo "⚠️  git -C $sub fetch origin main 失败 (子模块可能未 init) — 继续, submodule-guard 可能拒" >&2
fi

# ── 3. 目标 SHA 解析 ─────────────────────────────────────────────────
if [ -z "$sha_arg" ]; then
  remote_main=$(git ls-remote "$sub_url" refs/heads/main)
  main_tip=$(printf '%s\n' "$remote_main" | awk '$2 == "refs/heads/main" {print $1}')
  printf '%s' "$main_tip" | grep -qE '^[0-9a-fA-F]{40}$' \
    || { echo "❌ ls-remote 未返回 $sub 远端 main 的合法 SHA" >&2; exit 2; }
  new_sha="$main_tip"
else
  new_sha="$sha_arg"
  git -C "$sub" cat-file -e "$new_sha^{commit}" 2>/dev/null \
    || { echo "❌ $new_sha 在 $sub 本地对象库不存在 (先 fetch)" >&2; exit 2; }
fi
short_sha="${new_sha:0:7}"
echo "🎯 抬升 $sub → $short_sha"

git checkout -b "$branch" >/dev/null 2>&1 || { echo "❌ 无法创建分支 $branch" >&2; exit 4; }

# ── 4. commit #1: 仅 gitlink (lane=submodule_pointer) ─────────────────
old_sha=$(git ls-files -s -- "$sub" | awk '{print $2}')
git update-index --cacheinfo 160000,"$new_sha","$sub"
if ! git commit -m "chore(submodule): $sub → $short_sha" >/dev/null; then
  git update-index --cacheinfo 160000,"$old_sha","$sub" || true
  echo "❌ 指针提交失败, 已回滚 index" >&2
  exit 4
fi
echo "✅ commit #1: $sub → $short_sha"

# ── 5. agora 派生文档 + bos-registry 镜像 (lane=docs) ──────────────────
synced=0
if [ "$sub" = "projects/agora" ] && [ -f "bin/ssot/sync-bos-registry.py" ]; then
  if ( uv run --with pyyaml python bin/ssot/sync-bos-registry.py --write ) >/dev/null 2>&1 \
     && git add .omo/_knowledge/bos-registry.json; then
    synced=1
    echo "✅ bos-registry 镜像已同步 + staged"
  else
    echo "⚠️  bos-registry sync 失败 — 需手动: uv run --with pyyaml python bin/ssot/sync-bos-registry.py --write" >&2
  fi
fi
if make sync-all-docs >/dev/null 2>&1; then
  if [ -n "$(git status --porcelain)" ]; then
    git add -A
    git commit -m "docs: sync-all-docs 派生文档 (随 $sub 指针)" >/dev/null \
      && echo "✅ commit #2: 派生文档已提交" \
      || { echo "❌ 派生文档提交失败" >&2; exit 4; }
  else
    echo "ℹ️  sync-all-docs 无变更 (跳过 commit #2)"
  fi
else
  echo "⚠️  make sync-all-docs 失败 — 若 PR 报 check-docs-drift 红, 在本 worktree 重跑并追加提交" >&2
  [ "$synced" = "1" ] && { git add .omo/_knowledge/bos-registry.json; git commit -m "docs: bos-registry 镜像 (随 $sub 指针)" >/dev/null && echo "✅ commit #2 (仅 bos-registry)" ; }
fi
# ── 6. push + gh pr create ───────────────────────────────────────────
echo "🚀 推送分支 $branch 并创建 PR..."
git push -u origin "$branch" >/dev/null 2>&1 || { echo "❌ 分支推送失败: $branch" >&2; exit 4; }

pr_url=$(gh pr create --base main --head "$branch" \
  --title "chore(submodule): $sub → $short_sha" \
  --body "子模块 $sub 指针抬升至 $short_sha (由 pointer-bump-pr.sh 自动生成)。" 2>&1) \
  || { echo "❌ gh pr create 失败: $pr_url" >&2; exit 4; }

pr_num=$(printf '%s\n' "$pr_url" | grep -oE '[0-9]+$' | head -1)
[ -n "$pr_num" ] || { echo "❌ 无法从 PR URL 解析编号: $pr_url" >&2; exit 4; }
echo "✅ PR #$pr_num: $pr_url"

# ── 7. --merge: CI 轮询 + squash 合并 ─────────────────────────────────
if [ "$do_merge" = "1" ]; then
  echo "⏳ 轮询 CI (timeout ${timeout_sec}s)..."
  waited=0
  while [ "$waited" -lt "$timeout_sec" ]; do
    checks_json=$(gh pr view "$pr_num" --json statusCheckRollup,state 2>/dev/null) || { sleep 15; waited=$((waited+15)); continue; }
    state=$(printf '%s' "$checks_json" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("state",""))')
    if [ "$state" = "MERGED" ]; then echo "✅ PR #$pr_num 已合并"; exit 0; fi
    if [ "$state" = "CLOSED" ]; then echo "❌ PR #$pr_num 被关闭" >&2; exit 4; fi
    verdict=$(printf '%s' "$checks_json" | python3 -c '
import json, sys
rollup = json.load(sys.stdin).get("statusCheckRollup") or []
def outcome(c):
    # check-run 形状: status=COMPLETED + conclusion=SUCCESS/FAILURE...
    # commit-status 形状: status=success/failure/pending (无 conclusion)
    if c.get("conclusion"):
        return c["conclusion"]
    return c.get("status") or ""
verdicts = {outcome(c) for c in rollup}
bad = verdicts & {"FAILURE", "TIMED_OUT", "ACTION_REQUIRED", "failure", "error", "timed_out"}
if bad:
    print("FAILED")
elif rollup and all(o in {"SUCCESS", "success", "NEUTRAL", "SKIPPED"} for o in verdicts):
    print("GREEN")
else:
    print("PENDING")
' 2>/dev/null || echo PENDING)
    if [ "$verdict" = "GREEN" ]; then
      gh pr merge "$pr_num" --squash --admin >/dev/null 2>&1 \
        && { echo "✅ PR #$pr_num 已 squash --admin 合并"; exit 0; } \
        || { echo "❌ gh pr merge 失败" >&2; exit 4; }
    fi
    if [ "$verdict" = "FAILED" ]; then
      echo "❌ CI 失败 — 失败 check:" >&2
      printf '%s' "$checks_json" | python3 -c '
import json, sys
for c in json.load(sys.stdin).get("statusCheckRollup") or []:
    if (c.get("conclusion") in {"FAILURE", "TIMED_OUT", "ACTION_REQUIRED"}) or (c.get("status") in {"FAILURE", "TIMED_OUT", "ACTION_REQUIRED"}):
        print("  -", c.get("name") or c.get("context"), "→", c.get("conclusion") or c.get("status"))
' >&2
      exit 1
    fi
    sleep 15; waited=$((waited+15))
  done
  echo "❌ CI 轮询超时 (${timeout_sec}s) — PR #$pr_num 留待人工处理" >&2
  exit 3
fi
echo "ℹ️  未传 --merge: PR #$pr_num 待人工合并"
