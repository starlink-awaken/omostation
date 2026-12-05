#!/usr/bin/env python3
"""contract_gatekeeper.py 跨副本判定等价性守卫（DIRECT-IO-GATE-TWO-TREES-TWO-COPIES）。

同一份 direct-IO 契约在 `projects/**/scripts/contract_gatekeeper.py` 有多份实现副本:
root 门禁 (`omo lint direct-omo-io`) 用 ecos 份, 各子仓自家 CI 用自己那份。2026-11 的
PR #122 (aetherforge 新增 `quota_ledger.py`, 内含 `.mkdir()` 与 `open(..., "a")`) 因此
「子仓绿、root 红」—— 旧副本没有方法名级 mutation 判定, 看不见这两个调用。

**是否收敛副本属 principal 裁决**(该债 `decision_needed` 第 (1) 问)。本守卫不裁决, 只把
判定面的分歧**钉住**: 对固定样本集, 各副本给出的「命中行号集合」去重后必须等于
`REVIEWED_AGREEMENT`。任何变化(收敛成一份, 或进一步分叉)都会让本判据红, 迫使修改者
显式更新这份看过眼的清单, 而不是让某一份副本静默地失去/获得判定能力。

样本集原则: 一个样本只测一个判定面, 样本名即判据。判定取「命中行号集合」而不是消息
文案 —— 各副本的文案本来就不同, 判定的**有无与位置**才是契约面。

Exit code: 0 当实测 == REVIEWED_AGREEMENT, 否则 1; `--advisory` 只报告不阻断。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[2]
COPY_GLOB = "projects/**/scripts/contract_gatekeeper.py"

SAMPLES: dict[str, str] = {
    # 赋值给名字带 path 的变量 —— 旧副本的 visit_Assign 要求 target 名含 "path"
    "assign_path_name": 'ledger_path = ".omo/state/x.yaml"\n',
    # pathlib 变更调用: 旧副本命中两次(构造 + 方法), ecos 只命中一次(仅方法)
    "mutation_write_text": 'from pathlib import Path\nPath(".omo/x").write_text("v")\n',
    # os.* 变更 —— 只有 ecos 有 _OS_MUTATION_NAMES
    "os_makedirs": 'import os\nos.makedirs(".omo/x", exist_ok=True)\n',
    # 辅助写手 —— 只有 ecos 有 MUTATION_HELPER_NAMES
    "helper_write_yaml": 'write_yaml_atomic(".omo/x", {})\n',
    "open_write": 'open(".omo/x", "w")\n',
    # 纯读 —— ecos 只判变更(不命中), 旧副本按字面量前缀判(命中)
    "benign_read": 'from pathlib import Path\nPath(".omo/x").read_text()\n',
    # 允许路径上的变更 —— 两边都不该命中
    "allowed_write": 'from pathlib import Path\nPath("src/x.py").write_text("v")\n',
    "spaces_mkdir": 'from pathlib import Path\nPath("spaces/k").mkdir()\n',
}

# 2026-12-02 实测 (本机 9 份副本; CI recursive 检出为 10 份, 多出 knowledge/kairon-security)。
# key = 样本名, value = 该样本上**出现过**的命中行号集合 (去重 + 排序)。
# 两份判定面: ecos (变更语义) vs 其余 8 份 (字面量前缀语义)。
REVIEWED_AGREEMENT: dict[str, list[list[int]]] = {
    "assign_path_name": [[], [1]],
    "mutation_write_text": [[2], [2, 2]],
    "os_makedirs": [[], [2]],
    "helper_write_yaml": [[], [1]],
    "open_write": [[1]],
    "benign_read": [[], [2, 2]],
    "allowed_write": [[]],
    "spaces_mkdir": [[2]],
}


def discover_copies() -> list[Path]:
    return sorted(WORKSPACE.glob(COPY_GLOB))


def load_copy(path: Path):
    name = "cg_" + hashlib.sha256(str(path).encode()).hexdigest()[:12]
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载副本: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _verdicts(copies: list[Path], samples: dict[str, str]) -> dict[str, list[list[int]]]:
    """每个样本上出现过的命中行号集合 (去重 + 排序)。"""
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        per_copy: dict[str, dict[str, tuple[int, ...]]] = {}
        for copy in copies:
            module = load_copy(copy)
            check_file = getattr(module, "check_file", None)
            if not callable(check_file):
                raise RuntimeError(f"副本没有 check_file: {copy}")
            row: dict[str, tuple[int, ...]] = {}
            for sample_name, source in samples.items():
                target = tmpdir / f"{sample_name}.py"
                target.write_text(source, encoding="utf-8")
                hits = check_file(target)
                row[sample_name] = tuple(sorted(line for line, _detail in hits))
            per_copy[str(copy)] = row

    matrix: dict[str, list[list[int]]] = {}
    for sample_name in samples:
        distinct = {per_copy[key][sample_name] for key in per_copy}
        matrix[sample_name] = sorted((list(v) for v in distinct), key=lambda v: (len(v), v))
    return matrix


def _fake_copy(tmpdir: Path, name: str, hits: dict[str, bool]) -> Path:
    """合成副本, 只为自证检测器不是空转。"""
    lines = [
        "from pathlib import Path",
        "",
        f"HITS = {hits!r}",
        "",
        "",
        "def check_file(path):",
        "    for sample, want in HITS.items():",
        "        if sample in path.name and want:",
        "            return [(1, 'synthetic')]",
        "    return []",
        "",
    ]
    target = tmpdir / f"{name}.py"
    target.write_text("\n".join(lines), encoding="utf-8")
    return target


def self_test() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        a = _fake_copy(tmpdir, "fake_a", {"os_makedirs": False})
        b = _fake_copy(tmpdir, "fake_b", {"os_makedirs": False})
        assert _verdicts([a, b], SAMPLES) == {name: [[]] for name in SAMPLES}, "同形副本应完全一致"

        c = _fake_copy(tmpdir, "fake_c", {"os_makedirs": True})
        matrix = _verdicts([a, c], SAMPLES)
        assert matrix["os_makedirs"] == [[], [1]], matrix
        # 反向: 检测器必须看得见分歧, 且分歧只落在被改的那个样本上
        assert all(matrix[name] == [[]] for name in SAMPLES if name != "os_makedirs"), matrix


def main() -> int:
    parser = argparse.ArgumentParser(description="contract_gatekeeper 跨副本判定等价性守卫")
    parser.add_argument("--json", action="store_true", help="emit JSON report")
    parser.add_argument("--advisory", action="store_true", help="只报告不阻断 (exit 0)")
    parser.add_argument("--self-test", action="store_true", help="自证检测器不是空转")
    args = parser.parse_args()

    if args.self_test:
        self_test()

    copies = discover_copies()
    matrix = _verdicts(copies, SAMPLES)
    ok = matrix == REVIEWED_AGREEMENT
    divergent = sorted(name for name, values in matrix.items() if len(values) > 1)

    report = {
        "ok": ok,
        "converged": not divergent,
        "copy_count": len(copies),
        "copies": [str(path.relative_to(WORKSPACE)) for path in copies],
        "divergent_samples": divergent,
        "reviewed_agreement": REVIEWED_AGREEMENT,
        "measured_agreement": matrix,
    }

    if args.json:
        json.dump(report, sys.stdout, indent=2, sort_keys=True, ensure_ascii=False)
        sys.stdout.write("\n")
    else:
        status = "OK" if ok else "DRIFT"
        print(
            f"[{status}] contract-gatekeeper-copies: {len(copies)} copies, "
            f"divergent_samples={len(divergent)} (converged={not divergent})"
        )
        for name in divergent:
            print(f"  [divergent] {name}: measured={matrix[name]} reviewed={REVIEWED_AGREEMENT[name]}")
        if not ok:
            for name in sorted(set(matrix) | set(REVIEWED_AGREEMENT)):
                if matrix.get(name) != REVIEWED_AGREEMENT.get(name):
                    print(f"  [reviewed-drift] {name}: measured={matrix.get(name)} reviewed={REVIEWED_AGREEMENT.get(name)}")

    return 0 if (ok or args.advisory) else 1


if __name__ == "__main__":
    raise SystemExit(main())
