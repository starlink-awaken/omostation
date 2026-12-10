#!/usr/bin/env python3
"""在册 registry 里的相对路径引用必须可解析 (hermetic)。

背景 (2026-12-10)：`.omo/_truth/registry/runtime-projections.yaml` 的 `related:`
写 `../decisions/0129-...md` —— 从 `.omo/_truth/registry/` 解析到 `.omo/_truth/decisions/`
（不存在），真身是 `.omo/_knowledge/decisions/`。同批 `x3-delivery-soft-gate.yaml`
的 `related:` 指向一份全仓已不存在的计划文档。两处都是「指针写错/失效」。

范围**只限在册 registry**（`.omo/_truth/registry/**`）：归档的任务/债条目
（`.omo/tasks/archived/**`、`.omo/debt/items/**`）里的相对路径随归档失效是常态，
不在这条判据的管辖内。失效的指针若仍有记录价值，按本仓惯例**降为注释**
（注释里写明「死引用 + 日期 + 原路径」），不要留在列表项里。
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
REG_DIR = ROOT / ".omo" / "_truth" / "registry"

REL_REF_RE = re.compile(r"(?:\.\./){1,4}[A-Za-z0-9_./-]+\.(?:md|yaml|yml|json|py|sh|toml|txt)")


def _dead_refs(index_file: Path, text: str) -> list[str]:
    """失效的相对引用。注释行不算引用 —— 失效指针按本仓惯例降为注释正是为了
    保留记录而不被这条判据命中（见 x3-delivery-soft-gate.yaml 的「死引用」注）。"""
    out: list[str] = []
    for line in text.splitlines():
        if line.strip().startswith("#"):
            continue
        for m in REL_REF_RE.finditer(line):
            if not (index_file.parent / m.group(0)).resolve().exists():
                out.append(m.group(0))
    return out


def test_live_registries_have_no_dead_relative_refs() -> None:
    assert REG_DIR.is_dir(), REG_DIR
    checked = 0
    for f in sorted(REG_DIR.rglob("*.yaml")):
        checked += 1
        dead = _dead_refs(f, f.read_text(encoding="utf-8", errors="replace"))
        assert dead == [], f"{f.relative_to(ROOT)} 里失效的相对引用: {dead}"
    assert checked > 20, f"只扫到 {checked} 个 registry, 判据等于没跑"


def test_detector_is_not_a_no_op(tmp_path: Path) -> None:
    """合成违规自证: 造一个解析不到的相对引用 ⇒ 判据必须点名。"""
    f = tmp_path / "reg.yaml"
    f.write_text("related:\n  - ../nowhere/missing.md\n", encoding="utf-8")
    assert _dead_refs(f, f.read_text(encoding="utf-8")) == ["../nowhere/missing.md"]


def test_resolvable_relative_ref_is_not_flagged(tmp_path: Path) -> None:
    (tmp_path / "target.md").write_text("# t\n", encoding="utf-8")
    sub = tmp_path / "sub"
    sub.mkdir()
    f = sub / "reg.yaml"
    f.write_text("related:\n  - ../target.md\n", encoding="utf-8")
    assert _dead_refs(f, f.read_text(encoding="utf-8")) == []


def test_dead_ref_annotated_as_comment_is_not_flagged(tmp_path: Path) -> None:
    """失效指针降为注释（本仓惯例）⇒ 不命中；但列表里再写回就会命中。"""
    sub = tmp_path / "sub"
    sub.mkdir()
    f = sub / "reg.yaml"
    commented = (
        "related:\n"
        "  - ../still-there.md\n"
        "# [死引用 2026-12-10] 原列表项 ../gone/missing.md 已不存在\n"
    )
    (tmp_path / "still-there.md").write_text("# s\n", encoding="utf-8")
    assert _dead_refs(f, commented) == []
    listed = "related:\n  - ../still-there.md\n  - ../gone/missing.md\n"
    assert _dead_refs(f, listed) == ["../gone/missing.md"]
