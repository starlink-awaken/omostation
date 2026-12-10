"""根仓判据 CI 可见性不变量 —— 每个 `tests/unit/**/test_*.py` 都必须在 CI 上真的被跑 (BET-Y2Q4-T10-381).

背景：根仓 `tests/unit/**` **不会自动进 CI** —— 它只通过 workflow 里的**逐文件白名单**
或**目录级批量调用**被跑到（2026-12-10 实测：白名单逐文件点名 288 条 `tests/unit/`，
另有 `pytest tests/unit -q` 的目录级批量步，后者 `continue-on-error`）。于是
「判据存在于仓库」与「判据在 CI 上被跑」是两件事。

T10-379 交付的自证判据只钉了 13 个硬编码路径 —— 往 `tests/unit/` 新增一个判据而忘了接线，
没有任何东西会红。本文件把这件事变成**动态不变量**：

  * 执行面：扫描 `.github/workflows/*.yml` 里所有**可执行**的 pytest 调用，取出它们的
    目标路径（文件 / 目录 / glob），要求 `tests/unit/**/test_*.py` 的**每一个**都被某个
    目标覆盖。目标集合从 workflow 文本实时读出 ⇒ 新增判据无需改本文件。
  * 触发面：`governance-check.yml` 的 `on.pull_request.paths` 与 `on.push.paths` 必须有
    一条 glob 覆盖 `tests/unit/`（否则「只改根仓判据的 PR 根本不触发这个 workflow」，
    执行面接得再全也是空转）。

判据口径说明（避免假绿）：
  * 只查「文本里出现」不够 —— workflow 的注释里也能提到路径；因此这里查的是**可执行行**：
    匹配必须出现在注释之外，且调用与目标必须在同一行。
  * 目标可以是一个目录（pytest 递归收集其下全部 `test_*.py`），也可以是 glob。
  * 本文件把自己也列入被覆盖集合 ⇒ 谁把覆盖它的调用删掉，本文件同样变红。

变异验证：从任一 workflow 里删掉覆盖 `tests/unit/` 的 pytest 调用 ⇒ 本文件红；
从 `on.pull_request.paths` 里删掉 `tests/unit/**` ⇒ 本文件红；复原 ⇒ 绿。
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WORKFLOW_DIR = ROOT / ".github" / "workflows"
TESTS_ROOT = ROOT / "tests" / "unit"
TARGET_WORKFLOW = "governance-check.yml"
SELF = "tests/unit/gac/test_root_judges_ci_visible.py"

# `python3 -m pytest` / `python -m pytest`；目标必须与调用同行（跨行的写法另行处理，
# 本仓跨行写法只用于 tests/*.py，不覆盖根仓判据面）。
PYTEST_RE = re.compile(r"\bpython3?\s+-m\s+pytest\b([^\n]*)")
# 注释行（整行注释）不构成执行面。
COMMENT_RE = re.compile(r"^\s*#")
# `on:` 块下的 paths 条目行。
PATHS_ITEM_RE = re.compile(r"^\s+-\s+(\S.*)$")


def _glob_to_regex(pattern: str) -> re.Pattern[str]:
    """GitHub 风格路径 glob → 正则：`**` 跨任意多段，`*` 不跨 `/`。"""
    escaped = re.escape(pattern)
    escaped = escaped.replace(r"\*\*", "\x00")
    escaped = escaped.replace(r"\*", "[^/]*")
    escaped = escaped.replace("\x00", ".*")
    return re.compile(rf"(?s:{escaped})")


def _glob_matches(pattern: str, path: str) -> bool:
    return _glob_to_regex(pattern).fullmatch(path) is not None


def _target_covers(target: str, file_rel: str) -> bool:
    """一个 pytest 目标是否覆盖某个判据文件。

    * 精确命中；
    * glob 命中（`tests/unit/**/test_*.py` 这类）；
    * 目录目标：目标是该文件的祖先目录，或其任一祖先目录命中该 glob
      （pytest 传目录会递归收集其下全部 `test_*.py`）。
    """
    if target == file_rel:
        return True
    if _glob_matches(target, file_rel):
        return True
    if target.endswith(".py"):
        return False
    if file_rel.startswith(target.rstrip("/") + "/"):
        return True
    parts = file_rel.split("/")
    return any(_glob_matches(target, "/".join(parts[:i])) for i in range(1, len(parts)))


def _pytest_targets(text: str) -> list[str]:
    """取出 workflow 文本里所有可执行 pytest 调用的目标路径。"""
    targets: list[str] = []
    for line in text.splitlines():
        if COMMENT_RE.match(line):
            continue
        for match in PYTEST_RE.finditer(line):
            prefix = line[: match.start()]
            if "#" in prefix:  # 调用出现在行尾注释里 ⇒ 不是执行面
                continue
            tail = match.group(1)
            for token in tail.split():
                if token.startswith("-"):
                    continue
                targets.append(token.strip("\"'"))
                break
    return targets


def _collect_workflow_targets() -> list[tuple[str, str]]:
    """返回 (workflow 名, pytest 目标) 列表，覆盖全部 workflow。"""
    collected: list[tuple[str, str]] = []
    for workflow in sorted(WORKFLOW_DIR.glob("*.yml")):
        for target in _pytest_targets(workflow.read_text(encoding="utf-8")):
            collected.append((workflow.name, target))
    return collected


def _root_judges() -> list[str]:
    """列出全部根仓判据（相对仓根的 POSIX 路径）。"""
    return sorted(
        path.relative_to(ROOT).as_posix()
        for path in TESTS_ROOT.rglob("test_*.py")
        if path.is_file()
    )


def _trigger_paths(workflow: Path) -> dict[str, set[str]]:
    """解析 workflow 的 `on:` 块，返回 {push|pull_request: paths 集合}。

    `on:` 在 YAML 1.1 里会被 safe_load 读成布尔 True，所以这里用文本级解析，
    与 `bin/gac/check-ci-surfaces.py` 的触发解析同源。
    """
    result: dict[str, set[str]] = {}
    lines = workflow.read_text(encoding="utf-8").splitlines()
    try:
        start = next(i for i, line in enumerate(lines) if line.rstrip() == "on:")
    except StopIteration:
        return result
    section: str | None = None
    collecting = False
    for line in lines[start + 1 :]:
        if line and not line[0].isspace():
            break  # 出了 `on:` 块
        if not line.strip() or COMMENT_RE.match(line):
            continue
        if line.startswith("  ") and not line.startswith("    "):
            section = line.strip().rstrip(":")
            collecting = False
            if section in ("push", "pull_request"):
                result.setdefault(section, set())
            continue
        if section in ("push", "pull_request") and line.strip() == "paths:":
            collecting = True
            continue
        if collecting:
            item = PATHS_ITEM_RE.match(line)
            if item:
                result[section].add(item.group(1).strip().strip("\"'"))
                continue
            if line.startswith("    ") and not line.startswith("      "):
                collecting = False
    return result


def _event_key_counts(workflow: Path) -> dict[str, int]:
    """统计 `on:` 块内每个事件键（缩进 2）出现次数。"""
    lines = workflow.read_text(encoding="utf-8").splitlines()
    try:
        start = next(i for i, line in enumerate(lines) if line.rstrip() == "on:")
    except StopIteration:
        return {}
    counts: dict[str, int] = {}
    for line in lines[start + 1 :]:
        if line and not line[0].isspace():
            break
        if line.startswith("  ") and not line.startswith("    ") and line.strip().endswith(":"):
            key = line.strip().rstrip(":")
            counts[key] = counts.get(key, 0) + 1
    return counts


def test_every_root_judge_is_executed_by_some_ci_workflow() -> None:
    judges = _root_judges()
    assert judges, f"未找到任何根仓判据: {TESTS_ROOT}"

    targets = _collect_workflow_targets()
    assert targets, "未在任何 workflow 里解析到 pytest 调用目标"

    uncovered = [
        judge
        for judge in judges
        if not any(_target_covers(target, judge) for _, target in targets)
    ]
    assert not uncovered, (
        f"{len(uncovered)}/{len(judges)} 个根仓判据不在任何 CI workflow 的 pytest 调用里 —— "
        "「存在于仓库」不等于「在 CI 上被跑」: " + ", ".join(uncovered[:20])
    )


def test_this_judge_is_itself_executed_by_some_ci_workflow() -> None:
    targets = _collect_workflow_targets()
    covering = [
        f"{name}: {target}"
        for name, target in targets
        if _target_covers(target, SELF)
    ]
    assert covering, (
        f"本判据自身 ({SELF}) 不在任何 CI workflow 的 pytest 调用里 —— "
        "删掉覆盖它的调用 ⇒ 本条静默失效"
    )


def test_governance_workflow_triggers_on_root_judge_changes() -> None:
    workflow = WORKFLOW_DIR / TARGET_WORKFLOW
    assert workflow.is_file(), f"CI workflow 不存在: {workflow}"

    paths = _trigger_paths(workflow)
    for event in ("pull_request", "push"):
        entries = paths.get(event)
        assert entries, f"{TARGET_WORKFLOW} 的 on.{event} 没有 paths 过滤"
        covering = [
            entry
            for entry in entries
            if _glob_matches(entry, SELF) or _glob_matches(entry, "tests/unit/gac/x.py")
        ]
        assert covering, (
            f"{TARGET_WORKFLOW} 的 on.{event}.paths 不覆盖 tests/unit/** —— "
            "只改根仓判据的 PR 不会触发这个 workflow，执行面形同虚设: "
            f"现有条目={sorted(entries)}"
        )


def test_governance_workflow_on_block_has_no_duplicate_event_keys() -> None:
    """`on:` 块里每个事件键只能出现一次。

    YAML 里重复的 `push:` 键不会报错 —— 后一个静默覆盖前一个，`on:` 块因此
    少了一半触发面而没有任何工具报红。覆盖判据只看「`pull_request.paths` 里有
    `tests/unit/**`」，重复键造成的结构损坏在它眼里是绿的。
    """
    workflow = WORKFLOW_DIR / TARGET_WORKFLOW
    assert workflow.is_file(), f"CI workflow 不存在: {workflow}"

    counts = _event_key_counts(workflow)
    duplicated = {key: n for key, n in counts.items() if n > 1}
    assert not duplicated, (
        f"{TARGET_WORKFLOW} 的 on: 块里事件键重复 {duplicated} —— "
        "重复键会让前一个被静默覆盖，触发面少一半却无人报红"
    )
    for event in ("push", "pull_request"):
        assert counts.get(event) == 1, (
            f"{TARGET_WORKFLOW} 的 on: 块里 {event} 出现 {counts.get(event)} 次，"
            f"应为 1 次: {counts}"
        )
