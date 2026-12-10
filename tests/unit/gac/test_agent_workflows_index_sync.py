#!/usr/bin/env python3
"""agent-workflows INDEX.md 与 workflows/*.yaml 的双向同步判据 (hermetic)。

背景 (2026-12-10)：`INDEX.md` 头部写着「自动生成，共 25 个 workflows」，而
`workflows/` 下有 **26** 个文件 —— `scene-execution` 自 2026-09 起就没被收录，
计数也停在旧值。全仓 `git grep "Agent Workflows Index"` 只命中 INDEX.md 自己，
**根本没有生成器** —— 那条「自动生成」本身是失效声明，于是漂移无人拦。

判据两条：
  * 双向：每个 workflow 文件都在 INDEX 表格里，每条表格行都指向真实文件；
  * 计数：头部声明的「共 N 个」== 实际文件数。
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
INDEX = ROOT / ".omo" / "_truth" / "registry" / "agent-workflows" / "INDEX.md"
WORKFLOWS = INDEX.parent / "workflows"

ROW_RE = re.compile(r"^\| ([A-Za-z0-9_.-]+) \| workflows/([A-Za-z0-9_.-]+)\.yaml \|$")
COUNT_RE = re.compile(r"共 (\d+) 个 workflows")


def _file_stems(d: Path) -> set[str]:
    return {p.stem for p in sorted(d.glob("*.yaml"))}


def _index_rows(text: str) -> set[str]:
    return {m.group(1) for line in text.splitlines() if (m := ROW_RE.match(line.strip()))}


def test_real_index_matches_workflow_files() -> None:
    files = _file_stems(WORKFLOWS)
    listed = _index_rows(INDEX.read_text(encoding="utf-8"))
    assert files == listed, f"只在一边: 仅文件 {sorted(files - listed)} / 仅索引 {sorted(listed - files)}"


def test_declared_count_matches() -> None:
    text = INDEX.read_text(encoding="utf-8")
    declared = int(COUNT_RE.search(text).group(1))
    assert declared == len(_file_stems(WORKFLOWS))


def test_detector_is_not_a_no_op(tmp_path: Path) -> None:
    """合成违规自证: 造一个「文件在、索引无」的场景 ⇒ 判据必须点名。"""
    (tmp_path / "workflows").mkdir()
    (tmp_path / "workflows" / "ghost-workflow.yaml").write_text("id: ghost\n", encoding="utf-8")
    (tmp_path / "INDEX.md").write_text(
        "# Agent Workflows Index\n\n> 共 0 个 workflows\n\n"
        "| 名称 | 路径 |\n|------|------|\n",
        encoding="utf-8",
    )
    files = _file_stems(tmp_path / "workflows")
    listed = _index_rows((tmp_path / "INDEX.md").read_text(encoding="utf-8"))
    assert files - listed == {"ghost-workflow"}
    declared = int(COUNT_RE.search((tmp_path / "INDEX.md").read_text(encoding="utf-8")).group(1))
    assert declared != len(files)
