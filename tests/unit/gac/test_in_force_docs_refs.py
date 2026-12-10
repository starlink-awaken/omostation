#!/usr/bin/env python3
"""在册文档里的 `docs/<path>` 引用必须可解析 (hermetic)。

与 `test_registry_relative_refs.py` 互补: 那条管 `../N` 形式的相对引用
(registry + scene-cards), 本条管**根相对**的 `docs/...` 引用 —— 这类引用在
归档面上失效是常态（归档时路径就烂了），所以只覆盖**在册面**：

- `.omo/tasks/active/**`、`.omo/tasks/blocked/**` —— 在册任务
- `.omo/_truth/goals/**` —— 在册目标
- `docs/scene-cards/**` —— 在册场景卡

**不含 `.omo/_truth/registry/**`**：那里有两条「值里带死路径」的条目是按
`TRUTH-REGISTRY-DEAD-REFS-NO-GATE` 的「补注解」惯例保留的（`harness-policy.yaml`
的 `spec.template` 指向从未存在的 TEMPLATE.md；`root-test-debt.yaml` 的 `cause:`
把归档前的路径当**证据**写），把它们改成注释会丢字段/污染证据。registry 的
`../N` 引用由上一条判据管。

背景 (2026-12-11)：`.omo/_truth/goals/current.yaml` 与
`.omo/tasks/active/kos-q-growth-rolling.yaml`（4 处）引用
`docs/KOS-QUARTERLY-GROWTH.md`，而该文档已归位到 `docs/business/` —— 一条
**活跃目标 + 它挂的活跃任务**同时指着旧路径，而没有任何判据覆盖根相对的
`docs/` 引用（`../N` 那条结构上看不见它）。
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCANNED_DIRS = (
    ROOT / ".omo" / "tasks" / "active",
    ROOT / ".omo" / "tasks" / "blocked",
    ROOT / ".omo" / "_truth" / "goals",
    ROOT / "docs" / "scene-cards",
)

DOC_REF_RE = re.compile(r"(?<![\w/.-])(docs/[A-Za-z0-9_./-]+\.(?:md|yaml|yml|json))")


def _dead_refs(f: Path, base: Path = ROOT) -> list[str]:
    """`docs/...` 一律按仓根解析（不是按引用文件所在目录）。"""
    out: list[str] = []
    for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip().startswith("#"):
            continue
        for m in DOC_REF_RE.finditer(line):
            if not (base / m.group(1)).exists():
                out.append(m.group(1))
    return out


def _scan(root: Path) -> tuple[int, list[str]]:
    checked = 0
    problems: list[str] = []
    for f in sorted(root.rglob("*.yaml")):
        checked += 1
        dead = _dead_refs(f)
        if dead:
            problems.append(f"{f.relative_to(ROOT)} 里失效的 docs 引用: {dead}")
    return checked, problems


def test_in_force_docs_refs_resolve() -> None:
    total = 0
    for d in SCANNED_DIRS:
        assert d.is_dir(), d
        checked, problems = _scan(d)
        total += checked
        assert problems == [], "\n".join(problems)
    # 防判据空转: 四面合计要真扫到东西（实测 active 1 + blocked 3 + goals 4 + scene-cards 70）
    assert total > 50, f"四面合计只扫到 {total} 件, 判据等于没跑"


def test_detector_is_not_a_no_op(tmp_path: Path) -> None:
    """合成违规自证: 造一个解析不到的 docs 引用 ⇒ 判据必须点名。"""
    f = tmp_path / "goal.yaml"
    f.write_text("source_ref: docs/no/such-doc.md\n", encoding="utf-8")
    assert _dead_refs(f) == ["docs/no/such-doc.md"]


def test_resolvable_docs_ref_is_not_flagged(tmp_path: Path) -> None:
    """`docs/...` 按仓根解析 —— 夹具自己当那次「仓根」。"""
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "real.md").write_text("# r\n", encoding="utf-8")
    f = tmp_path / "goal.yaml"
    f.write_text("source_ref: docs/real.md\n", encoding="utf-8")
    assert _dead_refs(f, base=tmp_path) == []
