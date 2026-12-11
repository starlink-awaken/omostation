"""lane 隔离的 pre-commit 路径确实接线且 blocking。

背景（2026-12-11）：`bin/change-lane-check.py` 的注释长期写着「lane 隔离在三条路径上
全部空转（CI 的 --staged 读到空集 / PUSH_RANGE 无导出点 / **pre-commit 不调它**）」。
实测**最后一句已过期** —— `bin/gac/hook-runner.sh:210-211` 以 `--staged` 调它，且
`run_check` 的 blocking 位为 `true`（本批把 3 个 registry 一起 `git add` 时被它当场
拦下：`mixed lanes=governance_code,governance_state`）。

这条用例把「接线 ≠ 非空转」钉住：注释可以写错，线不能悄悄被拆。
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RUNNER = ROOT / "bin" / "gac" / "hook-runner.sh"


def _problems(lines: list[str]) -> list[str]:
    line = next((l for l in lines if "change-lane-check.py" in l and "--staged" in l), "")
    if not line:
        return ["没有 `change-lane-check.py --staged` 的调用 —— pre-commit 路径断线"]
    if "run_check" not in line:
        return [f"该行不是经 run_check 调的（blocking 位无从谈起）: {line}"]
    if " true " not in f" {line} ":
        return [f"blocking 位不是 true ⇒ 拦不住混合 lane: {line}"]
    return []


def test_pre_commit_path_runs_change_lane_check_blocking() -> None:
    assert RUNNER.is_file(), f"缺 {RUNNER}"
    problems = _problems(RUNNER.read_text(encoding="utf-8").splitlines())
    assert problems == [], problems


def test_detector_is_not_a_no_op() -> None:
    """合成违规自证：拆掉调用 / 把 blocking 改成 false，检测器都要点名。"""
    real = RUNNER.read_text(encoding="utf-8").splitlines()
    assert _problems(real) == [], "基线本身就该是接线的"
    staged = next(l for l in real if "change-lane-check.py" in l and "--staged" in l)
    assert _problems([l for l in real if l != staged]), "拆掉调用后检测器没反应"
    assert _problems([staged.replace(" true ", " false ") if l == staged else l for l in real]), (
        "blocking 改成 false 后检测器没反应"
    )
