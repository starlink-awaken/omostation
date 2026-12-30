#!/usr/bin/env bash
# Existing Make/CLI lifecycle entry. Install Cockpit dependencies explicitly first.
# PORT (or COCKPIT_DASHBOARD_PORT), WORKSPACE and OMOSTATION_STATE_ROOT are supported.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$HERE/../../lib/cockpit_dashboard_lifecycle.py" "$@"
