#!/usr/bin/env python3
"""在册结构化文档里的相对路径引用必须可解析 (hermetic)。

管辖两面（都是「结构化在册文档 + related: 指针列表」这一形状）：

- `.omo/_truth/registry/**` —— SSOT registry
- `docs/scene-cards/**` —— 场景卡（`.omo/standards/scene-card-lifecycle.yaml` 管辖）

背景 (2026-12-10)：`runtime-projections.yaml` 的 `related:` 写
`../decisions/0129-...md` —— 从 `.omo/_truth/registry/` 解析到不存在的
`.omo/_truth/decisions/`，真身是 `.omo/_knowledge/decisions/`。同批
`x3-delivery-soft-gate.yaml` 的 `related:` 指向一份全仓已不存在的计划文档；
`docs/scene-cards/agora-bos-gateway.yaml` 的 `related:` 写 `../ARCHITECTURE.md`
（解析到不存在的 `docs/ARCHITECTURE.md`，真身在仓根）。三处都是「指针写错/失效」。

**不在管辖内**：归档的任务/债条目（`.omo/tasks/archived/**`、
`.omo/debt/items/**`）里的相对路径随归档失效是常态；`docs/plans/**` 的计划
正文里可能出现「待生成」的输入路径（如 `governance-history.jsonl`），那是命令
不是指针。失效的指针若仍有记录价值，按本仓惯例**降为注释**（注释里写明
「死引用 + 日期 + 原路径」），不要留在列表项里 —— 注释行因此不命中。
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCANNED_DIRS = (
    ROOT / ".omo" / "_truth" / "registry",
    ROOT / "docs" / "scene-cards",
)

# 尾边界 `(?![A-Za-z0-9_-])` 是承重的：写成 `\.(?:...|json|...)` 时
# `governance-history.jsonl` 会被截成 `...json`（`l` 留在匹配外），
# 于是「文件存在」被读成「指针失效」—— 判据自己制造误报。见
# `test_extension_prefix_is_not_truncated`。
# 字符类含 `+` 等是承重的: 少写 `+` 时 `5+3+1-full-audit-…md` 这类常见文件名
# **整条匹配不上**, 判据对它们永久失明 (2026-12-11 在姊妹判据上实测复现:
# 改回失效路径仍绿)。当前在册面恰好没有含 `+` 的 ../ 引用, 属防复发。
REL_REF_RE = re.compile(
    r"(?:\.\./){1,4}[A-Za-z0-9_./+@#~,-]+\.(?:md|yaml|yml|json|py|sh|toml|txt)"
    r"(?![A-Za-z0-9_+-])"
)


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


def _scan(root: Path) -> tuple[int, list[str]]:
    checked = 0
    problems: list[str] = []
    for f in sorted(root.rglob("*.yaml")):
        checked += 1
        dead = _dead_refs(f, f.read_text(encoding="utf-8", errors="replace"))
        if dead:
            problems.append(f"{f.relative_to(ROOT)} 里失效的相对引用: {dead}")
    return checked, problems


def test_in_force_structured_docs_have_no_dead_relative_refs() -> None:
    for d in SCANNED_DIRS:
        assert d.is_dir(), d
        checked, problems = _scan(d)
        assert problems == [], "\n".join(problems)
        # 防判据空转：两面都得真扫到东西
        assert checked > 20, f"{d.relative_to(ROOT)} 只扫到 {checked} 件, 判据等于没跑"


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


def test_extension_prefix_is_not_truncated(tmp_path: Path) -> None:
    """.json 不得截断 .jsonl —— 这是判据自身的误报面, 单独钉住。

    没有尾边界时 `governance-history.jsonl` 被读成 `...json`, 而该路径不存在
    ⇒ 判据对一份**存在**的文件报失效 (2026-12-10 实测 docs/plans/3y-bet-ledger*.yaml
    上误报 6 处)。
    """
    (tmp_path / "governance-history.jsonl").write_text("{}\n", encoding="utf-8")
    sub = tmp_path / "sub"
    sub.mkdir()
    f = sub / "reg.yaml"
    text = "related:\n  - ../governance-history.jsonl\n"
    f.write_text(text, encoding="utf-8")
    assert _dead_refs(f, text) == []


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
