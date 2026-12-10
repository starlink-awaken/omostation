"""CI 接线自证判据 —— 「元规则那一组」是否真的在 CI 里被跑 (BET-Y2Q4-T10-379).

背景：根仓 `tests/unit/**` **不会自动进 CI**（`ci-python-coverage.yml` 只覆盖
`projects/{omo,model-driven,l4-kernel,aetherforge,bus-foundation}`）。根仓测试面靠
`.github/workflows/governance-check.yml` 里的**逐文件显式白名单**（2026-12-10 实测
288 条 `tests/unit/`）与目录级批量步接入。于是「判据存在于仓库」与「判据在 CI 上被跑」
是两件事，后者需要逐条点名。

本文件把「接线」本身变成可执行契约：下面 13 个路径（12 个守元规则的判据 +
本文件自身）每一个都必须出现在 workflow 的一行 `python3 -m pytest <path>` 上。

判据口径说明（避免假绿）：
  * 只查「文本里出现」不够 —— workflow 的注释里也能提到路径；因此这里查的是
    **可执行行**：该路径必须紧跟在 `python3 -m pytest ` 之后。
  * 本文件把自己也列入清单 ⇒ 谁把本行删掉，本文件同样变红。

变异验证：从 workflow 里删掉任一 pytest 路径 ⇒ 本文件红；复原 ⇒ 绿。
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = ROOT / ".github" / "workflows" / "governance-check.yml"

# 12 个「元规则」判据（CI 接线语义 / 断口跳过 / not_measured 诚实闭环）+ 本文件自身
WIRED_JUDGES = (
    "tests/unit/test_ci_surfaces_check_tool_scope.py",
    "tests/unit/test_ci_surfaces_false_wiring_invocation.py",
    "tests/unit/test_ci_surfaces_wired_count_note.py",
    "tests/unit/test_ci_surfaces_wired_semantics.py",
    "tests/unit/test_gate_broken_skip_report.py",
    "tests/unit/gac/test_not_measured_reason_vocabulary.py",
    "tests/unit/gac/test_check_evidence_honest_closure_not_measured.py",
    "tests/unit/gac/test_check_severity_registry_not_measured.py",
    "tests/unit/gac/test_check_work_landed_not_measured.py",
    "tests/unit/gac/test_gac_local_gate_not_measured.py",
    "tests/unit/gac/test_dependency_baseline_not_measured.py",
    "tests/unit/test_doc_link_check_not_measured.py",
    "tests/unit/gac/test_ci_surface_judges_wired.py",
)


def test_meta_judges_are_executed_by_the_governance_workflow() -> None:
    assert WORKFLOW.is_file(), f"CI workflow 不存在: {WORKFLOW}"

    lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
    missing = [
        path
        for path in WIRED_JUDGES
        if not any(f"python3 -m pytest {path}" in line for line in lines)
    ]
    assert not missing, (
        "以下判据在 .github/workflows/governance-check.yml 里没有可执行的 pytest 行 —— "
        "「存在于仓库」不等于「在 CI 上被跑」: " + ", ".join(missing)
    )
