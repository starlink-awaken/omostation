"""两条 `evidence_refs` 判定必须在同一语料上给出同一结论。

债 OMO-DEBT-EVIDENCE-REF-ACCEPTANCE-TWO-JUDGES 的核心症状是「同一个字段各写各的
判定」：终态面 `bin/ssot/_shared.py:_ref_is_existing_file` 与非终态面
`omo.omo_debt_metrics._resolve_ref_path`（配合 `_path_exists`）对同一条 ref
各判各的。本文件不统一它们（那是判据口径变更，留 principal），而是把
「它们必须一致」变成**可执行契约**：任一侧被改出分歧，本文件当场红。

正控制：`test_harness_detects_a_deliberate_divergence` 用一个人为不一致的比较器
自证检测器非空转；`test_corpus_is_not_empty` 保证语料非空（否则「全一致」是空话）。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SHARED = ROOT / "bin" / "ssot" / "_shared.py"


def _load_shared():
    spec = importlib.util.spec_from_file_location("ssot_shared_under_test", SHARED)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _shared_check_evidence(refs: list[object], root: Path) -> bool:
    """主仓第一条判定: `_shared.check_evidence`（只给 evidence_refs, 不触发文本兜底）。"""
    return bool(_load_shared().check_evidence({"evidence_refs": refs}, root)[1])


def _terminal(ref: object, root: Path) -> bool:
    """终态面：整串当路径，读不出即未命中。"""
    return bool(_load_shared()._ref_is_existing_file(ref, root))


# omo 只在 interface-check 的 cwd (`projects/omo`) 下可导入；shadow 批从仓根跑
# `pytest tests/unit`, 那里没有 omo —— 用 importorskip 让它**跳过**而不是 collection
# error（跳过不是红, 也不假装通过）。
dm = pytest.importorskip(
    "omo.omo_debt_metrics",
    reason="omo 不在 sys.path（shadow 批从仓根跑；本文件在 interface-check 的 cwd=projects/omo 下真跑）",
)


def _nonterminal(ref: object, root: Path) -> bool:
    """非终态面：同样整串当路径（绝对原样 / 相对 repo_root），读不出即未命中。"""
    path = dm._resolve_ref_path(root, ref)
    return False if path is None else bool(dm._path_exists(path))


def _corpus() -> list[object]:
    """真实语料：155 条债务条目的 evidence_refs + mitigation_refs（含畸形项）。"""
    import yaml

    refs: list[object] = []
    items = ROOT / ".omo" / "debt" / "items"
    for f in sorted(items.glob("*.yaml")):
        data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        for field in ("evidence_refs", "mitigation_refs"):
            for ref in data.get(field) or []:
                refs.append(ref)
    return refs


def _load_scheduler():
    """主仓第三条判定: `bin/gac/debt-review-scheduler.py` (脚本, 用文件路径加载)。"""
    spec = importlib.util.spec_from_file_location(
        "debt_review_scheduler_under_test", ROOT / "bin" / "gac" / "debt-review-scheduler.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _scheduler(refs: list[object], root: Path) -> bool:
    """只看 `evidence_refs` 时, 主仓 scheduler 的证据可核判定。"""
    return bool(_load_scheduler().has_verifiable_evidence({"evidence_refs": refs}, root))


def _shapes() -> list[object]:
    """合成形态：真路径 / 假路径 / `path:行号` / 长散文 / 非 str / 空串。"""
    return [
        "bin/ssot/_shared.py",
        "bin/ssot/NOPE-DOES-NOT-EXIST.py",
        "bin/ssot/_shared.py:171",
        "bin/ssot/_shared.py:171-198 (注解)",
        "",
        "   ",
        12345,
        None,
        "/etc/hosts",
    ]


def test_corpus_is_not_empty() -> None:
    assert len(_corpus()) > 100, "真实语料过小 —— 一致性结论没有覆盖面"


@pytest.mark.parametrize("ref", _shapes(), ids=repr)
def test_shapes_agree(ref: object) -> None:
    assert _terminal(ref, ROOT) == _nonterminal(ref, ROOT), f"两条判定对 {ref!r} 分歧"


def test_real_corpus_agrees() -> None:
    bad = [ref for ref in _corpus() if _terminal(ref, ROOT) != _nonterminal(ref, ROOT)]
    assert bad == [], f"{len(bad)} 条真实 ref 上两条判定分歧: {bad[:5]!r}"


@pytest.mark.parametrize("ref", _shapes(), ids=repr)
def test_third_judge_agrees_on_shapes(ref: object) -> None:
    """主仓内部两条判定 (_shared.check_evidence vs debt-review-scheduler) 在看 evidence_refs 时必须一致。"""
    assert _shared_check_evidence([ref], ROOT) == _scheduler([ref], ROOT), f"对 {ref!r} 分歧"


def test_third_judge_agrees_on_real_corpus() -> None:
    bad = [
        ref
        for ref in _corpus()
        if _shared_check_evidence([ref], ROOT) != _scheduler([ref], ROOT)
    ]
    assert bad == [], f"{len(bad)} 条真实 ref 上主仓两条判定分歧: {bad[:5]!r}"


def test_harness_detects_a_deliberate_divergence() -> None:
    """检测器自证：人为造一个不一致的比较器，必须被本文件的判据点名。"""
    ref = "bin/ssot/_shared.py"
    diverged = _terminal(ref, ROOT) != (not _nonterminal(ref, ROOT))
    assert diverged, "检测器连人为分歧都看不见 —— 一致性判据是空转"
