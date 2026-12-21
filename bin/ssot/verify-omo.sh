#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"

# 子模块已解耦 (PR #6245): 主仓干净检出没有 projects/omo, 下面 5 步全部无法执行。
# 显式 SKIP 而不是让 uv 报 "Project directory `projects/omo` does not exist" ——
# 那不是失败, 是输入没备齐 (同 gac-gate job 的解耦口径)。
if [ ! -d projects/omo ]; then
  echo "⚠️ projects/omo 未检出 (子模块已解耦) —— skip verify-omo.sh [1/5]~[5/5]"
  exit 0
fi

echo "[1/5] Syncing .omo state"
# sync_omo_state.py 已随 scripts 子模块清理归档 (ADR-0394), 功能并入 omo CLI state sync
uv run --project projects/omo --frozen python -m omo.cli state sync

echo "[2/5] Running governance lint gates"
pushd projects/omo >/dev/null
uv sync --quiet   # 显式 sync (确保 pydantic 等依赖装好, 避免 CI uv 缓存致 import fail)
uv run python -m omo.cli lint direct-omo-io
uv run python -m omo.cli lint sensitive-governed-writes
uv run python -m omo.cli lint ingress-registry --workspace-root ../..
uv run python -m omo.cli lint mutation-surfaces --workspace-root ../..
uv run python -m omo.cli lint internal-write-profiles --workspace-root ../..
uv run python -m omo.cli lint state-plane-assets --workspace-root ../..
uv run python -m omo.cli lint c2g-omo-boundary --workspace-root ../..
uv run python -m omo.cli lint ingress-artifacts --workspace-root ../..
uv run python -m omo.cli lint mutation-ledger --workspace-root ../..
uv run python -m omo.cli lint task-policy --all --workspace-root ../..
popd >/dev/null

echo "[3/5] Validating active and planned tasks"
# uv run --project 加载 omo 完整依赖 (pydantic 等), 替代裸 PYTHONPATH+python3 (CI 缺依赖)
uv run --project projects/omo --frozen python -m omo.omo_worker task validate --all-active
uv run --project projects/omo --frozen python -m omo.omo_worker task validate --all-planned

echo "[4/5] Running governance regression tests"
# omo/tests/unit/** 不在任何 CI 白名单里, 仓根字面量扫描必须显式点名,
# 否则「CI 绿」不构成它的证据 (同 governance-check.yml 里 "ADR-0456 B1 call-time write-plane
# gate" 那条 step 的先例, BET-Y2Q4-T10-239)。
pushd projects/omo >/dev/null
uv run pytest \
  tests/test_omo_ingress.py \
  tests/test_omo_gc.py \
  tests/test_omo_governance.py \
  tests/test_omo_governance_surfaces.py \
  tests/test_omo_direct_io_gate.py \
  tests/test_omo_task_policy.py \
  tests/test_opc_p5_p7_runtime.py \
  tests/unit/test_omo_src_root_literal_scan.py \
  tests/unit/test_omo_code_root_parity.py \
  tests/unit/test_omo_root_plane_landing.py \
  -q
popd >/dev/null

echo "[5/5] Running legacy .omo regression tests"
if [ -d .omo/tests ]; then
  uv run --with pyyaml --with pytest python3 -m pytest .omo/tests -q
else
  echo "⚠️ .omo/tests 不存在 (legacy tests 迁移到 projects/omo/tests), skip [5/5]"
fi
