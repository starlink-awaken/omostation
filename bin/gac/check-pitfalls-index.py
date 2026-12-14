#!/usr/bin/env python3
"""AGENTS.md §7 索引条首短语的字面可命中门禁 (CR-X2-PITFALLS-INDEX-INTEGRITY).

判一个方向: 索引里每个「…」短语必须能在 docs/pitfalls.md 逐字命中.
命中不了的短语 = agent 按它 rg 零结果, 会据此下「条目不存在」的错误结论.
反方向 (正文条目未被索引登记) 不判 —— 正文 append-only, 索引有意只挑高频.

另判表格形状: §7 每张表的数据行单元格数必须与表头一致。GFM 规定「数据行单元格
多于表头时多出的部分被忽略」(spec 0.29-gfm §4.10), 所以多出的列不是多渲染一列,
而是**静默丢内容** —— 本仓实测 §7 最大簇曾把 7 个单元格挤出表头外 (10 vs 3),
高频咬人条目列整段不可见。形状判据立即阻断, 不受 ENFORCE_AFTER 限期约束: 它不是
收敛型债务, 而是当下的渲染缺陷。

warn 期恒 exit 0, ENFORCE_AFTER 之后由本脚本退出码转阻断 (不进 SOFT_CHECKS).
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from pathlib import Path

ENFORCE_AFTER = datetime.date(2026, 12, 12)
PHRASE_RE = re.compile("「([^」]+)」")
SECTION_START = "## 7."
SECTION_END = "## 8."
BODY_ENTRY_RE = re.compile(r"^- \*\*")


def resolve_workspace(arg: str | None) -> Path:
    if arg:
        return Path(arg).resolve()
    return Path(__file__).resolve().parents[2]


def _is_separator(line: str) -> bool:
    body = line.strip().strip("|")
    return bool(body) and set(body.replace("|", "").replace(" ", "")) <= set("-:")


def _split_cells(line: str) -> list[str]:
    """按未转义的 `|` 切单元格, 去掉首尾由行边界管道产生的空单元格.

    `\\|` 是 GFM 表格里代码跨度中字面管道的转义写法, 必须当作内容而不是分隔符 ——
    否则含管道的短语 (如 `A | tee || { fallback }`) 会把一行切成多列。
    """
    cells: list[str] = []
    cur: list[str] = []
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == "\\" and i + 1 < len(line) and line[i + 1] == "|":
            cur.append("\\|")
            i += 2
            continue
        if ch == "|":
            cells.append("".join(cur))
            cur = []
            i += 1
            continue
        cur.append(ch)
        i += 1
    cells.append("".join(cur))
    if cells and cells[0].strip() == "":
        cells = cells[1:]
    if cells and cells[-1].strip() == "":
        cells = cells[:-1]
    return cells


def _section_table_groups(lines: list[str]) -> list[list[tuple[int, str]]]:
    """§7 内的表, 按「非表行」切段, 返回 [(行号, 原文)] 分组 (分隔行除外)."""
    start = next((i for i, l in enumerate(lines) if l.startswith(SECTION_START)), None)
    if start is None:
        return []
    end = next(
        (i for i in range(start + 1, len(lines)) if lines[i].startswith(SECTION_END)),
        len(lines),
    )
    groups: list[list[tuple[int, str]]] = []
    current: list[tuple[int, str]] = []
    for idx in range(start, end):
        line = lines[idx]
        if not line.strip().startswith("|"):
            if current:
                groups.append(current)
                current = []
            continue
        if _is_separator(line):
            continue
        current.append((idx, line))
    if current:
        groups.append(current)
    return groups


def extract_index_phrases(agents_text: str) -> list[dict]:
    """§7 表行里的「…」短语, 带行号. 只扫表行, 正文散文里的引号不算登记."""
    out = []
    for group in _section_table_groups(agents_text.splitlines()):
        for idx, line in group:
            for m in PHRASE_RE.finditer(line):
                out.append({"line": idx + 1, "phrase": m.group(1)})
    return out


def count_body_entries(body_text: str) -> int:
    return sum(1 for l in body_text.splitlines() if BODY_ENTRY_RE.match(l))


def check(workspace: Path) -> dict:
    agents_path = workspace / "AGENTS.md"
    body_path = workspace / "docs" / "pitfalls.md"
    result = {
        "ok": False,
        "total": 0,
        "dead": 0,
        "hittable": 0,
        "dead_list": [],
        "body_entries": 0,
        "tables": [],
        "ragged": [],
        "error": None,
    }
    missing = [str(p.relative_to(workspace)) for p in (agents_path, body_path) if not p.is_file()]
    if missing:
        result["error"] = "missing_required_files:" + ",".join(missing)
        return result
    agents_text = agents_path.read_text(encoding="utf-8", errors="replace")
    body_text = body_path.read_text(encoding="utf-8", errors="replace")
    phrases = extract_index_phrases(agents_text)
    if not phrases:
        result["error"] = "index_section_not_found: AGENTS.md §7 无表行短语 (仪器没跑, 不是零死链)"
        return result
    tables: list[dict] = []
    ragged: list[dict] = []
    for group in _section_table_groups(agents_text.splitlines()):
        if not group:
            continue
        header_cells = len(_split_cells(group[0][1]))
        tables.append({"header_cells": header_cells, "rows": len(group) - 1})
        for idx, line in group[1:]:
            cells = len(_split_cells(line))
            if cells != header_cells:
                ragged.append({"line": idx + 1, "cells": cells, "expected": header_cells})
    dead = [p for p in phrases if p["phrase"] not in body_text]
    result.update(
        total=len(phrases),
        dead=len(dead),
        hittable=len(phrases) - len(dead),
        dead_list=dead,
        body_entries=count_body_entries(body_text),
        tables=tables,
        ragged=ragged,
    )
    result["ok"] = not dead and not ragged
    return result


def should_block(
    result: dict,
    today: datetime.date,
    strict: bool,
    enforce_after: datetime.date | None = None,
) -> bool:
    if result["error"]:
        return True
    # 形状缺陷立即阻断: 多出的单元格被 GFM 静默丢弃, 不是收敛型债务 (见模块 docstring)。
    if result["ragged"]:
        return True
    if strict:
        return result["dead"] > 0
    # `enforce_after` 显式传入时以它为准 —— 否则 `--enforce-after` 只是个
    # 「解析了、打印了、却不参与判定」的空操作 flag (2026-12-09 实证)。
    return result["dead"] > 0 and today >= (enforce_after or ENFORCE_AFTER)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--workspace", help="仓根 (默认按 __file__ 上溯)")
    ap.add_argument("--json", action="store_true", dest="as_json")
    ap.add_argument("--strict", action="store_true", help="不等限期, 立即按死链数判红")
    ap.add_argument("--enforce-after", default=str(ENFORCE_AFTER))
    args = ap.parse_args(argv)

    workspace = resolve_workspace(args.workspace)
    result = check(workspace)
    today = datetime.datetime.now(datetime.timezone.utc).date()
    enforce_after = datetime.date.fromisoformat(args.enforce_after)
    blocking = should_block(result, today, args.strict, enforce_after=enforce_after)

    if args.as_json:
        payload = dict(result)
        payload.update(
            checked_at=today.isoformat(),
            enforce_after=args.enforce_after,
            blocking=blocking,
        )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        if result["error"]:
            print(f"[FAIL] {result['error']}")
        else:
            print(
                f"[{'OK' if result['ok'] else 'WARN'}] §7 登记短语={result['total']} "
                f"字面可命中={result['hittable']} 不可命中={result['dead']} "
                f"(正文条目={result['body_entries']})"
            )
            for item in result["dead_list"]:
                print(f"  DEAD L{item['line']}: {item['phrase']}")
            for item in result["ragged"]:
                print(
                    f"  RAGGED L{item['line']}: cells={item['cells']} "
                    f"expected={item['expected']} (多出部分会被 GFM 静默丢弃)"
                )
            print(
                f"enforce_after={args.enforce_after} blocking={blocking}"
                f"{' (warn 期: 不阻断)' if result['dead'] and not result['ragged'] and not blocking else ''}"
            )
    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main())
