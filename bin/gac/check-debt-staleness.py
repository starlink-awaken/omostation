#!/usr/bin/env python3
"""债务条目陈旧度信号: `affected_roots` 在 `last_reviewed_at` 之后被改过 ⇒ 可能陈旧。

## 为什么需要

2026-11 那一轮里, 债务文献**四次**落后于代码 (两条 A9 / zhixing-provenance /
launchd-plist), 每次都要人逐条读才发现。本信号把它机械化: 一条债务若在它**上次复审
之后**它所指向的文件被 commit 碰过, 那它描述的事情可能已经不成立了。

## 判据是信号, 不是判决

`affected_roots` 变了 **≠** 条目错了 (可能是无关改动)。所以本检查**默认
advisory (exit 0)**, 只点名 + 计数, 不阻断 —— 与 `check-runner-cost` 的
「未登记即阻塞」不同, 这里没有「必须」可言: 条目可以指向一个本就没再动的面。

## 读数诚实性

只统计**同时有** `affected_roots` 与 `last_reviewed_at` 的条目, 并在汇总行打出
分母 (`候选 N / identified M`) —— 没有 `affected_roots` 的条目不进判定也不假装被跳过。

## 第二个信号: 锚点回放 (anchor)

第一个信号是**文件级**的: 它只看「`affected_roots` 这个目录被 commit 碰过」,
实测 46 条 identified 里 32 条命中 —— 命中面宽到没有区分度, 读者无法据此排优先级。
本文件追加第二个**更精确**的信号: 把债条**引用的具体代码位置**回放到当前仓。

- **路径锚点** (`ref` 层): `evidence_refs` / `mitigation_refs` 里指向的文件是否还在
  (含子模块); 带行号的引用是否越界 (`dead_line`)。
- **代码片段** (`snippet` 层): 债条正文逐字引用的代码片段是否还在仓里 (含子模块)。

散文里**不带行号**的路径引用**不判定**: 实测它们大量是示例名 (`sgf-policy.yaml`)
或债条**本身的主题** (一条「脚本已死」的债条必然引用那个死脚本) ⇒ 判定即系统性假阳。
这类引用照样计入覆盖面读数 (显式披露被跳过的量), 但不产出死锚点。

片段消失 **≠** 债条失效 (也可能是重构改了写法) ⇒ 仍然只是信号, 不判决。

用法::

    python3 bin/gac/check-debt-staleness.py            # 人类可读
    python3 bin/gac/check-debt-staleness.py --json
    python3 bin/gac/check-debt-staleness.py --self-test
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ITEMS_DIR = ROOT / ".omo" / "debt" / "items"
TERMINAL = frozenset({"resolved", "closed", "wontfix"})


def _parse_ts(value: object) -> datetime.datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=datetime.timezone.utc)
    return parsed


def _git_available(root: Path) -> bool:
    """确认 root 是可读 git 工作区, 防止在无 .git 目录里把取证失败折叠成零改动."""
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return out.returncode == 0 and out.stdout.strip() == "true"


def _commits_since(root: Path, path: str, ts: datetime.datetime) -> int:
    """`path` 在 `ts` 之后的 commit 数。文件/目录都支持 (`git log -- <path>`)。

    返回**计数**而不是布尔: 二元命中在活跃期会全绿/全红 (实测 21/21 全命中),
    没有区分度; 有梯度才能让人先看最可能陈旧的。
    git 不可用 / 非 0 退出返回 -1 哨兵 (调用方据此标记 `git_ok=False`), 绝不伪装成 0。
    """
    try:
        out = subprocess.run(
            ["git", "log", f"--since=@{int(ts.timestamp())}", "--format=%h", "--", path],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return -1
    if out.returncode != 0:
        return -1
    return len(out.stdout.split())


# `asset` 在列表里: 仓内有 30 个 `<name>.py.asset` 的资产化文件 (如
# `bin/panorama/assets/host/panorama-collect-main.py.asset`)。缺了它, 正则会
# 把 `.py.asset` 截成 `.py` ⇒ 把**存在的文件**报成 dead_file (实测 1 例误报)。
ANCHOR_EXT = r"(?:py|sh|md|yaml|yml|json|toml|ini|cfg|txt|ts|js|tsx|jsx|html|css|sql|mk|rst|asset)"
ANCHOR_PATH_RE = re.compile(
    r"(?<![\w/.\-])"
    r"((?:\.{1,2}/)?(?:[A-Za-z0-9_][A-Za-z0-9_.\-]*/)*[A-Za-z0-9_][A-Za-z0-9_.\-]*\." + ANCHOR_EXT + r")"
    r"(?::(\d+)(?:\s*[-–]\s*(\d+))?)?"
)
SNIPPET_RE = re.compile(r"`([^`\n]{12,200})`")
FENCE_RE = re.compile(r"```[A-Za-z0-9]*\n(.*?)```", re.S)
PROSE_FIELDS = ("title", "description", "decision_needed")
REF_FIELDS = ("evidence_refs", "mitigation_refs")
# 叙述面: 债条/retro/报告/台账里的代码片段是**引用**, 不是实现。搜它们会让
# 「片段还在」自证为真 —— 片段本来就写在债条正文里。故从检索面排除。
#
# 检索面 = **实现面** (代码与配置), 不含文档与状态面:
# - `docs/` 整棵树: 文档里的代码块是引用, 不是实现 (实测 `gate_checks(strict=True)`
#   只在 `docs/isa/*.md` 里被引到, 源码侧并不存在)
# - `.omo/` 整棵树: 状态/证据面, 里面的 YAML 与散文同样是引用
NARRATIVE_PREFIXES = (
    "docs",
    ".omo",
)
# git grep -E 走 POSIX ERE: `\s` 不是合法写法, 空白类必须用 [[:space:]]
# 代码形状: 关键字开头 / 函数调用 / 赋值 / 比较
_CODE_SHAPE_RE = re.compile(
    r"(?:^|[\s(])(?:def|class|return|import|from|if|elif|else|for|while|with|try|except|finally"
    r"|raise|assert|lambda|yield|await|async)\s+[A-Za-z_(]"
    r"|[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*\([^()]*\)"
    r"|[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*\s*=(?!=)"
    r"|[A-Za-z_][A-Za-z0-9_.]*\s*(?:==|!=)\s*"
)
_PLACEHOLDER_RE = re.compile(r"<[^>]*>|\.\.\.")
_NUMERIC_ASSIGN_RE = re.compile(r"=\s*-?\d")

# --- 片段准入的排除规则 (每条都对应一类实测假阳) ---
# 文件引用: `bet-ledger.py:3461 sub.add_parser("lint")` 是**路径**, 不是代码
_FILE_REF_RE = re.compile(r"[\w./-]+\.(?:py|sh|md|ya?ml|json|toml|txt|js|ts|tsx)\b")
_GLOB_RE = re.compile(r"\*\*")
_URL_RE = re.compile(r"://")
_PIPE_RE = re.compile(r"\|")
# 行号引用形式: `:95 git_ok = _git_available(root)`
_LINE_REF_RE = re.compile(r"^:?\d+\s")
# 数据字面量赋值: `lifecycle_state="proposed"` / `tracking_ref_basis=upstream_main`
# —— 是**字段取值**不是代码, 逐字匹配无意义 (实测 6 个片段栽在这上面)
_DATA_LITERAL_RE = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_]*\s*=\s*"
    r"(?:\"[^\"]*\"|'[^']*'|[A-Za-z_][A-Za-z0-9_.]*|true|false|True|False|null|None|-?\d+)$"
)
# SCREAMING-KEBAB 是台账/债条 ID 词汇 (`OMO-DEBT-...`), 不是代码符号
_SCREAMING_KEBAB_RE = re.compile(r"^[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+$")
# 命令行示例: `grep -rn '...' bin/ lib/`
_SHELL_VERB_RE = re.compile(
    r"^(?:grep|sed|awk|git|cd|ls|cat|make|curl|bash|sh|npm|bun|uv|pytest|python3?"
    r"|echo|export|rg|find|xargs|head|tail)\b"
)
# 标识符 token (含 kebab-case 连写): `launchd-health-observation` 也是一个锚点
_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:-[A-Za-z0-9_]+)*")
_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_KEBAB_RE = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)+$")
# 通用词: 在任何仓里都搜得到, 搜不到才说明问题 ⇒ 不能当锚点
_GENERIC_TOKENS = frozenset(
    {
        "is_file",
        "is_dir",
        "exists",
        "resolve",
        "parents",
        "parent",
        "subprocess",
        "getattr",
        "setattr",
        "hasattr",
        "environ",
        "stdout",
        "stderr",
        "returncode",
        "check_output",
        "run_check",
    }
)
# 词边界: git grep -w 的 "word" = 字母数字 + 下划线 (连字符不是词字符)
_WORD_CHAR = r"[A-Za-z0-9_]"
# 原子序列匹配允许跳过的最大原子数 —— 只容忍 `get`/`frozenset` 这类包裹层
_MAX_ATOM_GAP = 2
# `git grep -n` 输出行: 路径不含冒号, 行号是数字, 之后全是内容 (内容可含冒号)
_GREP_LINE_RE = re.compile(r"^([^:]+):(\d+):(.*)$")


def _git_run(root: Path, args: list[str], timeout: int = 120) -> tuple[int, str]:
    try:
        out = subprocess.run(args, cwd=root, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return out.returncode, out.stdout


def _submodule_files(root: Path, on_disk: str) -> set[str] | None:
    """子模块 HEAD 的文件集; 子模块未初始化 ⇒ None。

    `git -C <未初始化子模块目录>` 会**向上解析到父仓**, 读到主仓的文件集 ——
    那是静默错读。故先核对 `--show-toplevel` 是否就是该目录本身。
    """
    rc, top = _git_run(root, ["git", "-C", on_disk, "rev-parse", "--show-toplevel"], timeout=30)
    if rc != 0 or not top.strip():
        return None
    try:
        if Path(top.strip()).resolve() != Path(on_disk).resolve():
            return None
    except OSError:
        return None
    rc, out = _git_run(root, ["git", "-C", on_disk, "ls-tree", "-r", "--name-only", "HEAD"], timeout=60)
    if rc != 0:
        return None
    return {line for line in out.splitlines() if line}


def _repo_index(root: Path) -> dict | None:
    """HEAD 树的跟踪文件 + 子模块 gitlink + 每个子模块的文件集。git 不可读 ⇒ None。"""
    rc, out = _git_run(root, ["git", "ls-tree", "-r", "--name-only", "HEAD"])
    if rc != 0:
        return None
    files = {line for line in out.splitlines() if line}
    gitlinks: dict[str, str] = {}
    rc, tree = _git_run(root, ["git", "ls-tree", "-r", "HEAD"])
    if rc == 0:
        for line in tree.splitlines():
            parts = line.split()
            if len(parts) >= 4 and parts[0] == "160000":
                gitlinks[parts[3]] = str(root / parts[3])
    sub_files = {name: _submodule_files(root, on_disk) for name, on_disk in gitlinks.items()}
    top = {f.split("/")[0] for f in files} | set(gitlinks)
    return {"root": root, "files": files, "sub_files": sub_files, "top": top}


def _resolve_anchor_path(raw: str, index: dict) -> tuple[str, str | None]:
    """把锚点路径解析到仓内某个跟踪文件。返回 (状态, 解析后的仓内路径)。

    状态: `ok` / `dead_file` / `ambiguous` / `external` / `untracked_present`
    / `submodule_unknown`。`external` = 第一段不是仓内已跟踪顶层项 ⇒ 不在判定面。
    """
    p = raw.strip()
    while p.startswith("./"):
        p = p[2:]
    p = p.lstrip("/")
    if not p or "/" not in p:
        # 裸文件名: 既可能是示例名, 也可能同名多处 ⇒ 无法唯一解析, 不判定。
        return "external", None
    if p.split("/")[0] not in index["top"]:
        return "external", None
    files = index["files"]
    if p in files:
        return "ok", p
    for name, sub in index["sub_files"].items():
        if p.startswith(name + "/"):
            rel = p[len(name) + 1 :]
            if sub is None:
                return "submodule_unknown", None
            return ("ok", name + "/" + rel) if rel in sub else ("dead_file", None)
    for name, sub in index["sub_files"].items():
        if sub is None:
            continue
        if p in sub:
            return "ok", name + "/" + p
    hits = [f for f in files if f.endswith("/" + p)]
    if len(hits) == 1:
        return "ok", hits[0]
    if len(hits) > 1:
        return "ambiguous", None
    for name, sub in index["sub_files"].items():
        if sub is None:
            continue
        hits = [f for f in sub if f.endswith("/" + p)]
        if len(hits) == 1:
            return "ok", name + "/" + hits[0]
        if len(hits) > 1:
            return "ambiguous", None
    root = index["root"]
    try:
        if (root / p).is_file():
            return "untracked_present", None
    except OSError:
        pass
    return "dead_file", None


def _line_count(index: dict, resolved: str) -> int | None:
    """HEAD 提交内容里的行数。取不到 ⇒ None (调用方据此不判越界)。"""
    for name, sub in index["sub_files"].items():
        if resolved.startswith(name + "/"):
            if sub is None:
                return None
            rc, out = _git_run(
                index["root"],
                ["git", "-C", str(index["root"] / name), "show", "HEAD:" + resolved[len(name) + 1 :]],
                timeout=60,
            )
            return len(out.splitlines()) if rc == 0 else None
    rc, out = _git_run(index["root"], ["git", "show", "HEAD:" + resolved], timeout=60)
    return len(out.splitlines()) if rc == 0 else None


def _snippet_rejection(text: str) -> str | None:
    """片段是否可用于锚点判定; 返回拒绝理由 (None = 接受)。

    逐条排除 (每条都对应一类实测假阳):
    - 非 ASCII / 太短 / 太长 —— 散文与长引用
    - 以 `-` 开头 —— CLI 参数示例 (`--description "..."`)
    - 含 `$(` —— shell 展开, 不是代码
    - 含 `<...>` 或 `...` —— 占位符, 逐字匹配无意义
    - `=` 右侧是数字 —— 实测读数 (`behind_origin_main=25`), 不是代码
    - 含文件路径 / glob / URL —— 那是**引用**不是代码 (路径锚点层已管)
    - shell 管道 —— 命令示例 (`grep x | wc -l`), 不是代码
    - 以行号或 shell 命令开头 —— 引用形式, 不是代码
    - 不命中任何代码形状 —— 纯数据字面量 (`by_severity {high:7}`)、标签
    - 无高区分度标识符 —— 短名 (`args`) 在任何仓里都搜得到, 拿它当锚点
      只会把「重排过的同一份代码」误判成消失
    """
    if len(text) < 12:
        return "too_short"
    if len(text) > 200:
        return "too_long"
    if any(ord(ch) > 127 for ch in text):
        return "non_ascii"
    if text.lstrip().startswith("-"):
        return "cli_flag"
    if "$(" in text or "`" in text:
        return "shell_expansion"
    if _PLACEHOLDER_RE.search(text):
        return "placeholder"
    if _NUMERIC_ASSIGN_RE.search(text):
        return "numeric_reading"
    if _FILE_REF_RE.search(text):
        return "file_reference"
    if _GLOB_RE.search(text):
        return "glob"
    if _URL_RE.search(text):
        return "url"
    if _PIPE_RE.search(text):
        return "shell_pipeline"
    if _LINE_REF_RE.match(text):
        return "line_reference"
    if _SHELL_VERB_RE.match(text):
        return "shell_command"
    if _DATA_LITERAL_RE.match(text):
        return "data_literal"
    if not _CODE_SHAPE_RE.search(text):
        return "not_code_shape"
    if not _distinctive_tokens(text):
        return "no_distinctive_token"
    return None


def _is_code_snippet(text: str) -> bool:
    """片段是否像**源码行**而非命令行示例、散文或占位符。"""
    return _snippet_rejection(text) is None


def _distinctive_tokens(text: str) -> list[str]:
    """片段里的**高区分度标识符** —— 片段在仓内的可查名。

    门槛: snake_case (带 `_`) 且长 >= 7, 或 kebab-case 且长 >= 8, 或 CamelCase 且长 >= 8。
    短名 (`args`) / 通用名 (`is_file`) / 标准库名 (`TypeError`) 在任何仓里都搜得到 ⇒
    拿它们当锚点会把「重排过的同一份代码」误判成消失 (实测 15 个片段栽在这上面)。

    长名更有区分度 ⇒ 排前面; 只取前 3 个 —— 再多就是同一片段的冗余表达。
    """
    out: set[str] = set()
    for match in _TOKEN_RE.finditer(text):
        tok = match.group(0)
        if tok in _GENERIC_TOKENS:
            continue
        if tok.startswith("__") and tok.endswith("__"):
            continue
        # 台账/债条 ID (`OMO-DEBT-...`) 不是代码符号 —— 当锚点会变成自证
        if _SCREAMING_KEBAB_RE.match(tok):
            continue
        if _KEBAB_RE.match(tok) and len(tok) >= 8:
            out.add(tok)
        elif _IDENT_RE.match(tok) and "_" in tok and len(tok) >= 7:
            out.add(tok)
        elif len(tok) >= 8 and any(ch.isupper() for ch in tok[1:]) and not tok.endswith(("Error", "Exception")):
            out.add(tok)
    return sorted(out, key=lambda tok: (-len(tok), tok))[:3]


def _squeeze(text: str) -> str:
    """去掉全部空白 —— 让 `if(x):` 与 `if (x):` 视作同一份代码。

    债条里逐字抄的代码, 在当前仓里可能只是换了空格 (`status=="ok"` vs
    `status == "ok"`)。逐字比对会把这种**重排过的同一份代码**误判成"消失"。
    """
    return re.sub(r"\s+", "", text)


def _atoms(text: str) -> list[str]:
    """文本的**结构原子序列** —— 标识符 + 字符串字面量内容, 去掉引号与标点。

    债条里引的代码与仓内现存代码常常只差写法:
    `append_metrics()` vs `append_metrics(report)`、`{in_progress, review}` vs
    `frozenset({"in_progress","review"})`。逐字比对会把这些**同一份代码的改写**
    判成"消失"(实测 11 个误报里 5 个栽在这上面)。

    原子序列 + 子序列匹配把"格式差异"与"结构差异"分开: 引号剥掉 ⇒ 字符串
    字面量按内容比对 (`in_progress` ≡ `"in_progress"`)。
    """
    cleaned = text.replace('"', "").replace("'", "")
    return _TOKEN_RE.findall(cleaned)


def _is_subsequence(needle: list[str], haystack: list[str]) -> bool:
    """needle 的原子序列是否按序出现在 haystack 中 (可跳过中间原子)。

    **跳过的原子数有上限** (`max_gap`): 完全宽松的子序列会把两处无关代码
    拼成一次"命中" (`if not item:` + 远处的 `evidence_refs`)。上限让
    `item.get("evidence_refs")` 仍算命中 (跳过 1 个 `get`), 而隔着半行的
    同名词不算。
    """
    if not needle:
        return False
    positions: list[int] = []
    idx = 0
    for i, atom in enumerate(haystack):
        if atom == needle[idx]:
            positions.append(i)
            idx += 1
            if idx == len(needle):
                break
    if idx < len(needle):
        return False
    span = positions[-1] - positions[0] + 1
    return span - len(needle) <= _MAX_ATOM_GAP


def _repos(index: dict):
    """(工作目录, 文件集) 迭代: 主仓 + 每个已初始化子模块。未初始化子模块跳过。"""
    yield index["root"], index["files"]
    for name, sub in index["sub_files"].items():
        if sub is None:
            continue
        yield index["root"] / name, sub


def _token_lines(index: dict, tokens: list[str], excludes: list[str]) -> dict[str, set[str]]:
    """token → 命中行, 跨主仓与各已初始化子模块; 叙述面已排除。

    `git grep` 多模式只给行、不给「哪个模式命中」⇒ 在 Python 侧按子串归属
    (token 本身不含空白 ⇒ 去空白后仍可判)。一次调用/仓, 而非一次/片段。

    行内容按 `路径:行号:内容` 切分。内容里**可能含冒号** (如 `a.get("s") != "t":`),
    所以不能用 `split(":")` 粗暴切 —— 那会把内容截断, 造成漏判。
    """
    hits: dict[str, set[str]] = {tok: set() for tok in tokens}
    if not tokens:
        return hits
    for repo_dir, _tree in _repos(index):
        args = ["git", "grep", "-F", "-w", "-n"]
        for token in tokens:
            args += ["-e", token]
        args += ["HEAD", "--", "."]
        args += [f":(exclude){pref}" for pref in excludes]
        rc, out = _git_run(repo_dir, args, timeout=300)
        if rc not in (0, 1):
            continue
        for raw in out.splitlines():
            content = _GREP_LINE_RE.match(raw)
            content = content.group(3) if content else raw
            if not content:
                continue
            for token in tokens:
                if token in content:
                    hits[token].add(content)
    return hits


def _iter_identified(items_dir: Path):
    import yaml

    for path in sorted(items_dir.glob("*.yaml")):
        try:
            item = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            continue
        if not isinstance(item, dict) or item.get("lifecycle_state") != "identified":
            continue
        yield path, item


def collect_anchor(items_dir: Path = ITEMS_DIR, *, root: Path = ROOT) -> dict:
    """锚点回放读数。git 不可读 ⇒ `measured: false` (绝不报「零死锚点」)。

    两阶段: ① 逐条解析锚点并收集候选片段; ② 一次批量探针; ③ 分类。
    片段消失后再分层: **标识符也没了** = 强信号 (symbol_gone)；
    标识符还在但整段写法变了 = 弱信号 (form_drift, 多为重构)。
    """
    index = _repo_index(root)
    if index is None:
        return {
            "measured": False,
            "reason": "git 不可读 (或不在 git 仓内)",
            "items_total": None,
            "items_flagged": None,
            "items_clean": None,
            "path_states": {},
            "snippets_total": None,
            "snippets_found": None,
            "snippets_gone": None,
            "snippets_symbol_gone": None,
            "snippets_form_drift": None,
            "snippets_rejected": None,
            "snippets_rejected_reasons": {},
            "prose_paths_unverified": None,
            "dead_items": [],
        }

    try:
        items_rel = str(items_dir.resolve().relative_to(root.resolve()))
    except (ValueError, OSError):
        items_rel = ""
    excludes = list(NARRATIVE_PREFIXES)
    if items_rel and items_rel not in excludes:
        excludes.append(items_rel)

    items_total = 0
    path_states: dict[str, int] = {}
    prose_paths_unverified = 0
    snippets_total = 0
    snippets_rejected: dict[str, int] = {}
    snippets_found = 0
    snippets_symbol_gone = 0
    snippets_form_drift = 0
    signals_by_item: dict[str, list[dict]] = {}
    item_order: list[str] = []
    snippet_jobs: list[dict] = []

    for _path, item in _iter_identified(items_dir):
        items_total += 1
        item_id = str(item.get("id"))
        item_order.append(item_id)
        signals: list[dict] = signals_by_item.setdefault(item_id, [])
        seen_snippet: set[str] = set()
        for field in REF_FIELDS:
            for raw in item.get(field) or []:
                if not isinstance(raw, str):
                    continue
                for match in ANCHOR_PATH_RE.finditer(raw):
                    state, resolved = _resolve_anchor_path(match.group(1), index)
                    if state == "external":
                        continue
                    path_states[state] = path_states.get(state, 0) + 1
                    if state == "ok":
                        line = match.group(2)
                        if line and resolved:
                            count = _line_count(index, resolved)
                            if count is not None and int(line) > count:
                                path_states["dead_line"] = path_states.get("dead_line", 0) + 1
                                signals.append(
                                    {
                                        "kind": "dead_line",
                                        "field": field,
                                        "anchor": match.group(0),
                                        "detail": f"文件仅 {count} 行, 引用第 {line} 行",
                                    }
                                )
                        continue
                    if state == "dead_file":
                        signals.append(
                            {
                                "kind": "dead_file",
                                "field": field,
                                "anchor": match.group(0),
                                "detail": "引用文件在仓内 (含子模块) 不存在",
                            }
                        )
                    elif state == "ambiguous":
                        signals.append(
                            {
                                "kind": "ambiguous",
                                "field": field,
                                "anchor": match.group(0),
                                "detail": "同名多处, 无法唯一解析",
                            }
                        )
        for field in PROSE_FIELDS:
            text = item.get(field)
            if not isinstance(text, str):
                continue
            for match in ANCHOR_PATH_RE.finditer(text):
                line = match.group(2)
                if not line:
                    # 不带行号的散文路径引用: 示例名/债条主题的概率高 ⇒ 不判定,
                    # 但计入覆盖面读数, 让"跳过了多少"可见。
                    prose_paths_unverified += 1
                    continue
                state, resolved = _resolve_anchor_path(match.group(1), index)
                if state == "external":
                    continue
                path_states[state] = path_states.get(state, 0) + 1
                if state == "ok" and resolved:
                    count = _line_count(index, resolved)
                    if count is not None and int(line) > count:
                        path_states["dead_line"] = path_states.get("dead_line", 0) + 1
                        signals.append(
                            {
                                "kind": "dead_line",
                                "field": field,
                                "anchor": match.group(0),
                                "detail": f"文件仅 {count} 行, 引用第 {line} 行",
                            }
                        )
            for match in SNIPPET_RE.finditer(text):
                snippet = match.group(1).strip()
                if snippet in seen_snippet:
                    continue
                seen_snippet.add(snippet)
                reason = _snippet_rejection(snippet)
                if reason:
                    snippets_rejected[reason] = snippets_rejected.get(reason, 0) + 1
                    continue
                snippets_total += 1
                snippet_jobs.append(
                    {
                        "id": item_id,
                        "field": field,
                        "snippet": snippet,
                        "tokens": _distinctive_tokens(snippet),
                    }
                )

    # --- 阶段 ②: 一次批量探针 ---
    all_tokens = sorted({tok for job in snippet_jobs for tok in job["tokens"]})
    hits = _token_lines(index, all_tokens, excludes)

    # --- 阶段 ③: 分类 ---
    for job in snippet_jobs:
        snippet = job["snippet"]
        tokens = job["tokens"]
        candidates: set[str] = set()
        for token in tokens:
            candidates |= hits.get(token, set())
        needle = _atoms(snippet)
        if any(_is_subsequence(needle, _atoms(line)) for line in candidates):
            snippets_found += 1
            continue
        alive = [(tok, len(hits.get(tok, ()))) for tok in tokens if hits.get(tok)]
        if alive:
            snippets_form_drift += 1
            kind = "dead_snippet_form_drift"
            names = ", ".join(f"{tok}({n} 处)" for tok, n in alive)
            detail = f"整段写法已变, 但标识符仍在仓内 ({names}) — 多为重构"
        else:
            snippets_symbol_gone += 1
            kind = "dead_snippet_symbol_gone"
            detail = f"标识符也已查无此物 ({', '.join(tokens)}) — 被删或被改名"
        signals_by_item[job["id"]].append(
            {"kind": kind, "field": job["field"], "anchor": snippet, "detail": detail}
        )

    dead_items = [
        {"id": item_id, "signals": signals_by_item[item_id]}
        for item_id in item_order
        if signals_by_item.get(item_id)
    ]

    return {
        "measured": True,
        "reason": None,
        "items_total": items_total,
        "items_flagged": len(dead_items),
        "items_clean": items_total - len(dead_items),
        "path_states": path_states,
        "snippets_total": snippets_total,
        "snippets_found": snippets_found,
        "snippets_gone": snippets_symbol_gone + snippets_form_drift,
        "snippets_symbol_gone": snippets_symbol_gone,
        "snippets_form_drift": snippets_form_drift,
        "snippets_rejected": sum(snippets_rejected.values()),
        "snippets_rejected_reasons": snippets_rejected,
        "prose_paths_unverified": prose_paths_unverified,
        "dead_items": dead_items,
    }


def collect(items_dir: Path = ITEMS_DIR, *, root: Path = ROOT) -> dict:
    import yaml

    git_ok = _git_available(root)
    identified = 0
    candidates = 0
    stale: list[dict] = []
    for path in sorted(items_dir.glob("*.yaml")):
        try:
            item = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            continue
        if not isinstance(item, dict) or item.get("lifecycle_state") in TERMINAL:
            continue
        if item.get("lifecycle_state") != "identified":
            continue
        identified += 1
        refs = [r for r in (item.get("affected_roots") or []) if isinstance(r, str) and r.strip()]
        reviewed = _parse_ts(item.get("last_reviewed_at"))
        if not refs or reviewed is None:
            continue
        candidates += 1
        if not git_ok:
            continue
        per_root = {r: _commits_since(root, r, reviewed) for r in refs}
        if any(n < 0 for n in per_root.values()):
            git_ok = False
            continue
        touched = {r: n for r, n in per_root.items() if n > 0}
        if touched:
            stale.append(
                {
                    "id": item.get("id"),
                    "last_reviewed_at": str(item.get("last_reviewed_at"))[:10],
                    "changed_roots": sorted(touched),
                    "changed_commits": sum(touched.values()),
                }
            )
    if not git_ok:
        report = {
            "git_ok": False,
            "identified": identified,
            "candidates": candidates,
            "stale_count": None,
            "stale": [],
        }
    else:
        report = {
            "git_ok": True,
            "identified": identified,
            "candidates": candidates,
            "stale_count": len(stale),
            # 按改动提交数降序 —— 最可能陈旧的排前面 (二元命中没有区分度)
            "stale": sorted(stale, key=lambda row: (-row["changed_commits"], str(row["id"]))),
        }
    report["anchor"] = collect_anchor(items_dir, root=root)
    return report


def _render(report: dict) -> str:
    git_ok = report.get("git_ok", True)
    self_ok = report.get("self_test_ok", True)
    stale_label = str(report["stale_count"]) if git_ok else "无法取证 (git 不可读)"
    lines = [
        "=== 债务条目陈旧度信号 ===",
        f"identified={report['identified']} 候选(有 roots+复审日)={report['candidates']} "
        f"疑似陈旧={stale_label}",
    ]
    if not self_ok:
        lines.append("  ❌ 自检失败: 检测器 self_test 未通过，本读数不可信")
    if not git_ok:
        lines.append("  ⚠️  无法取证: git 不可读或非 git 仓库，未判定 affected_roots 改动")
    else:
        for row in report["stale"]:
            lines.append(
                f"  ⚠️  {row['id']}  (复审 {row['last_reviewed_at']}, "
                f"{row['changed_commits']} commits 落在其 roots 上: {row['changed_roots'][:2]})"
            )
        if not report["stale"]:
            lines.append("  ✅ 无: 所有候选条目的 affected_roots 自复审以来未被改动")
    lines.append("判据是信号不是判决 (roots 变了 != 条目错了); 本检查 advisory, exit 0。")
    lines.extend(_render_anchor(report.get("anchor")))
    return "\n".join(lines)


def _render_anchor(anchor: dict | None) -> list[str]:
    """锚点回放读数的人读面。`anchor` 缺失 (旧结构) ⇒ 不渲染这一段。"""
    if not anchor:
        return []
    if not anchor.get("measured"):
        return [
            "",
            "=== 债条锚点回放信号 ===",
            f"  ⚠️  无法取证: {anchor.get('reason') or 'git 不可读'}, 锚点读数不可用 (不是「零死锚点」)",
        ]
    states = anchor.get("path_states") or {}
    lines = [
        "",
        "=== 债条锚点回放信号 ===",
        f"identified={anchor['items_total']} 有死锚点={anchor['items_flagged']} "
        f"无死锚点={anchor['items_clean']}",
        f"路径锚点 ok={states.get('ok', 0)} dead_file={states.get('dead_file', 0)} "
        f"dead_line={states.get('dead_line', 0)} ambiguous={states.get('ambiguous', 0)} "
        f"untracked={states.get('untracked_present', 0)} "
        f"submodule_unknown={states.get('submodule_unknown', 0)}",
        f"代码片段 共{anchor['snippets_total']} 仍在仓内={anchor['snippets_found']} "
        f"已查无此物={anchor['snippets_gone']} "
        f"(标识符也没了={anchor['snippets_symbol_gone']} "
        f"仅写法变了={anchor['snippets_form_drift']})",
        f"散文无行号路径引用未判定={anchor['prose_paths_unverified']} "
        f"片段因形状/区分度被拒={anchor.get('snippets_rejected', 0)}",
    ]
    reasons = anchor.get("snippets_rejected_reasons") or {}
    if reasons:
        detail = ", ".join(f"{k}={v}" for k, v in sorted(reasons.items(), key=lambda kv: -kv[1]))
        lines.append(f"  片段拒绝理由分布: {detail}")
    dead_items = anchor.get("dead_items") or []
    for row in dead_items:
        for signal in row.get("signals", []):
            lines.append(
                f"  ⚠️  {row['id']}  [{signal['kind']}] `{signal['anchor']}` ({signal['field']}) — {signal['detail']}"
            )
    if not dead_items:
        lines.append("  ✅ 无: 所有锚点仍指向仓内存在的代码位置")
    lines.append("锚点消失 ≠ 债条失效 (也可能是重构改了写法); 本检查 advisory, exit 0。")
    return lines


def self_test(*, quiet: bool = False) -> int:
    """检测器自证: 合成样本必须能被命中/放行, 且非 git 目录必须报 git_ok=False."""
    import tempfile

    import yaml

    failures: list[str] = []
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        subprocess.run(["git", "init", "-q", "-b", "main", "."], cwd=root, check=True)
        (root / "touched.txt").write_text("v1\n", encoding="utf-8")
        (root / "untouched.txt").write_text("v1\n", encoding="utf-8")
        # 实现面文件 —— 片段锚点的比对面。它必须进 HEAD (探针读 `git grep HEAD`),
        # 且必须是**代码**: 文档面不算实现 (锚点自证会把引用当存在)。
        (root / "src").mkdir()
        (root / "src" / "anchor_demo.py").write_text(
            "\n".join(
                [
                    '"""anchor demo module."""',
                    "",
                    "",
                    "def compute_anchor_metric(value: int) -> int:",
                    "    return value * 2",
                    "",
                    "",
                    "def collect_anchor_metric_rows(source_dir):",
                    "    rows = []",
                    '    for entry in sorted(source_dir.glob("*.txt")):',
                    "        rows.append((entry.name, compute_anchor_metric(len(entry.read_text()))))",
                    "    return rows",
                    "",
                    "",
                    "def unused_anchor_helper():",
                    "    return None",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        # 基线 commit **必须早于**条目的复审日, 否则 `--since` 会连基线一起算进去,
        # 两条样本都会命中 ⇒ 自证变成恒真 (判据与被检对象共享失效模式)。
        base_date = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=10)
        env = {
            **__import__("os").environ,
            "GIT_AUTHOR_DATE": base_date.isoformat(),
            "GIT_COMMITTER_DATE": base_date.isoformat(),
        }
        subprocess.run(["git", "add", "-A"], cwd=root, check=True)
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-q", "-m", "base"],
            cwd=root,
            check=True,
            env=env,
        )
        # 复审日 = 基线之后、touch 之前 ⇒ 只有 touched.txt 该被点名
        old = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=5)).isoformat()
        items = root / "items"
        items.mkdir()
        (items / "stale.yaml").write_text(
            yaml.safe_dump(
                {
                    "id": "STALE-X",
                    "lifecycle_state": "identified",
                    "affected_roots": ["touched.txt"],
                    "last_reviewed_at": old,
                },
                allow_unicode=True,
            ),
            encoding="utf-8",
        )
        (items / "fresh.yaml").write_text(
            yaml.safe_dump(
                {
                    "id": "FRESH-X",
                    "lifecycle_state": "identified",
                    "affected_roots": ["untouched.txt"],
                    "last_reviewed_at": old,
                },
                allow_unicode=True,
            ),
            encoding="utf-8",
        )
        # 之后只改 touched.txt ⇒ 只有 STALE-X 该被点名
        (root / "touched.txt").write_text("v2\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=root, check=True)
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-q", "-m", "touch"],
            cwd=root,
            check=True,
        )
        report = collect(items, root=root)
        ids = {row["id"] for row in report["stale"]}
        if not report.get("git_ok") or ids != {"STALE-X"}:
            failures.append(f"合成样本读数应为 git_ok=True, {{STALE-X}}, 实为 {report.get('git_ok')}, {ids}")

        # --- 锚点回放自证: 正反两类样本都必须被点名/放行 ---
        anchor_items = root / "anchor_items"
        anchor_items.mkdir()
        anchor_samples = [
            {
                "id": "ANCHOR-OK",
                "lifecycle_state": "identified",
                "description": "实现仍在: `compute_anchor_metric(value)` `collect_anchor_metric_rows(source_dir)`",
                "evidence_refs": ["src/anchor_demo.py:12"],
                "last_reviewed_at": old,
            },
            {
                "id": "ANCHOR-REWRITTEN",
                "lifecycle_state": "identified",
                "description": "同一份代码的改写: `compute_anchor_metric ( value )`",
                "last_reviewed_at": old,
            },
            {
                "id": "ANCHOR-DEAD-FILE",
                "lifecycle_state": "identified",
                "evidence_refs": ["src/gone_anchor_file.py"],
                "last_reviewed_at": old,
            },
            {
                "id": "ANCHOR-DEAD-LINE",
                "lifecycle_state": "identified",
                "evidence_refs": ["src/anchor_demo.py:999"],
                "last_reviewed_at": old,
            },
            {
                "id": "ANCHOR-DEAD-SNIPPET",
                "lifecycle_state": "identified",
                "description": "被删的符号: `gone_anchor_symbol_helper(payload)`",
                "last_reviewed_at": old,
            },
            {
                "id": "ANCHOR-DRIFT-SNIPPET",
                "lifecycle_state": "identified",
                "description": "签名已变的调用: `compute_anchor_metric(value, factor)`",
                "last_reviewed_at": old,
            },
            {
                "id": "ANCHOR-CLEAN",
                "lifecycle_state": "identified",
                "description": "无锚点的条目",
                "last_reviewed_at": old,
            },
        ]
        for sample in anchor_samples:
            (anchor_items / f"{sample['id']}.yaml").write_text(
                yaml.safe_dump(sample, allow_unicode=True), encoding="utf-8"
            )
        anchor_report = collect_anchor(anchor_items, root=root)
        flagged = {row["id"] for row in anchor_report["dead_items"]}
        kinds = {
            row["id"]: {sig["kind"] for sig in row["signals"]}
            for row in anchor_report["dead_items"]
        }
        expected_flagged = {
            "ANCHOR-DEAD-FILE",
            "ANCHOR-DEAD-LINE",
            "ANCHOR-DEAD-SNIPPET",
            "ANCHOR-DRIFT-SNIPPET",
        }
        if flagged != expected_flagged:
            failures.append(
                f"锚点自证应只点名 {sorted(expected_flagged)}, 实为 {sorted(flagged)}"
            )
        if kinds.get("ANCHOR-DEAD-FILE") != {"dead_file"}:
            failures.append(f"ANCHOR-DEAD-FILE 应为 dead_file, 实为 {kinds.get('ANCHOR-DEAD-FILE')}")
        if kinds.get("ANCHOR-DEAD-LINE") != {"dead_line"}:
            failures.append(f"ANCHOR-DEAD-LINE 应为 dead_line, 实为 {kinds.get('ANCHOR-DEAD-LINE')}")
        if kinds.get("ANCHOR-DEAD-SNIPPET") != {"dead_snippet_symbol_gone"}:
            failures.append(
                f"ANCHOR-DEAD-SNIPPET 应为 dead_snippet_symbol_gone, 实为 {kinds.get('ANCHOR-DEAD-SNIPPET')}"
            )
        if kinds.get("ANCHOR-DRIFT-SNIPPET") != {"dead_snippet_form_drift"}:
            failures.append(
                f"ANCHOR-DRIFT-SNIPPET 应为 dead_snippet_form_drift, 实为 {kinds.get('ANCHOR-DRIFT-SNIPPET')}"
            )
        if anchor_report.get("items_total") != len(anchor_samples):
            failures.append(
                f"锚点自证 items_total 应为 {len(anchor_samples)}, 实为 {anchor_report.get('items_total')}"
            )
        if anchor_report.get("snippets_symbol_gone") != 1:
            failures.append(
                f"锚点自证 snippets_symbol_gone 应为 1, 实为 {anchor_report.get('snippets_symbol_gone')}"
            )
        if anchor_report.get("snippets_form_drift") != 1:
            failures.append(
                f"锚点自证 snippets_form_drift 应为 1, 实为 {anchor_report.get('snippets_form_drift')}"
            )

    with tempfile.TemporaryDirectory() as nongit_td:
        nongit = Path(nongit_td)
        items = nongit / "items"
        items.mkdir()
        (items / "candidate.yaml").write_text(
            yaml.safe_dump(
                {
                    "id": "NONGIT-X",
                    "lifecycle_state": "identified",
                    "affected_roots": ["a.txt"],
                    "last_reviewed_at": "2026-01-01",
                },
                allow_unicode=True,
            ),
            encoding="utf-8",
        )
        ng_report = collect(items, root=nongit)
        if ng_report.get("git_ok") is not False or ng_report.get("stale_count") is not None:
            failures.append(f"无 git 目录应报 git_ok=False / stale_count=None, 实为 {ng_report}")

    if failures:
        print(f"SELF-TEST FAILED: {failures}", file=sys.stderr if quiet else sys.stdout)
        return 1
    if not quiet:
        print("SELF-TEST PASSED")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="债务条目陈旧度信号 (advisory)")
    parser.add_argument("--json", action="store_true", help="机器可读输出")
    parser.add_argument("--self-test", action="store_true", help="检测器自证")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()

    self_ok = self_test(quiet=True) == 0
    report = collect()
    report["self_test_ok"] = self_ok
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print(_render(report))
    return 0 if self_ok else 1


if __name__ == "__main__":
    sys.exit(main())
