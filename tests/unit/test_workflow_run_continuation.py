"""判据: `.github/workflows/*` 的 `run:` 块里, 续行 (`\`) 中间不得夹注释/空行,
也不得出现「少了 `\` 的续行碎片」—— 两者都会让 bash 把白名单行当命令执行。

为什么单独立一条判据 (2026-12-16, PR #6234 实测):
  往 `governance-check.yml` 的 pytest 白名单里插了 3 行注释, 注释**夹在 `\` 续行
  中间**。bash 先删 `\`+换行再 tokenize, 于是

      ... ../../tests/unit/gac/test_orca_r0_verify_fields.py \

  与下一行 `# 2026-12-16: ...` 被拼成**一行**, 注释吞掉行尾, 后果两个:
    ① 五个新文件根本没进 pytest 命令 —— 日志里 `4241 passed` 就是**没有它们**的读数;
    ② 紧接着的第一行白名单 `../../tests/unit/test_script_registry_input_flags.py`
       被当成命令执行 ⇒ `Permission denied` ⇒ `FAILED=1`。
  而 pytest 块本身 0 failed ⇒ 报出来是「pytest 全绿但 job 红」, 极易被误读成
  「白名单文件与全量块不合」而去做无谓的逐条定性。

为什么现有的尺都看不见:
  - shellcheck 不报这类 (实测只报无关的 SC2034);
  - actionlint 的 shellcheck 集成在本仓因 OS pipe buffer 死锁被关掉
    (governance-check.yml 的 actionlint job 注释, 上游 rhysd/actionlint#712/#702/#717)。

两条判据分开, 因为它们**不共享失效模式**: A 抓「多了个注释/空行」, B 抓「少了个 `\`」。
只做 A 时, 漏 `\` 的写法照样能过 (合成样本 `missing-backslash` 实测: A 空, B 命中)。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "bin" / "lib"))

import repo_root  # noqa: E402

CHECKOUT = Path(repo_root.code_root())
WORKFLOWS = CHECKOUT / ".github" / "workflows"

BLOCK_STYLES = ("|", ">", "|-", ">-", "|+", ">+")


def _run_blocks(text: str):
    """所有 `run:` 块标量节点 (含 GitHub 表达式, 不做插值)。"""
    doc = yaml.compose(text)
    found = []

    def walk(node) -> None:
        if isinstance(node, yaml.MappingNode):
            for key, value in node.value:
                if (
                    isinstance(key, yaml.ScalarNode)
                    and key.value == "run"
                    and isinstance(value, yaml.ScalarNode)
                    and value.style in BLOCK_STYLES
                ):
                    found.append(value)
                walk(value)
        elif isinstance(node, yaml.SequenceNode):
            for item in node.value:
                walk(item)

    walk(doc)
    return found


def _trim_trailing_blanks(lines: list[str]) -> list[str]:
    while lines and lines[-1].strip() == "":
        lines.pop()
    return lines


def violations_inside_continuation(block_value: str) -> list[tuple[int, str, str]]:
    """判据 A: 上一物理行以 `\` 结尾时, 本行不得是注释或空行。

    此时本行会被拼到上一行尾巴上; 空行 ⇒ 续行到此中断 (后续行被拆成独立命令),
    注释 ⇒ 注释吞掉拼出来的整行尾部 (后续白名单行既进不了命令, 又会另起一行被
    当成命令执行)。
    """
    lines = block_value.split("\n")
    out = []
    for index, line in enumerate(lines):
        if index == 0 or not lines[index - 1].endswith("\\"):
            continue
        stripped = line.strip()
        if stripped == "":
            out.append((index + 1, "blank line inside continuation", line))
        elif stripped.startswith("#"):
            out.append((index + 1, "comment inside continuation", line))
    return out


def violations_bare_continuation_fragment(
    block_value: str, root: Path = CHECKOUT
) -> list[tuple[int, str]]:
    """判据 B: 块中间不得有「裸的、指向真实文件的路径行」且不带 `\`。

    这是漏写 `\` 的形状: 上一行续行到此中断, 本行被 bash 当成一条新命令执行。
    末行豁免 (块的最后一条命令本来就该是独立命令, 实测 `harness-ci.yml` 的
    `.githooks/pre-edit-architecture.sh` 就是这种); 带参数的命令不算 (实测
    `repo-health-daily.yml` 的 `bin/ssot/audit-repo-health.sh --json ...`)。
    """
    lines = _trim_trailing_blanks(block_value.split("\n"))
    cwd = root
    out = []
    for index, line in enumerate(lines):
        stripped = line.strip()
        cd = re.match(r"^cd\s+(\S+)$", stripped)
        if cd:
            target = cd.group(1)
            cwd = Path(target) if target.startswith("/") else (cwd / target)
            continue
        if index == len(lines) - 1 or stripped.endswith("\\"):
            continue
        if " " in stripped or "\t" in stripped or "/" not in stripped:
            continue
        try:
            if (cwd / stripped).exists():
                out.append((index + 1, stripped))
        except OSError:
            continue
    return out


def _workflow_files() -> list[Path]:
    return sorted(p for p in WORKFLOWS.glob("*.y*ml") if p.is_file())


def test_workflow_files_exist() -> None:
    assert _workflow_files(), f"扫不到任何 workflow: {WORKFLOWS}"


def test_no_comment_or_blank_line_inside_backslash_continuation() -> None:
    hits: list[str] = []
    for path in _workflow_files():
        for block in _run_blocks(path.read_text(encoding="utf-8")):
            for line_no, kind, line in violations_inside_continuation(block.value):
                hits.append(f"{path.name}: block@{block.start_mark.line + 1} line {line_no}: {kind}: {line.strip()!r}")
    assert not hits, "续行中间夹了注释/空行 —— bash 会把后续行拆成独立命令:\n" + "\n".join(hits)


def test_no_bare_continuation_fragment_line() -> None:
    hits: list[str] = []
    for path in _workflow_files():
        for block in _run_blocks(path.read_text(encoding="utf-8")):
            for line_no, token in violations_bare_continuation_fragment(block.value):
                hits.append(f"{path.name}: block@{block.start_mark.line + 1} line {line_no}: {token}")
    assert not hits, "裸路径行会被 bash 当成命令执行 (漏了 `\\`):\n" + "\n".join(hits)


# --- 自证: 检测器必须真命中, 否则「绿」可能只是没命中 -------------------------

_COMMENT_SAMPLE = """\
jobs:
  x:
    steps:
      - name: t
        run: |
          cd projects/omo
          uv run --with pytest-timeout pytest \\
            ../../tests/unit/gac/test_orca_r0_verify_fields.py \\
            # 2026-12-16: comment
            ../../tests/unit/test_script_registry_input_flags.py \\
            -q || FAILED=1
"""

_MISSING_BACKSLASH_SAMPLE = """\
jobs:
  x:
    steps:
      - name: t
        run: |
          uv run pytest \\
            tests/unit/test_script_registry_input_flags.py
            tests/unit/test_generate_docs_index_scope.py \\
            -q
"""

_CLEAN_SAMPLE = """\
jobs:
  x:
    steps:
      - name: t
        run: |
          # 注释写在命令之上, 不夹在续行中间
          uv run pytest \\
            tests/unit/test_script_registry_input_flags.py \\
            tests/unit/test_generate_docs_index_scope.py \\
            -q || FAILED=1
"""


def test_detector_fires_on_comment_inside_continuation() -> None:
    (block,) = _run_blocks(_COMMENT_SAMPLE)
    hits = violations_inside_continuation(block.value)
    assert len(hits) == 1, hits
    assert hits[0][1] == "comment inside continuation"


def test_detector_fires_on_missing_backslash_fragment() -> None:
    (block,) = _run_blocks(_MISSING_BACKSLASH_SAMPLE)
    assert violations_inside_continuation(block.value) == []
    hits = violations_bare_continuation_fragment(block.value)
    assert len(hits) == 1, hits
    assert hits[0][1] == "tests/unit/test_script_registry_input_flags.py"


def test_detector_is_silent_on_clean_block() -> None:
    (block,) = _run_blocks(_CLEAN_SAMPLE)
    assert violations_inside_continuation(block.value) == []
    assert violations_bare_continuation_fragment(block.value) == []


@pytest.mark.parametrize(
    "sample",
    [_COMMENT_SAMPLE, _MISSING_BACKSLASH_SAMPLE, _CLEAN_SAMPLE],
    ids=["comment", "missing-backslash", "clean"],
)
def test_samples_are_parseable_run_blocks(sample: str) -> None:
    assert len(_run_blocks(sample)) == 1
