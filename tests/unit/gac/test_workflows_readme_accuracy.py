""".github/workflows/README.md 的索引必须与磁盘和真实 trigger 一致。

背景（2026-12-11）：该 README 列了 **5 个已退役的 workflow** —— `pytest.yml` /
`ruff-check.yml`（ADR-0386 `d3ad2c772`、ADR-0388 `1f4f1877a`）、`workspace.yml`
（#4495 `2e2f77029`）、`gbrain-ci.yml` / `runtime-ci.yml`（ADR-0388）—— 文件删了、
声明没同步；另有几行 Trigger 与实况不符（`gac-gate.yml` 实为 push+PR+dispatch 却写
`push`；`cockpit-ui-ci.yml` 实为 push+PR 却写 `manual only / no-op`）。

README 自称「按类型收录**主要** workflow，不是全量索引」—— 所以判据只校验**它列出的
行**，不要求穷举目录。

判据只认四种可判的 trigger 说法（`PR` / `manual only` / `push` / `schedule`），
其余写法（`push (tags)`、`push + schedule (6h)`）按其中包含的关键词判。
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
README = ROOT / ".github" / "workflows" / "README.md"
WORKFLOWS = ROOT / ".github" / "workflows"

# 只审「Workflow | Trigger | Role」这种 ≥3 列的行 —— 「Other Workflows」表只有两列
# （第二列是自述名称，不是 trigger），拿它当 trigger 会把文件名里的 `-pr` 误读成 PR。
_ROW_RE = re.compile(r"\|\s*`([a-z0-9-]+\.yml)`\s*\|\s*([^|]+)\|[^|\n]+\|")
_EVENT_RE = {
    "push": re.compile(r"^\s{2}push:", re.MULTILINE),
    "pull_request": re.compile(r"^\s{2}pull_request:", re.MULTILINE),
    "schedule": re.compile(r"^\s{2}schedule:", re.MULTILINE),
    "workflow_dispatch": re.compile(r"^\s{2}workflow_dispatch:", re.MULTILINE),
}
# 行里明说「已归档 /  legacy / 退役」的，文件缺席是预期的。
_RETIRED = re.compile(r"archived|legacy|退役|已删", re.IGNORECASE)


def _triggers(text: str) -> set[str]:
    return {k for k, rx in _EVENT_RE.items() if rx.search(text)}


def _audit(readme: str) -> list[str]:
    """返回问题列表（空 = 索引与实况一致）。"""
    problems: list[str] = []
    for name, declared in _ROW_RE.findall(readme):
        declared = declared.strip()
        if not any(k in declared.lower() for k in ("push", "pr", "manual", "schedule")):
            continue  # 「自述名称」这类非 trigger 列，不判
        path = WORKFLOWS / name
        if not path.exists():
            if _RETIRED.search(declared):
                continue
            problems.append(f"README 列出了不存在的 workflow: {name}（声明 trigger={declared!r}）")
            continue
        on = _triggers(path.read_text(encoding="utf-8"))
        d = declared.lower()
        if "manual only" in d and not (on == {"workflow_dispatch"}):
            problems.append(f"{name}: 声明 manual only，实际 on={sorted(on)}")
        if "push" in d and "push" not in on:
            problems.append(f"{name}: 声明含 push，实际 on={sorted(on)}")
        if re.search(r"\bpr\b", d) and "pull_request" not in on:
            problems.append(f"{name}: 声明含 PR，实际 on={sorted(on)}")
        if "schedule" in d and "schedule" not in on:
            problems.append(f"{name}: 声明含 schedule，实际 on={sorted(on)}")
    return problems


def test_readme_workflow_index_matches_reality() -> None:
    assert README.is_file(), f"缺 {README}"
    problems = _audit(README.read_text(encoding="utf-8"))
    assert problems == [], "`.github/workflows/README.md` 与实况不一致:\n" + "\n".join(problems)


def test_audit_is_not_a_no_op() -> None:
    """合成违规自证：幽灵 workflow、trigger 写错，检测器都要点名。"""
    base = README.read_text(encoding="utf-8")
    assert _audit(base) == [], "基线本身就该是一致的"
    ghost = base + "\n| `ghost-workflow-xyz.yml` | push | 合成违规 |\n"
    assert any("ghost-workflow-xyz.yml" in p for p in _audit(ghost)), "探测不到幽灵行"
    wrong = base.replace(
        "| `config-check.yml` | push | Configuration check |",
        "| `config-check.yml` | push + PR | Configuration check |",
    )
    assert any("config-check.yml" in p for p in _audit(wrong)), "探测不到 trigger 写错"
