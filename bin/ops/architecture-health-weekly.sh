#!/usr/bin/env bash
# architecture-health-weekly.sh — 跑 arch-health-meter 并写周报到 docs/reports/
# (BET-Y1Q4-T6-18)
#
# 用法:
#   bash bin/ops/architecture-health-weekly.sh [--no-snapshot]
#
# 周报输出:
#   docs/reports/architecture-health-weekly.md
#   docs/reports/architecture-health-weekly-<date>.md (snapshot; --no-snapshot 跳过)
#
# 调度 (人工, 不自动注册):
#   launchd snippet: bin/ops/launchd/com.omostation.arch-health-weekly.plist

set -euo pipefail

WS="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
REPORT_DIR="$WS/docs/reports"
LIVE="$REPORT_DIR/architecture-health-weekly.md"
SNAPSHOT="$REPORT_DIR/architecture-health-weekly-$(date -u +%Y%m%d).md"

mkdir -p "$REPORT_DIR"

# 登记条目 (bin/_registry/scripts/observability/architecture-health-weekly.yaml)
# 声明了 `--no-snapshot`: 重跑周报时不落日期快照, 避免同一天多次运行堆叠空文件。
SNAPSHOT_MODE=1
for arg in "$@"; do
  case "$arg" in
    --no-snapshot) SNAPSHOT_MODE=0 ;;
    *)
      echo "未知参数: $arg (可用: --no-snapshot)" >&2
      exit 2
      ;;
  esac
done

echo "Collecting 6-dim architecture health..."
RAW=$(python3 "$WS/bin/arch-health-meter.py" --week 2>/dev/null) || {
    echo "ERROR: arch-health-meter failed" >&2
    exit 1
}

{
    # frontmatter 由生成器管理 (doc-lifecycle lint 豁免面 docs/reports 生成报告)
    echo "---"
    echo "type: ephemeral"
    echo "status: active"
    echo "created: $(date -u +%Y-%m-%d)"
    echo "---"
    echo
    echo "# 架构健康度 6 维度周报"
    echo
    echo "> 自动生成: \`bash bin/ops/architecture-health-weekly.sh\` (T6-18)"
    echo
    echo "$RAW"
} > "$LIVE"

if [ "$SNAPSHOT_MODE" -eq 1 ]; then
  cp "$LIVE" "$SNAPSHOT"
  echo "📸 Snapshot: $SNAPSHOT"
else
  echo "⏭ snapshot 已跳过 (--no-snapshot)"
fi

echo "✅ Wrote $LIVE"
