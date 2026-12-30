#!/bin/bash
# gac-worktree.sh — GaC worktree per session (ADR-0106, P2, 多 agent 并行终态)
#
# 多 agent 并行的物理隔离: 每 session 独立 worktree + 分支, 各改各的, PR 合并.
# 治本 concurrent-agent-contention (共享工作树撞车 → worktree 隔离).
#
# 用法:
#   gac-worktree.sh claim [--full] <session>  # 创建 worktree + 分支 work/<session>
#                                         # --actor-id <id> → agent/<id>/<session>
#                                         # 默认浅 init 子模块 (--depth 1, 快);
#                                         # --full 或 GAC_FULL_SUBMODULE_INIT=1 恢复完整 init
#   gac-worktree.sh submit [--strict] <session>  # proposal-only → MANAGED_SUCCESSOR_REQUIRED
#                                         # --strict: 子模块 pointer 不可达时阻止提案
#   gac-worktree.sh merge <session>      # squash 合并 PR + release worktree + 删分支
#   gac-worktree.sh release <session>    # 清理 worktree (手动, 合并后)
#   gac-worktree.sh bump-fast <submodule-path> [--sha <sha>|--latest-main]
#                                         # 流程内快速更新单个子模块指针
#   gac-worktree.sh guard-submodules [--fix]  # T10-161: gitlink 新鲜度 + remote 完整性守卫 (advisory)
#   gac-worktree.sh list                 # 列所有 worktree
#
# session 命名: 只允许 [a-z0-9-] (防 git 分支非法字符), 如 "fix-route-bug".
# 模式: 主仓 worktree (子模块共享). 子模块撞车则需独立 worktree (Phase 1 验证后定).
# 对标: git worktree + PR 流程 (Linux kernel / Devin / Codex).
# 落地计划: docs/AGENT-ISOLATION-ROLLOUT.md (Phase 1).

set -euo pipefail

# Canonical root remote resolution (fail closed if wrong remote)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/resolve-root-remote.sh"

# WS_ROOT/WS_PARENT 可注入 (测试隔离用); 默认从 cwd 解析
WS_ROOT="${WS_ROOT:-$(git rev-parse --show-toplevel 2>/dev/null)}"
# 删除闸门共享检查(与 worktree-janitor.py 同一实现); 随本脚本走, 不随 WS_ROOT —— 测试/外部仓可把 WS_ROOT 指向别处
WORKTREE_HYGIENE_AUDIT="${WORKTREE_HYGIENE_AUDIT:-$SCRIPT_DIR/worktree-hygiene-audit.py}"
if [ -z "$WS_ROOT" ]; then
  echo "❌ 不在 git 仓库" >&2
  exit 1
fi
WS_PARENT="${WS_PARENT:-$(dirname "$WS_ROOT")}"

cmd="${1:-list}"
session="${2:-}"

# BET-Y1Q4-T10-128: 从 claim JSON 读 branch (fallback work/<session> 向后兼容)
resolve_branch_for() {
  local session="$1"
  local cj="$WS_ROOT/.omo/_delivery/branch-claims/${session}.json"
  if [ -f "$cj" ] && command -v python3 >/dev/null 2>&1; then
    local b
    b="$(python3 -c "import json,sys; print(json.load(open('$cj')).get('branch',''))" 2>/dev/null || true)"
    if [ -n "$b" ]; then
      printf '%s' "$b"
      return 0
    fi
  fi
  printf 'work/%s' "$session"
}

# BET-Y1Q4-T10-128: actor 解析 (claim 第三参数 > OMO_ACTOR > 默认 governance-agent)
resolve_actor() {
  local a="${1:-${OMO_ACTOR:-governance-agent}}"
  if ! printf '%s' "$a" | grep -qE '^[a-z][a-z0-9-]{1,30}$'; then
    echo "❌ actor 非法: '$a' (规则 [a-z][a-z0-9-]{1,30})" >&2
    exit 1
  fi
  printf '%s' "$a"
}

# session 名只允许小写字母/数字/连字符 (防 work/<session> 含 git 分支非法字符)
validate_session() {
  local s="$1"
  if ! printf '%s' "$s" | grep -qE '^[a-z0-9][a-z0-9-]*$'; then
    echo "❌ session 名非法: '$s' (只允许 [a-z0-9-], 首字符须字母/数字)" >&2
    exit 1
  fi
}

# PASW: Per-Agent Submodule Worktree (ADR-0371) — 高冲突子模块 per-agent 独立 worktree
# 设计文档: .omo/_knowledge/decisions/0371-pasw-submodule-isolation.md
# 核心函数在根 lib/pasw-core.sh (脚本在 bin/gac/, 需 ../../lib/ 到仓库根)
source "$(dirname "${BASH_SOURCE[0]}")/../../lib/pasw-core.sh"

# ── Worktree ownership check (fail-closed before any --force removal) ─────
# Bug: cleanup enumerates "$WS_PARENT"/ws-*/ by directory name only, so a
# directory that is a worktree of a DIFFERENT repository gets collected and
# then `git worktree remove --force`d from this repo's perspective.
# Real instance (2026-10-06): ~/ws-zhixing-dash-main is a worktree of
# ~/.local/share/zhixing-dashboard (remote starlink-awaken/zhixing-dashboard),
# is absent from this repo's `git worktree list`, yet cleanup reported it as
# reclaimable and would have rm -force'd it.
#
# Membership is decided by `git worktree list --porcelain` (git's own registry)
# rather than by the .git file's gitdir: prefix — that also covers the main
# worktree, whose .git is a directory rather than a file, and needs no
# assumption about which layout a foreign repo uses.
worktree_is_owned() {
  local candidate="$1"
  local real_path reg_path
  [ -d "$candidate" ] || return 1
  real_path=$(cd "$candidate" 2>/dev/null && pwd -P) || return 1
  [ -n "$real_path" ] || return 1
  while IFS= read -r reg_path; do
    [ -n "$reg_path" ] || continue
    if [ "$reg_path" = "$real_path" ]; then
      return 0
    fi
  done < <(git -C "$WS_ROOT" worktree list --porcelain 2>/dev/null | sed -n 's/^worktree //p')
  return 1
}

# ── Active branch-claim check (skip worktrees held by a concurrent agent) ──
# Bug: cleanup's reclaim decision had only TTL / ownership / dirty gates and
# never consulted the claim ledger, so a worktree whose branch is actively
# claimed (`.omo/_delivery/branch-claims/<session>.json`, gate=d2_branch_occupancy)
# was reported as reclaimable and `git worktree remove --force`d.
# Real instance (2026-10-07): ws-kos-mos-p0 (claim 33h) and ws-onboarding-deliver
# (claim 29h) both had live claim files yet appeared under "将回收".
#
# Note the canonical pruner does NOT cover this: prune-zombie-worktrees.py reads
# a DIFFERENT marker (~/.ws-<session>.claiming), which neither session had.
#
# The ledger's key is the BRANCH name, so the worktree's own HEAD branch is used.
# The ledger lives in the CANONICAL checkout, not in the invoking worktree:
# when cleanup runs from a worktree, WS_ROOT points at that worktree (whose
# .omo/_delivery/branch-claims is absent/empty), so resolving via WS_ROOT would
# silently find zero claims — measured 2026-10-07 (main区 15 个 vs worktree 0 个).
# bin/lib/repo_root.py's canonical_root is the authoritative read plane (ADR-0456).
# Lookup is fail-open (unreadable ledger ⇒ allow), matching resolve_branch_for's
# style and _cleanup_guard's "guard failure must not block cleanup" contract —
# but the decision itself is fail-closed: a claim found ⇒ always skip.
branch_claims_dir() {
  local rr="$WS_ROOT/bin/lib/repo_root.py"
  if [ -f "$rr" ] && command -v python3 >/dev/null 2>&1; then
    local cr
    cr="$(python3 "$rr" --json 2>/dev/null | python3 -c 'import json,sys
try: print(json.load(sys.stdin).get("canonical_root",""))
except Exception: print("")' 2>/dev/null || true)"
    if [ -n "$cr" ] && [ -d "$cr/.omo/_delivery/branch-claims" ]; then
      printf '%s' "$cr/.omo/_delivery/branch-claims"
      return 0
    fi
  fi
  printf '%s' "$WS_ROOT/.omo/_delivery/branch-claims"
}

branch_has_active_claim() {
  local branch="$1"
  [ -n "$branch" ] || return 1
  local claims_dir
  claims_dir="$(branch_claims_dir)"
  [ -d "$claims_dir" ] || return 1
  local f b
  for f in "$claims_dir"/*.json; do
    [ -f "$f" ] || continue
    b="$(python3 -c "import json,sys; print(json.load(open(sys.argv[1])).get('branch',''))" "$f" 2>/dev/null || true)"
    if [ "$b" = "$branch" ]; then
      return 0
    fi
  done
  return 1
}

# ── Fail-closed verification before --force worktree removal ──────────────
# Bug: git worktree remove (without --force) returns exit 128 on worktrees
# with initialized submodules even when everything is clean; --force succeeds.
# This function is the safety gate: dirty root/submodule → abort before removal.
verify_clean_for_force_removal() {
  local wt="$1"
  local dirty=""
  declare -p PASW_ISOLATED_SUBS_ARRAY >/dev/null 2>&1 || PASW_ISOLATED_SUBS_ARRAY=()

  # Use porcelain rather than only diff/diff --cached: it covers unstaged,
  # staged, and untracked changes in one fail-closed check.  .subtrees is an
  # ignored container, not root content; its linked repos are checked below.
  local root_status root_status_line
  if ! root_status=$(git -C "$wt" status --porcelain --untracked-files=all 2>/dev/null); then
    echo "❌ 无法检查 root worktree 状态, 拒绝释放: $wt" >&2
    return 1
  fi
  while IFS= read -r root_status_line; do
    [ -z "$root_status_line" ] && continue
    case "$root_status_line" in
      "?? $PASW_SUBTREE_DIR"|"?? $PASW_SUBTREE_DIR"/*) ;;
      *) dirty="${dirty}root has changes; " ;;
    esac
  done <<< "$root_status"

  # Every initialized ordinary submodule, including nested initialized ones,
  # must be clean before PASW or root worktree removal.
  local sub_path sub_status sub_paths
  if ! sub_paths=$(git -C "$wt" submodule foreach --quiet --recursive 'printf "%s\\n" "$displaypath"' 2>/dev/null); then
    echo "❌ 无法枚举已初始化子模块, 拒绝释放: $wt" >&2
    return 1
  fi
  while IFS= read -r sub_path; do
    [ -z "$sub_path" ] && continue
    if ! sub_status=$(git -C "$wt/$sub_path" status --porcelain --untracked-files=all 2>/dev/null); then
      echo "❌ 无法检查子模块状态, 拒绝释放: $wt/$sub_path" >&2
      return 1
    fi
    if [ -n "$sub_status" ]; then
      dirty="${dirty}submodule $sub_path has changes; "
    fi
  done <<< "$sub_paths"

  # Clean is not enough: a clean submodule can sit on commits that exist only in
  # this clone (gitlink bumped to an unpushed commit). --force removal deletes
  # them for good. Shared gate with worktree-janitor.py (rule: HEAD on some remote
  # branch). Deliberately abandoning that work: GAC_ALLOW_UNPUSHED_SUBMODULES=1.
  if [ "${GAC_ALLOW_UNPUSHED_SUBMODULES:-0}" != "1" ]; then
    local unpushed
    if ! unpushed=$(python3 "$WORKTREE_HYGIENE_AUDIT" --check-submodules "$wt" 2>&1); then
      dirty="${dirty}submodule commits on no remote branch: ${unpushed//$'\n'/, } (GAC_ALLOW_UNPUSHED_SUBMODULES=1 to discard); "
    fi
  fi

  # PASW worktrees live under an ignored root directory, so git status at the
  # root cannot protect them.  Check each existing PASW worktree explicitly.
  local sub sub_name pasw_wt pasw_status
  for sub in "${PASW_ISOLATED_SUBS_ARRAY[@]-}"; do
    [ -n "$sub" ] || continue
    sub_name=$(basename "$sub")
    pasw_wt="$wt/$PASW_SUBTREE_DIR/$sub_name"
    [ -d "$pasw_wt" ] || continue
    if ! git -C "$pasw_wt" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
      dirty="${dirty}PASW $sub has invalid worktree metadata; "
      continue
    fi
    if ! pasw_status=$(git -C "$pasw_wt" status --porcelain --untracked-files=all 2>/dev/null); then
      echo "❌ 无法检查 PASW worktree 状态, 拒绝释放: $pasw_wt" >&2
      return 1
    fi
    if [ -n "$pasw_status" ]; then
      dirty="${dirty}PASW $sub has changes; "
    fi
  done

  if [ -n "$dirty" ]; then
    echo "❌ worktree 不干净, 拒绝释放 ($dirty)" >&2
    git -C "$wt" status --short 2>/dev/null | head -10 >&2 || true
    return 1
  fi
  return 0
}

# PASW paths are exact, registered git worktrees.  Do not call the legacy
# pasw_cleanup helper here: it falls back to rm -rf when Git refuses removal,
# which would turn a failed safety operation into data loss.  This helper is
# called only after verify_clean_for_force_removal and stops on its first error.
remove_verified_pasw() {
  local wt="$1"
  local sub sub_name pasw_wt pasw_branch registrations

  # Preflight every registered path before touching the first child.  This
  # cannot make Git removal transactional, but catches invalid registrations
  # before a partial cleanup is possible.
  for sub in "${PASW_ISOLATED_SUBS_ARRAY[@]-}"; do
    [ -n "$sub" ] || continue
    sub_name=$(basename "$sub")
    pasw_wt="$wt/$PASW_SUBTREE_DIR/$sub_name"
    [ -d "$pasw_wt" ] || continue

    pasw_branch=$(git -C "$pasw_wt" rev-parse --abbrev-ref HEAD 2>/dev/null) || {
      echo "❌ PASW worktree 元数据无效, 拒绝释放: $pasw_wt" >&2
      return 1
    }
    if ! registrations=$(git -C "$wt/$sub" worktree list --porcelain 2>/dev/null); then
      echo "❌ 无法枚举 PASW worktree, 拒绝释放: $pasw_wt" >&2
      return 1
    fi
    if ! printf '%s\n' "$registrations" | grep -Fqx "worktree $pasw_wt"; then
      echo "❌ PASW worktree 未注册, 拒绝释放: $pasw_wt" >&2
      return 1
    fi
  done

  for sub in "${PASW_ISOLATED_SUBS_ARRAY[@]-}"; do
    [ -n "$sub" ] || continue
    sub_name=$(basename "$sub")
    pasw_wt="$wt/$PASW_SUBTREE_DIR/$sub_name"
    [ -d "$pasw_wt" ] || continue
    pasw_branch=$(git -C "$pasw_wt" rev-parse --abbrev-ref HEAD 2>/dev/null) || {
      echo "❌ PASW worktree 元数据无效, 拒绝释放: $pasw_wt" >&2
      return 1
    }
    if ! git -C "$wt/$sub" worktree remove --force "$pasw_wt"; then
      echo "❌ PASW worktree 清理失败, 拒绝继续释放: $pasw_wt" >&2
      return 1
    fi
    if [ -n "$pasw_branch" ] && [ "$pasw_branch" != "HEAD" ]; then
      git -C "$wt/$sub" branch -d "$pasw_branch" 2>/dev/null || true
    fi
    echo "   🧹 PASW: 已清理 $sub worktree"
  done

  rmdir "$wt/$PASW_SUBTREE_DIR" 2>/dev/null || true
}

# ── delivery-state merge-rescue (BET-Y2Q4-T10-209, belt-and-suspenders) ────
# worktree 内 `.omo/_delivery/agent-workflows/` (runs/ locks/ events.jsonl,
# .gitignore:12 忽略) 是**真实目录**时, 在 `git worktree remove --force` 之前
# merge 进 canonical 检出: 子项拷入 canonical 胜 (cp -Rn), events.jsonl 只
# 追加 canonical 没有的行 (从不覆盖)。内核侧自愈 symlink 桥 (delivery_anchor)
# 管新 run; 本函数兜底 7 个 legacy 真实目录 worktree —— 它们可能再也不跑内核
# 代码就被 release。symlink / 缺席 → no-op; 全程 best-effort, 永不阻断 git 移除。
# 用法: rescue_delivery_state <worktree-dir> (绝对路径; 任意 cwd 可调)。
rescue_delivery_state() {
  local wt_dir="${1:-}" d dest canonical repo_root_py cp_err="" events_pre=0 src_events=0
  [ -n "$wt_dir" ] || return 0
  d="$wt_dir/.omo/_delivery/agent-workflows"
  # 真实目录才 rescue; symlink 桥 (新内核) 或缺席 → no-op ([ -e ] && [ ! -L ])
  if [ ! -e "$d" ] || [ -L "$d" ] || [ ! -d "$d" ]; then
    return 0
  fi
  # canonical 解析与本脚本其余部分同源 (WS_ROOT / SCRIPT_DIR), 不写死主机路径。
  # repo_root.py 的 canonical_root() 走 $OMOSTATION_ROOT → ~/Workspace, 与
  # __file__ 反推无关 —— 所以从哪个检出调用都解析到同一个 canonical。
  repo_root_py="${WS_ROOT:-}/bin/lib/repo_root.py"
  if [ ! -f "$repo_root_py" ]; then
    repo_root_py="$SCRIPT_DIR/../lib/repo_root.py"
  fi
  canonical=""
  if [ -f "$repo_root_py" ] && command -v python3 >/dev/null 2>&1; then
    canonical="$({ python3 "$repo_root_py" --json 2>/dev/null || true; } \
      | python3 -c 'import json, sys
try:
    print(json.load(sys.stdin).get("canonical_root") or "")
except Exception:
    print("")' 2>/dev/null || true)"
  fi
  if [ -z "$canonical" ] || [ "$canonical" = "null" ] || [ ! -d "$canonical" ]; then
    echo "⚠️  rescue_delivery_state: 定位不到 canonical_root, 跳过 delivery-state 兜底: $d" >&2
    return 0
  fi
  dest="$canonical/.omo/_delivery/agent-workflows"
  # 同一物理目录 (理论上不会发生) → no-op, 防止 cp 拷向自身
  if [ -e "$dest" ]; then
    local d_phys="" dest_phys=""
    d_phys="$(cd "$d" 2>/dev/null && pwd -P)" || return 0
    dest_phys="$(cd "$dest" 2>/dev/null && pwd -P)" || return 0
    [ "$d_phys" = "$dest_phys" ] && return 0
  fi
  # 记录 cp 之前两边 events.jsonl 的存在性: 仅当两边先前都有时才走"追加"
  # (只有一边有 → cp -Rn 自己处理, 不重复追加 → 幂等)。
  if [ -f "$dest/events.jsonl" ]; then events_pre=1; fi
  if [ -f "$d/events.jsonl" ]; then src_events=1; fi
  if ! mkdir -p "$dest" 2>/dev/null; then
    echo "⚠️  rescue_delivery_state: 无法创建 $dest (best-effort, 继续移除)" >&2
    return 0
  fi
  # canonical 胜: 已存在的同名文件不被覆盖 (cp -Rn / --no-clobber 语义)。
  # macOS/BSD cp 在因 -n 跳过已有文件时**也退非 0 且不打印任何东西** —— 所以只把
  # stderr 非空当真失败; 真失败也只警告、继续 (events 追加与拷贝相互独立, rescue
  # 必须永不阻断调用方的 git worktree remove)。
  cp_err="$(cp -Rn "$d/." "$dest/" 2>&1)" || {
    if [ -n "$cp_err" ]; then
      echo "⚠️  rescue_delivery_state: 拷贝报告错误 (best-effort, 继续移除): $cp_err" >&2
    fi
  }
  if [ "$events_pre" -eq 1 ] && [ "$src_events" -eq 1 ]; then
    # 只追加 worktree 独有的行 (canonical 已有行逐字节保留); 行集合差 → 二次调用无新增, 幂等
    if ! python3 - "$d/events.jsonl" "$dest/events.jsonl" 2>/dev/null <<'PY'
import sys

src, dst = sys.argv[1], sys.argv[2]


def _lines(path):
    with open(path, encoding="utf-8", errors="surrogateescape") as fh:
        return [ln.rstrip("\n") for ln in fh if ln.strip()]


existing = set(_lines(dst))
fresh = [ln for ln in _lines(src) if ln not in existing]
if fresh:
    with open(dst, "a", encoding="utf-8", errors="surrogateescape") as fh:
        fh.write("".join(ln + "\n" for ln in fresh))
PY
    then
      echo "⚠️  rescue_delivery_state: events.jsonl 追加失败 (best-effort, 继续移除): $d/events.jsonl" >&2
    fi
  fi
  echo "   📦 rescued delivery state: $d → $dest"
  return 0
}

# ── 网络挂起防护 (2026-09-18, TLS 握手间歇性超时实证 x2) ──────────────
# macOS 无 GNU timeout: 此处用纯 bash 后台进程 + 轮询实现可移植超时.
# bash 3.2 兼容 (无关联数组/新式扩展). 用法:
#   gac_run_with_timeout <secs> <cmd...>; 超时返回 124, 否则透传子进程退出码.
gac_run_with_timeout() {
  local secs="$1"; shift
  "$@" &
  local _tpid=$!
  local _elapsed=0
  while kill -0 "$_tpid" 2>/dev/null; do
    if [ "$_elapsed" -ge "$secs" ]; then
      kill -TERM "$_tpid" 2>/dev/null || true
      sleep 2
      if kill -0 "$_tpid" 2>/dev/null; then
        kill -KILL "$_tpid" 2>/dev/null || true
      fi
      wait "$_tpid" 2>/dev/null || true
      return 124
    fi
    sleep 1
    _elapsed=$((_elapsed+1))
  done
  wait "$_tpid"
  return $?
}

# ── BET-Y1Q4-T10-161: gitlink 新鲜度 + remote 完整性守卫 ────────────────
# advisory: 恒 exit 0; --fix 仅做本地无网络子模块对齐 (不改根指针/URL).
# 事故实证: ① worktree 创建后未 init → 陈旧 gitlink 被提交 → 指针回退;
# ② origin URL 被并发会话改写成子仓 URL → 一切 origin/main 验证静默失效.
# T10-377: 子模块 init 后健康自检 (债 WORKTREE-CLAIM-SUBMODULE-INIT-POLLUTION).
# init rc=0 不等于产出干净: 2026-11-28 t362 worktree 实测三子模块
# 「gitdir 活/工作区未检出/index 批量 staged-D」(370/1261/301 文件) 且
# clone 版本落后父仓 pin。此处在 claim 时刻三查, 污染不再潜伏到
# pre-commit submodule-guard 才炸 (那时已搭上排障时间).
worktree_submodule_health_check() {
  local wt="$1" unhealthy=0 repaired=0
  local sub pin sub_head staged_d staged_other reflog_cnt
  while IFS= read -r sub; do
    [ -z "$sub" ] && continue
    [ ! -e "$wt/$sub/.git" ] && continue  # 未 init 的不查 (claim 允许按需)
    pin=$(git -C "$wt" ls-files -s -- "$sub" 2>/dev/null | awk '$1==160000{print $2; exit}')
    # 查 1: staged 批量删除 (污染主形态)
    staged_d=$(git -C "$wt/$sub" status --short 2>/dev/null | grep -c '^D ' || true)
    staged_d=${staged_d:-0}
    if [ "$staged_d" -gt 0 ]; then
      staged_other=$(git -C "$wt/$sub" status --short 2>/dev/null | grep -vc '^D ' || true)
      reflog_cnt=$(git -C "$wt/$sub" reflog 2>/dev/null | wc -l | tr -d ' ')
      if [ "${reflog_cnt:-99}" -le 2 ] && [ "${staged_other:-1}" -eq 0 ] && [ -n "$pin" ] \
         && git -C "$wt/$sub" cat-file -e "$pin^{commit}" 2>/dev/null; then
        # 污染指纹匹配 (reflog 单条 clone + 纯删零增 + pin 可达): 初始化事故
        # 专属形态, 不可能匹配真实工作 → 自动恢复到 pin (输出明细可审计).
        if git -C "$wt/$sub" reset --hard -q "$pin" 2>/dev/null; then
          echo "   🔧 [健康自检] $sub: 初始化污染指纹匹配 (staged-D ${staged_d}), 已恢复到 pin ${pin:0:10}"
          repaired=$((repaired+1))
        else
          echo "   ❌ [健康自检] $sub: 指纹匹配但 reset 失败 (pin ${pin:0:10})" >&2
          unhealthy=$((unhealthy+1))
        fi
      else
        echo "   ❌ [健康自检] $sub: ${staged_d} 个 staged 删除不匹配安全指纹 — 可能是真实工作, 未动" >&2
        echo "      人工核验: git -C $wt/$sub reflog | head -3; git -C $wt/$sub status --short | head -5" >&2
        unhealthy=$((unhealthy+1))
      fi
    fi
    # 查 2: HEAD vs gitlink pin (纯指针漂移, 无 staged-D 时)
    sub_head=$(git -C "$wt/$sub" rev-parse HEAD 2>/dev/null || true)
    if [ -n "$pin" ] && [ -n "$sub_head" ] && [ "$pin" != "$sub_head" ] && [ "$staged_d" -eq 0 ]; then
      if git -C "$wt/$sub" cat-file -e "$pin^{commit}" 2>/dev/null; then
        if git -C "$wt/$sub" checkout -q "$pin" 2>/dev/null; then
          echo "   🔧 [健康自检] $sub: HEAD≠pin 纯指针漂移, 已 checkout 到 pin ${pin:0:10}"
          repaired=$((repaired+1))
        else
          echo "   ❌ [健康自检] $sub: HEAD≠pin 且 checkout 失败" >&2
          unhealthy=$((unhealthy+1))
        fi
      else
        echo "   ⚠️ [健康自检] $sub: 本地缺 pin 对象 ${pin:0:10}" >&2
        echo "      修复: git -C $wt/$sub fetch <主仓同仓路径> $pin && git -C $wt/$sub reset --hard $pin" >&2
        unhealthy=$((unhealthy+1))
      fi
    fi
  done < <(git -C "$wt" submodule status 2>/dev/null | awk '{print $2}')
  if [ "$unhealthy" -gt 0 ]; then
    echo "   ⚠️ [健康自检] ${unhealthy} 个子模块需人工处理 (见上); pre-commit submodule-guard 会再拦" >&2
  elif [ "$repaired" -gt 0 ]; then
    echo "   ✅ [健康自检] 全部子模块健康 (自动恢复 ${repaired} 个)"
  fi
}

guard_submodules() {
  local fix="${1:-}"
  local root="$WS_ROOT"
  [ -f "$root/.gitmodules" ] || return 0
  local repaired="" failed="" skipped="" p
  while IFS= read -r p; do
    [ -z "$p" ] && continue
    if [ "$fix" = "--fix" ]; then
      # T252 (INV-1/2/3): 已有 .git 条目且可解析的检出不动其结构（并发 submodule
      # update 周期曾把外部管理的检出当无效目录先删后建，网络受限时留下空目录）；
      # 仅当本地含 pin 对象时非破坏性 checkout 对齐，缺对象跳过并 advisory。
      # 只对完全空缺（无 .git 条目）的路径执行原破坏性 update --init。
      if [ -e "$root/$p/.git" ] && git -C "$root/$p" rev-parse --git-dir >/dev/null 2>&1; then
        local pin="" head=""
        pin="$(git -C "$root" ls-files -s -- "$p" 2>/dev/null | awk '$1==160000{print $2; exit}')"
        head="$(git -C "$root/$p" rev-parse HEAD 2>/dev/null || true)"
        if [ -n "$pin" ] && [ -n "$head" ] && [ "$pin" != "$head" ]; then
          if git -C "$root/$p" cat-file -e "$pin^{commit}" 2>/dev/null; then
            if git -C "$root/$p" checkout -q "$pin" >/dev/null 2>&1; then
              repaired="$repaired $p"
            else
              failed="$failed $p"
            fi
          else
            # 本地无 pin 对象 → 不动检出（INV-4）
            skipped="$skipped $p"
          fi
        fi
      elif git -C "$root" submodule update --init --no-fetch -- "$p" >/dev/null 2>&1; then
        repaired="$repaired $p"
      else
        failed="$failed $p"
      fi
    else
      failed="$failed $p"
    fi
  done < <(git -C "$root" submodule status 2>/dev/null | grep -E '^[+-U]' | awk '{print $2}')
  if [ -n "$repaired" ]; then
    echo "   🔧 T10-161 gitlink 已对齐 pin (本地无网络):$repaired"
  fi
  if [ -n "$skipped" ]; then
    echo "   ℹ️ T10-161 检出已存在但本地缺 pin 对象, 未动 (T252 非破坏性):$skipped"
    echo "      修复: cd $root && git submodule update --init <path> (取网络后)"
  fi
  if [ -n "$failed" ]; then
    echo "   ⚠️ T10-161 子模块与 pin 不一致 (本地缺对象, 需手动):$failed"
    echo "      修复: cd $root && git submodule update --init <path>"
  fi
  # remote 完整性: 主仓 remote URL 落入 .gitmodules 子仓 URL 集合 → 污染 (只告警, 不改写)
  local sub_urls rem_url entry url su
  sub_urls=$(git -C "$root" config -f "$root/.gitmodules" --get-regexp '^submodule\..*\.url$' 2>/dev/null | awk '{print $2}' || true)
  [ -z "$sub_urls" ] && return 0
  while IFS= read -r entry; do
    [ -z "$entry" ] && continue
    url="${entry#* }"
    while IFS= read -r su; do
      [ -z "$su" ] && continue
      if [ "$url" = "$su" ]; then
        echo "   🚨 T10-161 remote 污染: 主仓 remote URL 指向子仓 ($url)"
        echo "      修复: git -C $root remote set-url <remote> <主仓 URL> (协议见 AGENTS.md §6)"
      fi
    done <<< "$sub_urls"
  done < <(git -C "$root" config --local --get-regexp '^remote\..*\.url$' 2>/dev/null | awk '{$1=""; sub(/^ /,""); print}')
  return 0
}

release_diagnose() {
  local diagnose_session="$1"
  validate_session "$diagnose_session"
  local diagnose_wt="$WS_PARENT/ws-$diagnose_session"
  local finding=0 record path status_code index_record index_mode
  local sub_path sub_status sub_name pasw_wt status_tmp configured_pasw_names

  if [ ! -d "$diagnose_wt" ] || ! git -C "$diagnose_wt" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "release-diagnose: unable to inspect worktree: $diagnose_wt" >&2
    return 2
  fi
  echo "release-diagnose: session=$diagnose_session worktree=$diagnose_wt"

  classify_diagnose_path() {
    local diagnose_path="$1"
    index_record="$(git -C "$diagnose_wt" ls-files --stage -- "$diagnose_path" 2>/dev/null || true)"
    index_mode="${index_record%% *}"
    if [ "$index_mode" = "160000" ]; then
      printf '[gitlink] path=%s recommendation=review-pointer\n' "$diagnose_path"
    elif case "$diagnose_path" in
      .omo/*|docs/generated/*|docs/cli/*) true ;;
      *) false ;;
    esac
    then
      printf '[generated] path=%s recommendation=review-generated\n' "$diagnose_path"
    else
      printf '[dirty-root] path=%s recommendation=preserve-and-review\n' "$diagnose_path"
    fi
  }
  is_valid_pasw_worktree() {
    local candidate="$1" candidate_top expected_top
    [ -d "$candidate" ] || return 1
    candidate_top="$(git -C "$candidate" rev-parse --show-toplevel 2>/dev/null)" || return 1
    expected_top="$(cd "$candidate" 2>/dev/null && pwd -P)" || return 1
    [ "$candidate_top" = "$expected_top" ]
  }


  if ! status_tmp=$(mktemp "${TMPDIR:-/tmp}/gac-release-diagnose.XXXXXX"); then
    echo "release-diagnose: unable to allocate status buffer" >&2
    return 2
  fi
  if ! git -C "$diagnose_wt" status --porcelain=v1 -z --untracked-files=all >"$status_tmp" 2>/dev/null; then
    rm -f "$status_tmp"
    echo "release-diagnose: unable to inspect root status" >&2
    return 2
  fi
  while IFS= read -r -d '' record; do
    [ -n "$record" ] || continue
    status_code="${record:0:2}"
    path="${record:3}"
    [ -n "$path" ] || {
      rm -f "$status_tmp"
      echo "release-diagnose: unsafe empty status path" >&2
      return 2
    }
    case "$path" in
      "$PASW_SUBTREE_DIR"|"$PASW_SUBTREE_DIR"/*)
        continue
        ;;
    esac
    classify_diagnose_path "$path"
    finding=1
    case "${status_code:0:1}" in
      R|C)
        if ! IFS= read -r -d '' path; then
          rm -f "$status_tmp"
          echo "release-diagnose: unsafe rename status record" >&2
          return 2
        fi
        ;;
    esac
  done <"$status_tmp"
  rm -f "$status_tmp"

  if ! sub_paths=$(git -C "$diagnose_wt" submodule foreach --quiet --recursive 'printf "%s\n" "$displaypath"' 2>/dev/null); then
    echo "release-diagnose: unable to enumerate submodules" >&2
    return 2
  fi
  while IFS= read -r sub_path; do
    [ -z "$sub_path" ] && continue
    if ! sub_status=$(git -C "$diagnose_wt/$sub_path" status --porcelain --untracked-files=all 2>/dev/null); then
      echo "release-diagnose: unable to inspect submodule: $sub_path" >&2
      return 2
    fi
    if [ -n "$sub_status" ]; then
      printf '[dirty-submodule] path=%s recommendation=preserve-and-review\n' "$sub_path"
      finding=1
    fi
  done <<< "$sub_paths"

  PASW_ISOLATED_SUBS_ARRAY=()
  if [ -f "$diagnose_wt/.gitmodules" ]; then
    if ! pasw_resolve_isolated_subs "$diagnose_wt" >/dev/null 2>&1; then
      echo "release-diagnose: unable to enumerate configured PASW paths" >&2
      return 2
    fi
  fi
  configured_pasw_names=""
  for sub_path in "${PASW_ISOLATED_SUBS_ARRAY[@]-}"; do
    [ -n "$sub_path" ] || continue
    if [ -n "$configured_pasw_names" ]; then
      configured_pasw_names+=$'\n'
    fi
    configured_pasw_names+="$(basename "$sub_path")"
  done

  for sub_path in "${PASW_ISOLATED_SUBS_ARRAY[@]-}"; do
    [ -n "$sub_path" ] || continue
    sub_name=$(basename "$sub_path")
    pasw_wt="$diagnose_wt/$PASW_SUBTREE_DIR/$sub_name"
    [ -d "$pasw_wt" ] || continue
    if ! is_valid_pasw_worktree "$pasw_wt"; then
      printf '[invalid-pasw] path=%s recommendation=remove-stale-metadata\n' "$pasw_wt"
      finding=1
    fi
  done

  if [ -d "$diagnose_wt/$PASW_SUBTREE_DIR" ]; then
    for pasw_wt in "$diagnose_wt/$PASW_SUBTREE_DIR"/*; do
      [ -d "$pasw_wt" ] || continue
      sub_name=$(basename "$pasw_wt")
      if printf '%s\n' "$configured_pasw_names" | grep -Fqx "$sub_name"; then
        continue
      fi
      if ! is_valid_pasw_worktree "$pasw_wt"; then
        printf '[orphan-pasw] path=%s recommendation=preserve-and-review\n' "$pasw_wt"
        finding=1
      fi
    done
  fi

  if [ "$finding" -eq 1 ]; then
    return 1
  fi
  return 0
}

# merge 收尾的主仓镜像同步: 切 main + ff-only 拉取.
#
# 为什么必须 best-effort (2026-09-29 加固): PR 合并成功后, 本地镜像陈旧只是**次要问题**,
# 但旧实现用 `set -euo pipefail` 在这里直接退出 ⇒ 后面的清理段一步都不执行,
# worktree / 本地分支 / branch-claim 三者全残留, 每次都要人肉补 `release`.
# 已实证三类触发源 (都是"环境态"而非"合并失败"): 僵尸 .git/index.lock、主区脏树、
# 本地 main 被 reset 到特性分支导致 `--ff-only` 必失败.
#
# 且**绝不做破坏性回退** (不 reset / 不 merge): 本地 main 可能正载着并发 agent 的在制提交.
# 契约: tests/gac/test-gac-worktree-canonical-repo.sh 断言脚本内含
#       `git pull --ff-only "$ROOT_REMOTE" main` —— 该字面量必须保留.
sync_local_main_best_effort() {
  local out rc=0
  if ! out=$(git checkout main 2>&1); then
    echo "⚠️  本地镜像未同步: git checkout main 失败" >&2
    printf '%s\n' "$out" | tail -2 | sed 's/^/     /' >&2
    rc=1
  elif ! out=$(git pull --ff-only "$ROOT_REMOTE" main 2>&1); then
    echo "⚠️  本地镜像未同步: git pull --ff-only 失败 (PR 已合并, 不影响交付)" >&2
    printf '%s\n' "$out" | tail -3 | sed 's/^/     /' >&2
    rc=1
  fi
  [ "$rc" -eq 0 ] && return 0

  local ahead behind
  ahead=$(git rev-list --count origin/main..main 2>/dev/null || echo "?")
  behind=$(git rev-list --count main..origin/main 2>/dev/null || echo "?")
  echo "     本地 main: 领先 origin/main ${ahead} 个 / 落后 ${behind} 个" >&2
  if [ "$ahead" != "0" ] && [ "$ahead" != "?" ]; then
    echo "     ⚠️  本地 main 载有 main 之外的提交 (可能是并发 agent 在制) —— 本脚本不会 reset。" >&2
    echo "        人工修复 (确认无在制改动后再动): bash bin/gac/sync-main.sh" >&2
    git log --oneline origin/main..main 2>/dev/null | head -3 | sed 's/^/        /' >&2
  fi
  return 1
}

# merge 收尾: 移除 worktree + 删本地分支 + 清 branch-claim.
#
# 抽成独立函数 (2026-09-29) 的理由有二:
#   ① 可独立回归 (tests/test_gac_worktree_merge_cleanup.sh 用夹具直接调它, 不必绕过
#      resolve_root_remote 的 canonical 守卫);
#   ② 职责清晰: 「释放与清账」与「本地镜像同步」是两件事, 后者失败不得阻断前者.
# 前置: 调用方必须已跑 fail-closed 校验 (verify_clean_for_force_removal / remove_verified_pasw).
# 本地分支清理的单一口径: 分支上存在「不在任何远端」的 commit ⇒ 保留, 绝不强删。
# release (:1193 一带) 与 post_merge_release 两处共用 —— 同一判据散在两个位置就会漂移
# (AGENTS §7「同口径必须单点」), 且与子模块侧 `--check-submodules` (HEAD 在某远端分支上) 同构:
# 判的是「这份工作换个机器还在不在」, 不是「内容像不像已合并」—— squash 合并会让后者把
# 未推送提交误读成安全。
#
# 两个实测坑, 一并在这个函数里纠正:
#   ① 旧写法 `git log --oneline --not "origin/main" "$branch"` **恒空** —— `--not` 切换的是
#      后续**所有** rev 的 uninteresting 标志, 于是 origin/main 与分支自己被一起排除, 没有
#      commit 可选。夹具实测: 老式恒空, 分支前置 (`git log feat --not origin/main`) 才列得出
#      ⇒ release 那条「保留」分支从未放行过, 与 worktree-janitor.py:168 记录的「`--is-ancestor`
#      不输出、恒为假」是同一形状。
#   ② merge 成功路径上本脚本的 cwd 会随 worktree 一起消失, 2026-11-25 session t10351 即在
#      `git branch -D` 处打出 `fatal: Unable to read current working directory` 又被行尾
#      `|| true` 吞掉 ⇒ 未推送提交只是侥幸留存。故 git 一律带 -C "$WS_ROOT", 不依赖调用方 cwd。
# 返回: 0 = 分支已删或本就不存在; 1 = 分支保留 (调用方不得据此失败).
prune_local_branch() {  # $1 = branch
  local branch="${1:-}" unpushed=""
  [ -n "$branch" ] || return 0
  git -C "$WS_ROOT" rev-parse --verify --quiet "${branch}^{commit}" >/dev/null || return 0
  if ! unpushed=$(git -C "$WS_ROOT" rev-list --count "$branch" --not --remotes 2>/dev/null); then
    echo "   分支 $branch 的未推送提交无法判定, 保留 (宁可留残枝, 不冒丢工风险)" >&2
    return 1
  fi
  if [ "$unpushed" != "0" ]; then
    echo "   分支 $branch 有 $unpushed 个不在任何远端的 commit, 保留 (确认已推送后手动 git branch -D)"
    return 1
  fi
  git -C "$WS_ROOT" branch -D "$branch" 2>&1 | tail -1 || true
  echo "   ✅ 分支 $branch 已删除 (无未推送提交)"
  return 0
}

# 返回: 0 = worktree 已释放 (分支与 claim 已尽力清理); 1 = worktree 未移除 (保留分支与 claim).
post_merge_release() {
  local session="$1" branch="$2" wt="$3"
  # BET-Y2Q4-T10-209: delivery-state merge-rescue (best-effort, 永不阻断移除)
  rescue_delivery_state "$wt" || true
  if ! git worktree remove --force "$wt" 2>&1; then
    echo "⚠️  worktree 移除失败 (保留分支与 claim, 稍后手动 release): $wt" >&2
    return 1
  fi
  echo "✅ worktree 释放: $wt"
  # 删本地分支 (远程已由 gh --delete-branch 删除): 与 release 共用同一守卫, 分支上有
  # main 外 commit —— 含「已提交但未推送」的交付腿 —— 一律保留, 不再无脑 -D. 失败不致命.
  prune_local_branch "$branch" || true
  # claim 清理: 与 release 对齐.
  # 旧版 merge **从不**清理 ⇒ `.omo/_delivery/branch-claims/<session>.json` 每次残留,
  # 必须再跑一次 release 才清 (2026-09-28 E2-2 / 09-29 E2-3 两次实证).
  pasw_claim_clean "$session"
  if [ -f "$WS_ROOT/bin/gac/swarm-discipline-cli.py" ]; then
    python3 "$WS_ROOT/bin/gac/swarm-discipline-cli.py" branch-release \
      --session "$session" >/dev/null 2>&1 || true
  fi
  echo "✅ claim 已清: $session"
  return 0
}

# merge / release 守卫共用: 报错即给解法.
#
# 守卫判据是 `git diff --quiet`（**不含 untracked**），但**子模块状态会让它报非 0**。
# 实测四类脏项**全部可自清**，都不需要 submit / 新 PR —— 早先守卫只打 `先 submit 或 stash`，
# 于是每次都要回头查记忆才知道怎么清（2026-09-30 四次撞同一类后固化为 harness）。
#
# 明细用 $displaypath 带出子模块名: `submodule foreach --quiet` 会把 `Entering '<name>'`
# 一起压掉, 只留 ` M f` ⇒ 能报「某处脏」但不能定位, 故显式补名。
#
# ⚠️ 循环体必须**恒返回 0**: `git submodule foreach` 在任一子模块的非零返回处**直接中止**
# 并打 `fatal: run_command returned non-zero status for <sub>`。写成 `[ -n "$p" ] && printf …`
# 时, 干净子模块会让整条返回 1 ⇒ **在第一个干净子模块就停, 后面的脏项全被吞掉**
# (2026-10-01 实测: aetherforge 干净 ⇒ kairon 的脏项根本没报出来; 若再 `2>/dev/null`, 
#  连 fatal 都看不见 ⇒ 完全静默的假阴性)。故用 `if` (条件为假时 if 也返回 0)。
print_dirty_worktree_hints() {
  local wt="$1" found=""
  echo "   子模块层脏项 (带路径):" >&2
  # stderr 一并捕获(不丢 fatal): 真出意外要看得见, 而不是静默变成「无脏项」。
  found="$(git -C "$wt" submodule foreach --quiet \
    'p=$(git status --porcelain); if [ -n "$p" ]; then printf "%s\n" "$p" | sed "s|^|   $displaypath: |"; fi' \
    2>&1 | head -8)" || true
  if [ -n "$found" ]; then
    printf '%s\n' "$found" >&2
  else
    echo "     (无; 脏项在主仓 tracked 层 —— 见上面 git status)" >&2
  fi
  echo "   ⇒ 五类可自清的脏项 (均无需 submit / 新 PR):" >&2
  echo "     1) uv run 改写被跟踪的 uv.lock      → git -C <sub> checkout -- uv.lock" >&2
  echo "     2) bump gitlink 后未同步子模块检出  → git submodule update --init <path>" >&2
  echo "     3) 子模块内生成物 (如 CAPABILITY-MAP.md) → git -C <sub> checkout -- <file>" >&2
  echo "     4) 本地门禁/测试刷新的生成态 (如 .omo/state/system.yaml 的时间戳):" >&2
  echo "        git checkout -- <file>   # ⚠️ 勿提交: 生成态走专门 chore(state) 通道" >&2
  echo "     5) init 半途失败留下成批 'D ' 的坏 index (先确认无非 D 项):" >&2
  echo "        git status --porcelain | awk '\$1!=\"D\"'    # 须为空" >&2
  echo "        git submodule foreach --quiet 'git reset --hard -q'" >&2
  echo "   ⇒ 只有「真有在制工作」才该走 submit / stash." >&2
}

# 单元测试/复用入口: 只装载函数与环境, 不执行命令分发.
#   GAC_WORKTREE_LIB_ONLY=1 source bin/gac/gac-worktree.sh
# (各 case 分支都以显式 exit 结束, 故默认无法 source; 正常执行不受此开关影响.)
if [ "${GAC_WORKTREE_LIB_ONLY:-0}" = "1" ]; then
  return 0 2>/dev/null || true
fi

case "$cmd" in
  guard-submodules)
    # T10-161: gitlink 新鲜度 + remote 完整性守卫 (advisory)。
    # 2026-09-28 的 #4513 把**这一个分支**覆盖成了 release-diagnose (不是新增,
    # 是替换), 于是 .githooks/post-checkout:61 的 `guard-submodules --fix` 连了
    # 7 周空转 —— 它照 `*)` 打用法再 `exit 1`, 被钩子的 `|| true` 吞掉。
    # 函数本体 (guard_submodules) 与 bump-fast 的内部调用一直都在, 只有 CLI 入口没了。
    guard_submodules "${session:-}"
    ;;
  release-diagnose)
    if [ "$session" = "--help" ]; then
      echo "用法: release-diagnose <session>  (只读, 不修改 worktree)"
      exit 0
    fi
    [ -z "$session" ] && echo "用法: release-diagnose <session>" >&2 && exit 2
    release_diagnose "$session"
    ;;
  claim)
    # 子模块 init 默认为浅 (--depth 1, 快); --full 或 GAC_FULL_SUBMODULE_INIT=1
    # 恢复完整 init (兼容依赖完整历史/离线全量的调用方). 同 submit --strict 模式过滤.
    CLAIM_FULL_INIT="${GAC_FULL_SUBMODULE_INIT:-0}"
    _cargs=()
    for _a in "$@"; do
      if [ "$_a" = "--full" ]; then
        CLAIM_FULL_INIT=1
      else
        _cargs+=("$_a")
      fi
    done
    set -- "${_cargs[@]}"
    cmd="${1:-}" ; session="${2:-}"
    [ -z "$session" ] && echo "用法: claim [--full] <session> [--actor-id <id>]" >&2 && exit 1
    validate_session "$session"
    ROOT_REMOTE=$(cd "$WS_ROOT" && resolve_root_remote) || exit 1
    wt="$WS_PARENT/ws-$session"
    # BET-Y1Q4-T10-128: 并发 agent 命名空间 — claim 强制 agent/{actor}/{session}
    actor="$(resolve_actor "${3:-}")"
    branch="agent/${actor}/${session}"
    claim_in_progress="$WS_PARENT/.ws-$session.claiming"
    lifecycle_guard="$WS_PARENT/.ws-$session.lifecycle-lock"
    if ! mkdir -m 700 "$lifecycle_guard" 2>/dev/null; then
      echo "❌ lifecycle guard held: $lifecycle_guard" >&2
      exit 1
    fi
    cleanup_claim_marker() {
      rm -f "$claim_in_progress"
      if ! rmdir "$lifecycle_guard" 2>/dev/null; then
        echo "⚠️ lifecycle guard release failed: $lifecycle_guard" >&2
      fi
    }
    trap cleanup_claim_marker EXIT INT TERM
    # ── G-CONV.7 / ADR-0220 D2: branch occupancy lock ─────────────────
    # Register before creating worktree so concurrent claim of same slug fails closed.
    if [ -f "$WS_ROOT/bin/gac/swarm-discipline-cli.py" ]; then
      if ! python3 "$WS_ROOT/bin/gac/swarm-discipline-cli.py" branch-claim --session "$session" --branch "$branch" >/tmp/gconv7-branch-claim-$$.json 2>/tmp/gconv7-branch-claim-$$.err; then
        echo "❌ D2 branch occupancy: 无法占用 $branch" >&2
        cat /tmp/gconv7-branch-claim-$$.err >&2 || true
        cat /tmp/gconv7-branch-claim-$$.json 2>/dev/null | head -20 >&2 || true
        rm -f /tmp/gconv7-branch-claim-$$.json /tmp/gconv7-branch-claim-$$.err
        exit 1
      fi
      rm -f /tmp/gconv7-branch-claim-$$.json /tmp/gconv7-branch-claim-$$.err
      echo "   🔒 D2 branch lock: $branch (session=$session)"
    fi
    # T10-128 circuit_breaker: agent/ 分支已存在且 worktree 缺失 → 阻断 (不自动覆盖)
    if git -C "$WS_ROOT" show-ref --verify --quiet "refs/heads/$branch" 2>/dev/null && [ ! -d "$wt" ]; then
      echo "❌ 分支 $branch 已存在但 worktree 缺失 (命名空间冲突)。请重命名 session 或清理: git branch -D $branch" >&2
      exit 1
      exit 1
    fi
    if [ -d "$wt" ]; then
      echo "⚠️  worktree 已存在: $wt (cd 过去继续工作)"
    else
      : > "$claim_in_progress"
      # 网络挂起防护 (2026-09-18): fetch 加 60s 超时 + 2 次重试, 耗尽后 fail-closed.
      # 可调: GAC_FETCH_TIMEOUT (默认 60), GAC_FETCH_RETRIES (默认 2).
      _fetch_timeout="${GAC_FETCH_TIMEOUT:-60}"
      _fetch_retries="${GAC_FETCH_RETRIES:-2}"
      _fetch_attempt=0
      _fetch_rc=0
      _fetch_log="$(mktemp /tmp/gac-fetch-$$.XXXXXX 2>/dev/null)" || _fetch_log="/tmp/gac-fetch-$$.log"
      : > "$_fetch_log" 2>/dev/null || true
      while :; do
        _fetch_attempt=$((_fetch_attempt+1))
        _f0=$(date +%s)
        if gac_run_with_timeout "$_fetch_timeout" git -C "$WS_ROOT" fetch "$ROOT_REMOTE" main >"$_fetch_log" 2>&1; then
          _fetch_rc=0
        else
          _fetch_rc=$?
        fi
        _f1=$(date +%s)
        sed '/FETCH_HEAD/d' "$_fetch_log" >&2 || true
        if [ "$_fetch_rc" -eq 0 ]; then
          if [ "$_fetch_attempt" -gt 1 ]; then
            echo "   ✅ fetch 成功 (第 $_fetch_attempt 次尝试, $((_f1-_f0))s)" >&2
          fi
          break
        fi
        if [ "$_fetch_rc" -eq 124 ]; then
          echo "   ⚠️ fetch 超时 (${_fetch_timeout}s, 第 $_fetch_attempt 次尝试, $((_f1-_f0))s)" >&2
        else
          echo "   ⚠️ fetch 失败 (rc=$_fetch_rc, 第 $_fetch_attempt 次尝试, $((_f1-_f0))s)" >&2
        fi
        if [ "$_fetch_attempt" -gt "$_fetch_retries" ]; then
          echo "❌ fetch 失败: $((_fetch_retries+1)) 次尝试均失败 (末次 rc=$_fetch_rc); 拒绝 claim (fail-closed)" >&2
          rm -f "$_fetch_log"
          exit 1
        fi
        sleep 2
      done
      rm -f "$_fetch_log"
      git -C "$WS_ROOT" worktree add "$wt" -b "$branch" "$ROOT_REMOTE/main" 2>&1
      echo "✅ worktree 创建: $wt"
      echo "   分支: $branch (base: $ROOT_REMOTE/main, repo: $CANONICAL_ROOT_REPO)"
    fi
    # PASW: 默认 init 全部子模块 (disk 便宜, 完整环境避免按需 init 的摩擦).
    # Existing root worktrees are repaired and verified too; success must mean
    # full PASW isolation, never merely that the root directory exists.
    if [ "${SKIP_SUBMODULE_INIT:-}" = "1" ]; then
      echo "   ⚠️ SKIP_SUBMODULE_INIT=1 — root worktree only; PASW isolation not established."
      echo "   子模块未 init (按需: cd $wt && git submodule update --init <sub>)"
      # T10-161: 快速路径补偿 — gitlink 新鲜度对齐 + remote 完整性检查
      WS_ROOT="$wt" guard_submodules --fix
    else
      # 默认浅 init (--depth 1): 完整 checkout 但历史截断, claim 不再卡 120s 超时.
      # 浅 init 失败 (pin 不在浅历史) 自动回退完整 init; --full 跳过浅尝试.
      if [ "$CLAIM_FULL_INIT" = "1" ]; then
        echo "   init 全部子模块 (完整环境, --full 显式指定; 慢 ~60s; SKIP_SUBMODULE_INIT=1 跳过)..."
      else
        echo "   浅 init 子模块 (--depth 1, 快; 需完整历史: claim --full 或 GAC_FULL_SUBMODULE_INIT=1)..."
      fi
      # Worktrees inherit local submodule.<path>.url overrides from the canonical
      # repository. Re-apply .gitmodules as the authority before any fetch.
      if ! ( cd "$wt" && git submodule sync --recursive >/dev/null 2>&1 ); then
        echo "❌ 子模块 URL 同步失败; 拒绝 PASW claim (fail-closed)" >&2
        exit 1
      fi
      t0=$(date +%s)
      init_rc=0
      # 网络挂起防护 (2026-09-18): bulk init 加整体超时 (默认 300s,
      # GAC_SUBMODULE_INIT_TIMEOUT 可调). 浅/完整语义不变 (#3868),
      # 仅加时间上界; 超时 (rc=124) 走既有失败/回退路径.
      _submod_timeout="${GAC_SUBMODULE_INIT_TIMEOUT:-300}"
      _init_log="$(mktemp /tmp/gac-submod-init-$$.XXXXXX 2>/dev/null)" || _init_log="/tmp/gac-submod-init-$$.log"
      : > "$_init_log" 2>/dev/null || true
      if [ "$CLAIM_FULL_INIT" = "1" ]; then
        ( cd "$wt" && gac_run_with_timeout "$_submod_timeout" git submodule update --init >"$_init_log" 2>&1 ) || init_rc=$?
        init_out="$(cat "$_init_log")"
      else
        ( cd "$wt" && gac_run_with_timeout "$_submod_timeout" git submodule update --init --depth 1 >"$_init_log" 2>&1 ) || init_rc=$?
        init_out="$(cat "$_init_log")"
      fi
      t1=$(date +%s)
      if [ "$init_rc" -ne 0 ] && [ "$CLAIM_FULL_INIT" != "1" ]; then
        if [ "$init_rc" -eq 124 ]; then
          echo "   ⚠️ 浅 init 超时 (${_submod_timeout}s, $((t1-t0))s), 回退完整 init..."
        else
          echo "   ⚠️ 浅 init 失败 (rc=$init_rc, $((t1-t0))s), 回退完整 init..."
        fi
        t0=$(date +%s)
        init_rc=0
        : > "$_init_log" 2>/dev/null || true
        ( cd "$wt" && gac_run_with_timeout "$_submod_timeout" git submodule update --init >"$_init_log" 2>&1 ) || init_rc=$?
        init_out="$(cat "$_init_log")"
        t1=$(date +%s)
      fi
      rm -f "$_init_log"
      init_cnt=$(echo "$init_out" | grep -cE "checked out|initialized" || echo 0)
      if [ "$init_rc" -ne 0 ]; then
        if [ "$init_rc" -eq 124 ]; then
          echo "❌ 全部子模块 init 超时 (${_submod_timeout}s/次, $((t1-t0))s); 拒绝 PASW claim" >&2
        else
          echo "❌ 全部子模块 init 失败 (rc=$init_rc, $((t1-t0))s); 拒绝 PASW claim" >&2
        fi
        echo "$init_out" | tail -3 >&2
        # G9 (T10-09): 环境感知 — 未 checkout 的子模块会导致本地 gate 环境性失败
        # (CR-RESIDENT-BOS-01 缺 bos-services.yaml / omo-state-projection-guard 缺投影),
        # 应 init 后重跑, 不是真实缺陷.
        echo "  ℹ️ [环境感知] 子模块未 checkout → gate 环境性失败 (CR-RESIDENT-BOS-01 /" >&2
        echo "    omo-state-projection-guard). 修复: cd $wt && git submodule update --init <sub>;" >&2
        echo "    或完整 init: cd $wt && git submodule update --init" >&2
        exit 1
      fi
      echo "   ✅ 全部 init (${init_cnt} 子模块, $((t1-t0))s)"
      worktree_submodule_health_check "$wt"
      if ! pasw_create "$wt" "$session"; then
        echo "❌ PASW isolation 未完整建立; 保留现有 worktree 供诊断/重试: $wt" >&2
        if [ "$(git -C "$wt" ls-files --stage | awk '$1=="160000"{n++} END{print n+0}')" = "0" ] && [ -f "$wt/.gitmodules" ]; then
          echo "   detached declarations: use agent-clone.py source-bundle --profile governance --pins REVIEWED_FULL_PINS --worktree '$wt' --destination NEW_EXTERNAL_RECEIPT_DIR --json" >&2
          echo "   SOURCE_READY is source-only, NOT PASW/worker/runtime readiness; claim remains failed." >&2
        fi
        exit 1
      fi
    fi
    # ADR 占号提示 (不落锁文件除非 --claim; 防并发撞号)
    if [ -x "$WS_ROOT/bin/adr/next-adr-id.py" ] || [ -f "$WS_ROOT/bin/adr/next-adr-id.py" ]; then
      next_adr=$(cd "$wt" && python3 "$WS_ROOT/bin/adr/next-adr-id.py" --session "$session" 2>/dev/null || true)
      if [ -n "$next_adr" ]; then
        echo "   📋 next ADR hint: $next_adr  (claim: python3 bin/adr/next-adr-id.py --session $session --claim)"
      fi
    fi
    echo ""
    echo "   下一步:"
    echo "     cd $wt"
    echo "     uv run --with pyyaml python bin/agent-workflow.py start <workflow-id> --profile <agent> --objective '...'"
    echo "     # ... 工作 (改文件, commit) ..."
    echo "     # 如需改子模块: cd $wt/$PASW_SUBTREE_DIR/<sub_name> && git add . && git commit"
    echo "     # 更新指针:    gac-worktree.sh bump-pointer $session projects/<sub_name>"
    echo "     gac-worktree.sh submit $session"
    cleanup_claim_marker
    trap - EXIT INT TERM
    ;;

  submit)
    # PR2: 支持 --strict 标志 (子模块 pointer 不可达时阻塞提交, 默认仅 warning)
    SUBMOD_PREFLIGHT_STRICT=0
    _args=()
    for _a in "$@"; do
      if [ "$_a" = "--strict" ]; then
        SUBMOD_PREFLIGHT_STRICT=1
      else
        _args+=("$_a")
      fi
    done
    set -- "${_args[@]}"
    cmd="${1:-}" ; session="${2:-}"
    [ -z "$session" ] && echo "用法: submit [--strict] <session>" >&2 && exit 1
    validate_session "$session"
    wt="$WS_PARENT/ws-$session"
    branch="$(resolve_branch_for "$session")"
    if [ ! -d "$wt" ]; then
      echo "❌ worktree 不存在: $wt (先 claim)" >&2
      exit 1
    fi
    cd "$wt"
    ROOT_REMOTE=$(resolve_root_remote) || exit 1
    # 提交未提交改动 (如有). PASW: 只 commit root 已 staged 的改动
    if ! git diff --quiet || ! git diff --cached --quiet; then
      # .gitignore 含 .subtrees/ → git add 撞上被忽略路径会返回 1
      # (实测 ':!.subtrees' / ':!.subtrees/' / ':(exclude).subtrees/*' 都是 1),
      # 但非忽略文件其实已暂存成功。set -euo pipefail 下必须吞掉这个返回码,
      # 否则 submit 在此静默中断 —— 后面的提案准备一个都不执行。
      git add -- ':!.subtrees' . || true
      git commit -m "wip: $session worktree 提交" 2>&1 | tail -2
    fi
    # WP1 Wave B2: 禁止 rebase/merge/pull 吸收上游。base 前进时发出同一 typed 指令。
    _emit_managed_successor_proposal() {
      local _base_ref="${1:-}"
      local _source _base _patch_digest _paths_digest
      _source="$(git rev-parse HEAD)"
      if [ -n "$_base_ref" ] && git rev-parse --verify --quiet "${_base_ref}^{commit}" >/dev/null 2>&1; then
        _base="$(git rev-parse "${_base_ref}^{commit}")"
      else
        _base="$_source"
      fi
      _patch_digest="$(git diff --binary "${_base}...HEAD" 2>/dev/null | shasum -a 256 | awk '{print $1}')"
      _paths_digest="$(git diff --name-only "${_base}...HEAD" 2>/dev/null | sort | shasum -a 256 | awk '{print $1}')"
      echo "MANAGED_SUCCESSOR_REQUIRED"
      echo "source_commit=${_source}"
      echo "base_commit=${_base}"
      echo "patch_digest=${_patch_digest}"
      echo "changed_path_digest=${_paths_digest}"
      echo "instruction=replay proposal in a distinct managed full successor via clone-lifecycle integrate"
      echo "❌ submit 为 proposal-only: 不 push / 不开 PR / 不调用 integrate (exit 2)" >&2
      exit 2
    }
    _submit_base_ref=""
    if git fetch origin main 2>/dev/null; then
      if git rev-parse --verify --quiet "origin/main^{commit}" >/dev/null 2>&1; then
        _submit_base_ref="origin/main"
      fi
      _ahead="$(git rev-list --count HEAD..origin/main 2>/dev/null || echo 0)"
      if [ "${_ahead:-0}" -gt 0 ]; then
        echo "⬆ origin/main 前进 $_ahead commits; 不 rebase，发出 MANAGED_SUCCESSOR_REQUIRED" >&2
        _emit_managed_successor_proposal "$_submit_base_ref"
      fi
    elif git rev-parse --verify --quiet "origin/main^{commit}" >/dev/null 2>&1; then
      _submit_base_ref="origin/main"
    elif git rev-parse --verify --quiet "upstream/main^{commit}" >/dev/null 2>&1; then
      _submit_base_ref="upstream/main"
    fi
    # BET-Y2Q1-T10-03: 台账预检 — 裸冒号会让 YAML 解析炸 (三犯教训), 坏文件拦在提案前
    if git diff origin/main...HEAD --name-only -- docs/plans/3y-bet-ledger.yaml 2>/dev/null | \
       grep -q .; then
      if ! python3 -c "import yaml,sys; yaml.safe_load(open('docs/plans/3y-bet-ledger.yaml')); print('[ledger-precheck] YAML OK')" 2>/dev/null; then
        echo "❌ 台账 YAML 解析失败 (多半是值里的裸冒号, 冒号后加空格或引号包裹)" >&2
        exit 1
      fi
    fi
    # BET-Y2Q1-T10-03: 台账并发写警告 — 其他 worktree 有未提交台账变更时提示 (非阻塞)
    if git diff origin/main...HEAD --name-only -- docs/plans/3y-bet-ledger.yaml 2>/dev/null | \
       grep -q .; then
      for _wt in "$WS_PARENT"/ws-*/docs/plans/3y-bet-ledger.yaml; do
        _other="${_wt%/docs/plans/3y-bet-ledger.yaml}"
        [ "$_other" = "$PWD" ] && continue
        [ -f "$_wt" ] || continue
        if ! git -C "$_other" diff --quiet -- docs/plans/3y-bet-ledger.yaml 2>/dev/null; then
          echo "⚠️  台账并发写提醒: $_other 的主台账有未提交变更 — 建议协调合并 (非阻塞)" >&2
        fi
      done
    fi
    # BET-Y1Q1-T1-05A: fencing token 校验 (shadow 阶段只判定不阻断, exit 2 才停)
    # token 从 claim 文件读 (claim 时由镜像写入 coordination_token 字段);
    # 无 token (claim 早于本 bet / 镜像失败) 也必须进入可审计 shadow verdict
    _t05a_root="$(git rev-parse --show-toplevel)"
    if [ -f "$_t05a_root/bin/gac/swarm-discipline-cli.py" ]; then
      _t05a_token=""
      _claim_file="$_t05a_root/.omo/_delivery/branch-claims/${session}.json"
      if [ -f "$_claim_file" ]; then
        _t05a_token="$(python3 -c "
import json,sys
try:
    print(json.load(open('${_claim_file}')).get('coordination_token', ''))
except Exception: print('')" 2>/dev/null || true)"
      fi
      _t05a_args=(token-check --resource-type branch --resource-id "$branch" \
        --owner "$session" --token "${_t05a_token:-0}")
      if [ -z "$_t05a_token" ]; then
        _t05a_args+=(--missing-token)
      fi
      _t05a_rc=0
      _t05a_out="$(python3 "$_t05a_root/bin/gac/swarm-discipline-cli.py" \
        "${_t05a_args[@]}" 2>&1)" || _t05a_rc=$?
      if [ "$_t05a_rc" -eq 2 ]; then
        echo "❌ coordination store fail-closed (T1-05A): verdict 未记录" >&2
        echo "$_t05a_out" | sed 's/^/   [t05a] /' >&2
        exit 1
      fi
      printf '%s\n' "$_t05a_out" | grep -q '"ok": false' && \
        echo "⚠️  T1-05A shadow: fencing reject on $branch (recorded, not blocking)" >&2
    fi
    # 防 CI 死锁: 检查 dependency-baseline drift (submodule bump 可能引入新依赖)
    # 若 baseline 缺失新依赖, 自动补录 + amend commit, 避免 gac-gate strict 失败阻塞所有 PR
    if [ -f "bin/gen-dependency-baseline.py" ]; then
      BASELINE_RC=0
      uv run --with "pyyaml" python "bin/gen-dependency-baseline.py" --check 2>&1 || BASELINE_RC=$?
      if [ "$BASELINE_RC" -ne 0 ]; then
        echo "⚡ 检测到 dependency-baseline drift, 尝试 --direct-write 自动补录..."
        uv run --with "pyyaml" python "bin/gen-dependency-baseline.py" --direct-write 2>&1 | tail -5
        if [ -f ".omo/_truth/registry/dependency-baseline.yaml" ]; then
          git add .omo/_truth/registry/dependency-baseline.yaml
          git commit --amend --no-edit 2>&1 | tail -1
          echo "   ✅ baseline 已自动补录, commit 已 amend"
        fi
      fi
    fi
    # ── PR2: 子模块 pointer SHA 可达性前置检查 ─────────────────────────
    # 扫描本分支相对于 base 的子模块指针变更 (projects/*), 对每个变更子模块:
    #   1. 从 root index 获取 pointer SHA
    #   2. 通过 git ls-remote 检查 SHA 是否在 child origin/main refs 中
    # 默认: 不可达时 warning (不阻塞); --strict: 阻塞提交
    _submod_check_base=""
    if git rev-parse --verify --quiet "origin/main^{commit}" >/dev/null 2>&1; then
      _submod_check_base="origin/main"
    elif git rev-parse --verify --quiet "upstream/main^{commit}" >/dev/null 2>&1; then
      _submod_check_base="upstream/main"
    fi
    if [ -n "$_submod_check_base" ]; then
      _submod_changed=$(git diff --name-only "$_submod_check_base"...HEAD -- 'projects/' 2>/dev/null \
        | grep -E '^projects/[^/]+/?$' | sort -u || true)
    else
      _submod_changed=""
    fi
    if [ -z "$_submod_changed" ]; then
      echo "   ℹ️  子模块指针无变更, 跳过可达性检查"
    else
      echo "⚡ PR2: 检查子模块 pointer SHA 可达性 (base=$_submod_check_base)..."
      _submod_strict_fails=0
      while IFS= read -r _sub_path; do
        [ -z "$_sub_path" ] && continue
        _sub_sha=$(git ls-files -s -- "$_sub_path" 2>/dev/null | awk '{print $2}')
        if [ -z "$_sub_sha" ]; then
          echo "   ⚠️  $_sub_path: 无法获取 pointer SHA" >&2
          continue
        fi
        _sub_url=$(git config --file .gitmodules --get "submodule.$_sub_path.url" 2>/dev/null || true)
        if [ -z "$_sub_url" ]; then
          echo "   ⚠️  $_sub_path: 无法获取 submodule URL, 跳过检查" >&2
          continue
        fi
        # 通过 ls-remote 获取 child origin/main refs, 检查 SHA 是否可达
        _sub_main_refs=$(git ls-remote "$_sub_url" "refs/heads/main" 2>/dev/null || true)
        _sub_main_tip=$(printf '%s\n' "$_sub_main_refs" | awk '$2 == "refs/heads/main" {print $1}')
        if [ -z "$_sub_main_tip" ]; then
          echo "   ⚠️  $_sub_path: 无法获取 origin/main tip (可能仓库不可达)" >&2
          continue
        fi
        _reachable=0
        # 精确匹配 main tip (最快路径, 无需 git clone)
        if [ "$_sub_sha" = "$_sub_main_tip" ]; then
          _reachable=1
        else
          # 通用检查: 需要子模块已 init 才能用 branch -r --contains
          # 子模块未 init 时只能精确匹配, 无法验证间接可达性
          if [ -d "$_sub_path/.git" ] || [ -f "$_sub_path/.git" ]; then
            if ( cd "$_sub_path" 2>/dev/null && unset GIT_DIR GIT_WORK_TREE GIT_QUARANTINE_PATH 2>/dev/null; git branch -r --contains "$_sub_sha" 2>/dev/null | grep -q . ); then
              _reachable=1
            fi
          fi
        fi
        if [ "$_reachable" -eq 0 ]; then
          echo "   ⚠️  $_sub_path: SHA $_sub_sha 在 child origin/main 不可达 (main tip: ${_sub_main_tip:0:12})" >&2
          if [ "$SUBMOD_PREFLIGHT_STRICT" -eq 1 ]; then
            echo "   ❌ --strict: 子模块 $_sub_path 指针不可达, 阻止提交" >&2
            _submod_strict_fails=$((_submod_strict_fails+1))
          else
            echo "   ℹ️  默认模式: 仅 warning, 继续提交 (加 --strict 可阻塞)" >&2
          fi
        else
          echo "   ✅ $_sub_path: SHA ${_sub_sha:0:12} 在 child origin/main 可达"
        fi
      done <<< "$_submod_changed"
      if [ "$_submod_strict_fails" -gt 0 ]; then
        echo "❌ $_submod_strict_fails 个子模块指针在 origin/main 不可达, --strict 阻止提交" >&2
        echo "   修复: 先推送子模块 commit 到 origin/main, 再重新提交" >&2
        exit 1
      fi
    fi
    # WP1 Wave B2: detection-only 子模块检查 (不 push 子模块)
    echo "⚡ 检查子模块未推送的 commit (detection-only)..."
    bash "$(dirname "$0")/../sync-submodules.sh" --status 2>&1 | tail -5 || true
    # proposal-only: 不 push / 不开 PR / 不调用 clone-lifecycle integrate
    if [ -z "${_submit_base_ref:-}" ]; then
      if git rev-parse --verify --quiet "origin/main^{commit}" >/dev/null 2>&1; then
        _submit_base_ref="origin/main"
      elif git rev-parse --verify --quiet "upstream/main^{commit}" >/dev/null 2>&1; then
        _submit_base_ref="upstream/main"
      fi
    fi
    _emit_managed_successor_proposal "${_submit_base_ref:-}"
    ;;

  release)
    [ -z "$session" ] && echo "用法: release <session>" >&2 && exit 1
    validate_session "$session"
    wt="$WS_PARENT/ws-$session"
    # 分支名必须在占用锁释放**之前**解析: branch-release 会删掉 claim JSON,
    # 之后再 resolve_branch_for 只能回退 work/<session> ⇒ 分支剪枝永远空转。
    branch="$(resolve_branch_for "$session")"
    # G-CONV.7 D2: release branch occupancy lock (even if worktree already gone)
    if [ -f "$WS_ROOT/bin/gac/swarm-discipline-cli.py" ]; then
      python3 "$WS_ROOT/bin/gac/swarm-discipline-cli.py" branch-release --session "$session" >/dev/null 2>&1 || true
    fi
    if [ -d "$wt" ]; then
      # 检查未提交
      cd "$wt"
      if ! git diff --quiet || ! git diff --cached --quiet; then
        echo "⚠️  worktree 有未提交改动, 先 submit 或 stash" >&2
        git status --short | head -5
        print_dirty_worktree_hints "$wt"
        exit 1
      fi
      cd "$WS_ROOT"
      # Fail-closed: verify root untracked + submodules clean before --force removal
      # (plain git worktree remove returns 128 on worktrees with initialized submodules)
      verify_clean_for_force_removal "$wt" || exit 1
      # PASW: only remove verified Git worktrees; no filesystem fallback.
      remove_verified_pasw "$wt" || exit 1
      # BET-Y2Q4-T10-209: delivery-state merge-rescue (best-effort, 永不阻断移除)
      rescue_delivery_state "$wt" || true
      git worktree remove --force "$wt" 2>&1
      echo "✅ worktree 释放: $wt"
      # PASW: 清理 claim 记录
      pasw_claim_clean "$session"
    else
      # worktree 已没了, 但分支可能还在 (janitor 清理过 worktree 的场景) —— 剪枝照走.
      echo "⚠️  worktree 不存在: $wt (已释放?)"
    fi
    # 分支清理: 已合并到 main → 删; 否则保留. 口径与 merge 收尾共用 prune_local_branch.
    prune_local_branch "$branch" || true
    ;;

  merge)
    # Phase 2a-3: PR 合并 + release + 删分支 (补全 PR 闭环: claim→submit→merge)
    # L0 萃取在 worktree commit 时已触发 (post-commit commit 级, worktree 共享 .git/hooks),
    # 派生文件进 PR. squash merge 到 main 后无需重跑 (ISC-3c).
    # D3 (F5, 2026-07-02): --auto = GitHub native auto-merge (等 CI+review 自动合, 非立即;
    #   cleanup 待真合后手动 release).
    AUTO=0
    for _a in "$@"; do [ "$_a" = "--auto" ] && AUTO=1; done
    [ -z "$session" ] && echo "用法: merge <session> [--auto]" >&2 && exit 1
    validate_session "$session"
    wt="$WS_PARENT/ws-$session"
    branch="$(resolve_branch_for "$session")"
    if [ ! -d "$wt" ]; then
      echo "❌ worktree 不存在: $wt (先 claim + submit)" >&2
      exit 1
    fi
    # worktree 必须已 submit (push + 开 PR). 有未提交 → 提示先 submit.
    cd "$wt"
    if ! git diff --quiet || ! git diff --cached --quiet; then
      echo "⚠️  worktree 有未提交改动, 先 submit" >&2
      git status --short | head -5
      print_dirty_worktree_hints "$wt"
      exit 1
    fi
    cd "$WS_ROOT"
    # gh 必备
    if ! command -v gh &>/dev/null; then
      echo "❌ gh 未装, 手动: gh pr merge --squash --head $branch --delete-branch" >&2
      exit 1
    fi
    ROOT_REMOTE=$(resolve_root_remote) || exit 1
    echo "   remote: $ROOT_REMOTE ($(git remote get-url "$ROOT_REMOTE")); repo: $CANONICAL_ROOT_REPO"
    # 查 PR (head $branch, base main, open; T10-128: $branch 可能经命名空间发现, 见下)
    # T10-128 namespace fallback: 无 claim 记录时 resolve_branch_for 回退 work/<session>,
    # 但 claim 实际建的是 agent/<actor>/<session>. legacy work/<session> 优先 (向后兼容);
    # 仅当回退分支本地不存在时, 按 agent/*/<session> 发现唯一匹配.
    if ! git show-ref --verify --quiet "refs/heads/$branch" 2>/dev/null; then
      _ns_matches=$(git branch --list "agent/*/${session}" 2>/dev/null | sed 's/^[* ]*//' | awk 'NF')
      _ns_count=$(printf '%s\n' "$_ns_matches" | grep -c . || true)
      if [ "$_ns_count" = "1" ]; then
        echo "   ℹ️ claim 记录缺失, 按命名空间发现分支: $_ns_matches (legacy work/<session> 不存在)"
        branch="$_ns_matches"
      fi
    fi
    pr_number=$(gh pr list --repo "starlink-awaken/omostation" --head "$branch" --base main --state open --json number 2>/dev/null \
      | python3 -c "import sys,json; d=json.load(sys.stdin); print(d[0]['number'] if d else '')" 2>/dev/null)
    if [ -z "$pr_number" ]; then
      echo "❌ 未找到 open PR (head=$branch base=main). 先 submit 开 PR." >&2
      exit 1
    fi
    if [ "$AUTO" = "1" ]; then
      # D3 (F5): GitHub native auto-merge — 启用 (等 CI+review 满足后 GitHub 自动合).
      # 不做 cleanup (PR 未真合). 真合后手动: gac-worktree.sh release <session>.
      echo "🔗 PR #$pr_number 启用 auto-merge (squash, 等 CI+review 满足自动合)..."
      if ! gh pr merge "$pr_number" --repo "$CANONICAL_ROOT_REPO" --squash --auto --delete-branch 2>&1; then
        echo "❌ PR #$pr_number 启用 auto-merge 失败 (repo 未 enable auto-merge 或 conditions 不满足)" >&2
        exit 1
      fi
      echo "✅ PR #$pr_number 已启用 auto-merge (GitHub 将在 CI+review 过后自动 squash 合并)"
      echo "   合并后手动 release: bash bin/gac/gac-worktree.sh release $session"
    else
      echo "🔗 合并 PR #$pr_number ($branch → main, squash)..."
      # squash merge + 删远程分支. 失败即停 (冲突/constraint 失败等).
      if ! gh pr merge "$pr_number" --repo "$CANONICAL_ROOT_REPO" --squash --delete-branch 2>&1; then
        echo "❌ PR #$pr_number 合并失败 (可能冲突或 CI 未过)" >&2
        exit 1
      fi
      echo "✅ PR #$pr_number 已 squash 合并"
      # 主仓切 main + 拉最新 (含刚合并的) —— **best-effort**: 本地镜像失败不得阻断清理
      # (旧版在此 exit ⇒ worktree/分支/claim 全残留; 见 helper 注释的三类实证触发源)
      LOCAL_SYNC_RC=0
      sync_local_main_best_effort || LOCAL_SYNC_RC=1
      # Fail-closed: verify clean before --force (plain remove fails on initialized submodules)
      verify_clean_for_force_removal "$wt" || exit 1
      # PASW: only remove verified Git worktrees; no filesystem fallback.
      remove_verified_pasw "$wt" || exit 1
      # BET-Y2Q4-T10-209: delivery-state merge-rescue (best-effort, 永不阻断移除)
      rescue_delivery_state "$wt" || true
      # 释放与清账 (worktree + 本地分支 + claim) —— 见 post_merge_release 注释
      WT_RC=0
      post_merge_release "$session" "$branch" "$wt" || WT_RC=1
      echo ""
      if [ "$LOCAL_SYNC_RC" -eq 0 ] && [ "$WT_RC" -eq 0 ]; then
        echo "🎉 merge 完成: PR #$pr_number → main, worktree + 分支 + claim 已清理"
      else
        echo "⚠️  PR #$pr_number 已合并, 但收尾有未完成项:"
        [ "$LOCAL_SYNC_RC" -ne 0 ] && echo "     · 本地 main 未同步 (见上方诊断; 修复: bash bin/gac/sync-main.sh)"
        [ "$WT_RC" -ne 0 ] && echo "     · worktree 未移除: $wt (修复: bash bin/gac/gac-worktree.sh release $session)"
        echo "   已尽力完成其余清理; 上面的命令不会重跑合并."
      fi
    fi
    ;;


  bump-fast)
    sub="${2:-}"
    arg2="${3:---latest-main}"
    [ -z "$sub" ] && echo "用法: bump-fast <submodule-path> [--sha <sha>|--latest-main]" >&2 && exit 1

    cd "$WS_ROOT"

    # bump-fast 只改根仓 index。它仍要在已建立的 D2/D3 claim 内运行，
    # 不是绕过 claim/commit/PR 的通道。全程不 checkout/fetch 子模块工作树。
    sub_url=$(git config --file .gitmodules --get "submodule.$sub.url" || true)
    [ -z "$sub_url" ] && { echo "❌ 找不到子模块 $sub 的 URL 配置" >&2; exit 1; }

    index_entry=$(git ls-files -s -- "$sub")
    index_meta="${index_entry%%$'\t'*}"
    read -r old_mode old_sha old_stage <<< "$index_meta"
    if [ "$old_mode" != "160000" ] || [ "$old_stage" != "0" ]; then
      echo "❌ $sub 不是当前 index 中的已跟踪子模块" >&2
      exit 1
    fi

    # ls-remote 是唯一远端真相源。显式 --sha 用作乐观并发保护：
    # 只有仍是远端 main tip 才允许写入，避免验证后又落后一个版本。
    if ! remote_main=$(git ls-remote "$sub_url" refs/heads/main); then
      echo "❌ 无法通过 ls-remote 访问 $sub 远端 main" >&2
      exit 1
    fi
    main_tip=$(printf '%s\n' "$remote_main" | awk '$2 == "refs/heads/main" {print $1}')
    if ! printf '%s' "$main_tip" | grep -qE '^[0-9a-fA-F]{40}$'; then
      echo "❌ $sub 远端 main 未返回唯一合法 SHA" >&2
      exit 1
    fi

    if [ "$arg2" = "--latest-main" ]; then
      [ -n "${4:-}" ] && { echo "❌ --latest-main 不接受额外参数" >&2; exit 1; }
      new_sha="$main_tip"
    elif [[ "$arg2" == --sha* ]]; then
      if [ "$arg2" = "--sha" ]; then
        new_sha="${4:-}"
        [ -n "${5:-}" ] && { echo "❌ --sha 不接受额外参数" >&2; exit 1; }
      else
        new_sha="${arg2#--sha=}"
        [ -n "${4:-}" ] && { echo "❌ --sha=<sha> 不接受额外参数" >&2; exit 1; }
      fi
      if ! printf '%s' "$new_sha" | grep -qE '^[0-9a-fA-F]{40}$'; then
        echo "❌ 缺少或非法 sha 值: $new_sha" >&2
        exit 1
      fi
      if [ "$new_sha" != "$main_tip" ]; then
        echo "❌ SHA $new_sha 在远端 main 不可达（当前 main tip: ${main_tip}）" >&2
        exit 1
      fi
    else
      echo "❌ 未知参数: $arg2" >&2
      exit 1
    fi

    # 先解析 registry 和远端版本，所有先决条件通过后才改 index。
    # 若对应项目有 version，读取失败必须 fail-closed，不允许静默跳过。
    sub_name=$(basename "$sub")
    registry_version=$(python3 - "$sub_name" <<'PYEOF'
import re
import sys
from pathlib import Path

name = re.escape(sys.argv[1])
text = Path("docs/project-registry.yaml").read_text(encoding="utf-8")
project = re.search(rf"(?ms)^  {name}:\n(?P<body>(?:    .*\n|\s*\n)*)", text)
if not project:
    raise SystemExit(3)
version = re.search(r'(?m)^    version:\s*["\x27]([^"\x27]+)["\x27]\s*$', project.group("body"))
if not version:
    raise SystemExit(4)
print(version.group(1))
PYEOF
    ) || registry_rc=$?
    registry_rc="${registry_rc:-0}"

    new_version=""
    if [ "$registry_rc" = "0" ]; then
      repo_path=$(printf '%s' "$sub_url" | sed -nE 's|.*github\.com[:/]([^/]+/[^/]+)(\.git)?$|\1|p' | sed 's|\.git$||')
      [ -z "$repo_path" ] && { echo "❌ $sub 存在 registry version，但 URL 不是可识别的 GitHub 仓库" >&2; exit 1; }
      command -v gh >/dev/null 2>&1 || { echo "❌ 同步 $sub registry version 需要 gh" >&2; exit 1; }

      if new_version=$(gh api "repos/$repo_path/contents/pyproject.toml?ref=$new_sha" -q .content 2>/dev/null \
          | python3 -c 'import base64,re,sys; t=base64.b64decode(sys.stdin.read()).decode(); s=re.search(r"(?ms)^\[(?:project|tool\.poetry)\]\s*\n(?P<body>.*?)(?=^\[|\Z)", t); v=re.search(r"(?m)^version\s*=\s*[\x27\"]([^\x27\"]+)[\x27\"]", s.group("body") if s else ""); print(v.group(1) if v else "")') \
          && [ -n "$new_version" ]; then
        :
      elif new_version=$(gh api "repos/$repo_path/contents/package.json?ref=$new_sha" -q .content 2>/dev/null \
          | python3 -c 'import base64,json,sys; print(json.loads(base64.b64decode(sys.stdin.read())).get("version", ""))') \
          && [ -n "$new_version" ]; then
        :
      else
        echo "❌ 无法从 $sub@$new_sha 读取 version，registry 与指针将保持未变" >&2
        exit 1
      fi
    elif [ "$registry_rc" != "3" ] && [ "$registry_rc" != "4" ]; then
      echo "❌ 无法检查 docs/project-registry.yaml 中的 $sub_name" >&2
      exit 1
    fi

    git update-index --cacheinfo 160000,"$new_sha","$sub"
    if [ -n "$new_version" ]; then
      if ! python3 - "$sub_name" "$new_version" <<'PYEOF'
import os
import re
import sys
import tempfile
from pathlib import Path

path = Path("docs/project-registry.yaml")
name = re.escape(sys.argv[1])
version = sys.argv[2]
text = path.read_text(encoding="utf-8")
project = re.search(rf"(?ms)^  {name}:\n(?P<body>(?:    .*\n|\s*\n)*)", text)
if not project:
    raise SystemExit(f"project not found: {sys.argv[1]}")
version_match = re.search(
    r'(?m)^(    version:\s*)["\x27]([^"\x27]+)["\x27](\s*)$', project.group("body")
)
if not version_match:
    raise SystemExit(f"version not found: {sys.argv[1]}")
start = project.start("body") + version_match.start()
end = project.start("body") + version_match.end()
replacement = f'{version_match.group(1)}"{version}"{version_match.group(3)}'
updated = text[:start] + replacement + text[end:]
fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
try:
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(updated)
    os.chmod(temp_name, path.stat().st_mode)
    os.replace(temp_name, path)
except BaseException:
    try:
        os.unlink(temp_name)
    except FileNotFoundError:
        pass
    raise
PYEOF
      then
        git update-index --cacheinfo 160000,"$old_sha","$sub" || true
        echo "❌ registry version 更新失败，已回滚 $sub index 指针" >&2
        exit 1
      fi
      echo "   ✅ docs/project-registry.yaml: $sub_name $registry_version → $new_version"
    fi
    echo "✅ 指针已更新: $sub → $new_sha (bump-fast)"
    echo "   治理要求: 继续完成 claim 校验、commit、tag 与 PR；本命令不替代 D2/D3 门禁"
    ;;
  bump-pointer)
    [ -z "$session" ] && echo "用法: bump-pointer <session> <submodule>" >&2 && exit 1
    validate_session "$session"
    wt="$WS_PARENT/ws-$session"
    sub="${3:-}"
    [ -z "$sub" ] && { echo "❌ 缺少子模块参数" >&2; exit 1; }
    [ ! -d "$wt" ] && { echo "❌ worktree 不存在: $wt" >&2; exit 1; }
    sub_name=$(basename "$sub")
    sub_wt="$wt/$PASW_SUBTREE_DIR/$sub_name"
    [ ! -d "$sub_wt" ] && { echo "❌ 子模块 worktree 不存在: $sub_wt" >&2; exit 1; }
    new_sha=$(git -C "$sub_wt" rev-parse HEAD 2>/dev/null)
    [ -z "$new_sha" ] && { echo "❌ 无法获取 $sub worktree HEAD" >&2; exit 1; }
    # PASW: 验证 SHA 在 submodule remote 上可达 (任意 branch, 不限于 main)
    ( cd "$wt/$sub" && if git branch -r --contains "$new_sha" 2>/dev/null | grep -q .; then
        echo "   ✅ SHA $new_sha 在子模块 remote 上 (CI 可达)"
      else
        echo "   ❌ SHA $new_sha 不在子模块 remote 上" >&2
        echo "   请先 push 子模块分支: cd $sub_wt && git push origin HEAD" >&2
        exit 1
      fi )
    cd "$wt"
    git update-index --cacheinfo 160000,"$new_sha","$sub"
    # ── A (2026-08-06): agora bump → auto-sync bos-registry mirror (防 drift 复发, #1051/#1055 根因) ──
    # agora 改 etc/bos-services.yaml 后, Workspace 根 bos-registry.json 镜像必须跟着 sync,
    # 否则 evidence-gate 报 drift (live vs file) 阻塞 PR. bump-pointer 是精准触发点.
    if [ "$sub" = "projects/agora" ] && [ -f "$wt/bin/ssot/sync-bos-registry.py" ]; then
      if ( cd "$wt" && uv run --with pyyaml python bin/ssot/sync-bos-registry.py --write ) >/dev/null 2>&1; then
        if git -C "$wt" add .omo/_knowledge/bos-registry.json 2>/dev/null; then
          echo "   ✅ bos-registry mirror auto-synced + staged (防 drift, evidence-gate 友好)"
        else
          echo "   ⚠️ bos-registry sync 完成但 stage 失败, 请手动: git add .omo/_knowledge/bos-registry.json"
        fi
      else
        echo "   ⚠️ bos-registry auto-sync 跳过 (sync 失败或 agora 未 init), 记得手动: make sync-bos-registry"
      fi
    fi
    echo "✅ 指针已更新: $sub → $new_sha"
    echo "   下一步: git commit -m 'bump $sub' && gac-worktree.sh submit $session"
    ;;

  list)
    echo "=== GaC worktree 列表 ==="
    git worktree list
    echo ""
    echo "=== PASW 子模块 Worktree ==="
    for wt_path in "$WS_PARENT"/ws-*/; do
      [ -d "$wt_path" ] || continue
      wt_name=$(basename "$wt_path")
      sub_list=""
      for sub in "${PASW_ISOLATED_SUBS_ARRAY[@]-}"; do
        [ -n "$sub" ] || continue
        sub_name=$(basename "$sub")
        [ -d "$wt_path/$PASW_SUBTREE_DIR/$sub_name" ] && sub_list="$sub_list $sub_name"
      done
      [ -n "$sub_list" ] && echo "  $wt_name:$sub_list"
    done
    ;;

  agents)
    # Agent 活动看板: 显示所有活跃 worktree 及其状态 + 文件冲突检测
    echo "=== Agent 活动看板 $(date -u +%Y-%m-%dT%H:%M:%Z) ==="
    echo ""

    # 用临时文件存储每个 session 的文件列表 (兼容 bash 3.2)
    TMP_DIR=$(mktemp -d)
    # 清理临时目录 (脚本退出时)
    trap "rm -rf $TMP_DIR" EXIT

    # 第一遍: 收集所有 agent 的修改文件
    for wt_path in "$WS_PARENT"/ws-*/; do
      [ -d "$wt_path" ] || continue
      wt_name=$(basename "$wt_path")
      session="${wt_name#ws-}"
      git -C "$wt_path" diff --name-only HEAD 2>/dev/null > "$TMP_DIR/$session.files" || true
    done

    # 第二遍: 显示状态 + 冲突检测
    printf "%-28s %-22s %-10s %-8s %-12s %s\n" "SESSION" "BRANCH" "LAST" "PR" "PASW" "CONFLICT"
    printf "%-28s %-22s %-10s %-8s %-12s %s\n" "------" "------" "----" "--" "----" "--------"
    now=$(date +%s)
    for wt_path in "$WS_PARENT"/ws-*/; do
      [ -d "$wt_path" ] || continue
      wt_name=$(basename "$wt_path")
      session="${wt_name#ws-}"

      # 分支
      branch=$(git -C "$wt_path" branch --show-current 2>/dev/null || echo "detached")
      [ ${#branch} -gt 20 ] && branch="${branch:0:17}..."

      # 最后 commit 时间
      last_commit=$(git -C "$wt_path" log -1 --format=%ct 2>/dev/null || echo 0)
      if [ "$last_commit" -gt 0 ]; then
        age_min=$(( (now - last_commit) / 60 ))
        if [ "$age_min" -lt 60 ]; then
          age="${age_min}m"
        elif [ "$age_min" -lt 1440 ]; then
          age=$(( age_min / 60 ))"h"
        else
          age=$(( age_min / 1440 ))"d"
        fi
      else
        age="?"
      fi

      # PR 状态
      pr_status="-"
      if command -v gh >/dev/null 2>&1 && [ "$branch" != "detached" ]; then
        pr_num=$(gh pr list --head "$branch" --state open --json number 2>/dev/null | python3 -c "import sys,json; d=json.load(sys.stdin); print(d[0]['number'] if d else '')" 2>/dev/null)
        [ -n "$pr_num" ] && pr_status="#${pr_num}"
        if [ -z "$pr_num" ]; then
          merged=$(gh pr list --head "$branch" --state merged --json number 2>/dev/null | python3 -c "import sys,json; d=json.load(sys.stdin); print(d[0]['number'] if d else '')" 2>/dev/null)
          [ -n "$merged" ] && pr_status="merged"
        fi
      fi

      # PASW 隔离状态
      pasw=""
      for sub_name in "${PASW_ISOLATED_SUBS_ARRAY[@]-}"; do
        [ -d "$wt_path/$PASW_SUBTREE_DIR/$sub_name" ] && pasw="$pasw $sub_name"
      done
      pasw=$(echo "$pasw" | xargs)
      [ -z "$pasw" ] && pasw="-"

      # 冲突检测: 检查与其他 agent 修改的文件是否重叠
      conflict=""
      if [ -f "$TMP_DIR/$session.files" ]; then
        for other_file in "$TMP_DIR"/*.files; do
          [ -f "$other_file" ] || continue
          other_session=$(basename "$other_file" .files)
          [ "$other_session" = "$session" ] && continue
          # 找交集 (comm 需要排序, 用 sort + uniq -d 替代)
          if sort "$TMP_DIR/$session.files" "$other_file" | uniq -d | grep -q .; then
            conflict="$other_session"
            break
          fi
        done
      fi
      [ -z "$conflict" ] && conflict="-"

      printf "%-28s %-22s %-10s %-8s %-12s %s\n" "$session" "$branch" "$age" "$pr_status" "$pasw" "$conflict"
    done
    echo ""
    echo "总计: $(ls -d "$WS_PARENT"/ws-*/ 2>/dev/null | wc -l | tr -d ' ') 个活跃 worktree"
    ;;

  onboard)
    # 新 Agent 入职引导: claim + 环境初始化 + 引导信息
    [ -z "$session" ] && echo "用法: onboard <session>" >&2 && exit 1
    validate_session "$session"
    echo "🚀 Agent 入职引导: $session"
    echo ""

    # 1. Claim worktree (自动 PASW 隔离 + 冲突检测)
    echo "── 1. 创建隔离 worktree ──"
    bash "$0" claim "$session" || exit 1
    wt="$WS_PARENT/ws-$session"

    # 2. 显示项目引导
    echo ""
    echo "── 2. 项目引导 ──"
    if [ -f "$wt/AGENTS.md" ]; then
      echo "📄 项目 AGENTS.md 前 30 行:"
      head -30 "$wt/AGENTS.md"
      echo "..."
    fi

    # 3. 推荐 workflow
    echo ""
    echo "── 3. 推荐工作流 ──"
    echo "  启动 agent-workflow:"
    echo "    cd $wt"
    echo "    uv run --with pyyaml python bin/agent-workflow.py bootstrap"
    echo "    uv run --with pyyaml python bin/agent-workflow.py start <workflow-id> --profile <agent> --objective '<summary>'"

    # 4. 下一步
    echo ""
    echo "── 4. 快速开始 ──"
    echo "   编辑文件: cd $wt"
    echo "   提交改动: git add . && git commit -m '...'"
    echo "   推送 PR:  bash bin/gac/gac-worktree.sh submit $session"
    echo "   查看状态: bash bin/gac/gac-worktree.sh agents"
    echo ""
    echo "✅ 入职完成! 祝编码愉快 🎉"
    ;;

  cleanup)
    # 旧手动 TTL 兼容入口；定时回收的 canonical successor 是 prune-zombie-worktrees.py。
    # 判定: mtime (非 atime — relatime 下 atime 不更新) 超 TTL 且无脏改动 → 删除
    TTL_HOURS="${PASW_TTL_HOURS:-24}"
    DRY=false
    [ "${2:-}" = "--dry-run" ] && DRY=true
    echo "=== Worktree Cleanup TTL=${TTL_HOURS}h dry=$DRY ==="
    now=$(date +%s)
    pruned=0
    for wt_path in "$WS_PARENT"/ws-*/; do
      [ -d "$wt_path" ] || continue
      wt_name=$(basename "$wt_path")
      # 用 mtime (GNU: stat -c %Y / BSD: stat -f %m)
      # 两个坑必须同时避开:
      #   1) GNU 的 `stat -f` 是 filesystem 模式 —— 不报错却打印多行 filesystem 信息,
      #      其输出喂给 $(( )) 会被当变量名 ⇒ `File: unbound variable` (set -u 下整段退出).
      #      旧写法 `stat -f %m ... || stat -c %Y ...` 在 Linux 上正好踩中.
      #   2) 命令替换失败会触发 set -e ⇒ 必须 `|| true`, 否则先试的那个在异平台
      #      失败时脚本直接退出, fallback 永远跑不到 (本机实测).
      last_mtime=$(stat -c %Y "$wt_path" 2>/dev/null || true)
      case "$last_mtime" in
        ''|*[!0-9]*) last_mtime=$(stat -f %m "$wt_path" 2>/dev/null || true) ;;
      esac
      case "$last_mtime" in
        ''|*[!0-9]*) last_mtime=0 ;;
      esac
      age_hours=$(( (now - last_mtime) / 3600 ))
      if [ "$age_hours" -lt "$TTL_HOURS" ]; then
        continue
      fi
      # 归属闸门: 只操作 git worktree list 登记在本仓的目录。
      # 放在此处（TTL 判定后、任何 `git -C "$wt_path"` 之前）意味着连脏项探测
      # 都不会跑在别仓目录上 —— 否则非 git 目录会静默穿过脏项探测的
      # `2>/dev/null` 直达 `worktree remove --force`。
      if ! worktree_is_owned "$wt_path"; then
        echo "  ⏭️  $wt_name 非本仓 worktree, 跳过 (归属校验)"
        continue
      fi
      # claim 闸门: 该 worktree 的分支若有活跃 claim 登记, 跳过。
      # 分支名是台账的键 (不是 session 名), 且 worktree 自己能报出它。
      # detached HEAD 下 rev-parse 返回字面量 "HEAD" ⇒ 排除 (否则拿它去查台账).
      wt_branch=$(git -C "$wt_path" rev-parse --abbrev-ref HEAD 2>/dev/null || true)
      if [ -n "$wt_branch" ] && [ "$wt_branch" != "HEAD" ] && branch_has_active_claim "$wt_branch"; then
        echo "  ⏭️  $wt_name 有活跃 claim, 跳过 (branch=$wt_branch)"
        continue
      fi
      # 有未提交改动则跳过 (防丢工作)
      # 用 porcelain 而非 diff/diff --cached: 后者**不覆盖 untracked**, 于是
      # 「只留了 ?? 新文件」的 worktree 会被判为干净并整目录 --force 删除。
      # 实证 (2026-10-07): ws-kos-mos-p0 的 3 个脏项全是 `??` (runtime/*.yaml,
      # runtime/affected/), diff 报 clean ⇒ 旧闸门放行。release 路径早已改用
      # porcelain (见 verify_clean_for_force_removal 的注释), cleanup 侧漏了。
      if [ -n "$(git -C "$wt_path" status --porcelain --untracked-files=all 2>/dev/null)" ]; then
        echo "  ⏭️  $wt_name 有未提交改动, 跳过 (age=${age_hours}h)"
        continue
      fi
      # PASW: 先清理子模块 worktree
      for sub_name in "${PASW_ISOLATED_SUBS_ARRAY[@]-}"; do
        sub_wt="$wt_path/$PASW_SUBTREE_DIR/$sub_name"
        if [ -d "$sub_wt" ]; then
          (git -C "$wt_path/$sub" worktree remove "$sub_wt" 2>/dev/null) || rm -rf "$sub_wt" 2>/dev/null || true
          echo "   🧹 已清理 $sub_name worktree"
        fi
      done
      rmdir "$wt_path/$PASW_SUBTREE_DIR" 2>/dev/null || true
      if [ "$DRY" = true ]; then
        echo "  🧹 [dry-run] 将回收: $wt_name (age=${age_hours}h)"
      else
        # BET-Y2Q4-T10-209: delivery-state merge-rescue (best-effort, 永不阻断移除)
        rescue_delivery_state "$wt_path" || true
        git worktree remove --force "$wt_path" 2>&1 | head -1
        branch="work/${wt_name#ws-}"
        git branch -D "$branch" 2>/dev/null | head -1
        echo "  🧹 回收: $wt_name (age=${age_hours}h)"
      fi
      pruned=$((pruned+1))
    done
    echo "=== Cleanup 完成 (回收 $pruned) ==="
    ;;

  *)
    echo "GaC worktree per session (ADR-0106 P2)"
    echo ""
    echo "用法: gac-worktree.sh {guard-submodules [--fix]|claim|submit [--strict]|merge|release|release-diagnose|bump-fast|bump-pointer|list|agents|onboard|cleanup} [args]"
    echo ""
    echo "  guard-submodules [--fix]  子模块 gitlink 新鲜度 + remote 完整性 (advisory)"
    echo "  claim <session>      创建 worktree + 分支 work/<session>"
    echo "  submit [--strict] <session>  proposal-only → MANAGED_SUCCESSOR_REQUIRED"
    echo "                       --strict: 子模块 pointer 不可达时阻止提案 (默认仅 warning)"
    echo "  merge <session>      squash 合并 PR + release worktree + 删分支"
    echo "  release <session>    清理 worktree (手动, 合并后)"
    echo "  release-diagnose <session>  只读诊断 release 阻塞项 (不修改 worktree)"
    echo "  bump-fast <submodule-path> [--sha <sha>|--latest-main]  流程内快速更新单个子模块指针"
    echo "  bump-pointer <session> <submodule>  更新子模块指针到 worktree HEAD"
    echo "  list                 列所有 worktree + PASW 状态"
    echo "  agents               Agent 活动看板 (session/分支/PR/活跃时间)"
    echo "  onboard <session>    新 Agent 入职引导 (claim + 环境 + 引导)"
    echo "  cleanup              回收 TTL 过期 worktree (PASW_TTL_HOURS, 默认 24h)"
    echo ""
    echo "PASW 隔离子模块: ${PASW_ISOLATED_SUBS_ARRAY[*]-}"
    echo "session 命名: 只允许 [a-z0-9-] (如 fix-route-bug)"
    exit 1
    ;;
esac
