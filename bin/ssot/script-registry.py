#!/usr/bin/env python3
"""
script-registry.py — 仓内脚本登记表管理（覆盖 `bin/` 与 `scripts/` 两个平面）。

Usage:
  uv run python3 bin/ssot/script-registry.py register <path>     # Interactive registration
  uv run python3 bin/ssot/script-registry.py validate           # Validate all registrations
  uv run python3 bin/ssot/script-registry.py query --category governance
  uv run python3 bin/ssot/script-registry.py generate-index > docs/generated/script-registry.md

覆盖范围（2026-12-11 扩面）：此前只扫 `bin/`，于是 `scripts/` 下 6 个**活脚本**
（有 playbook / cron / BET 验收记录 / mutation-surfaces 入口）不在任何登记面里 ——
读者会据此认为 `scripts/` 没有脚本。债 SCRIPTS-DIR-OUTSIDE-REGISTRY-SCOPE。
"""

import argparse
import ast
import json
import os
import re
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
REGISTRY_DIR = REPO_ROOT / "bin" / "_registry" / "scripts"
SCHEMA_DIR = REPO_ROOT / "bin" / "_registry" / "schemas" / "script-registry" / "v1"
BIN_DIR = REPO_ROOT / "bin"

CATEGORY_MAP = {
    "gac": "governance",
    "mof": "governance",
    "ssot": "governance",
    "plan": "governance",
    "bc-os": "governance",
    "compass_radar.py": "state",
    "health": "state",
    "rotate-history.py": "state",
    "agent-workflow.py": "workflow",
    "workflow": "workflow",
    "sync-planned-to-done.py": "migration",
    "submodule-pointer-transaction.sh": "migration",
    "adr": "knowledge",
    "meta-doctor.py": "knowledge",
    "start-cockpit-dashboard.sh": "runtime",
}


def guess_category(script_path: str) -> str:
    name = Path(script_path).name.lower()
    for key, cat in CATEGORY_MAP.items():
        if key.lower() in name:
            return cat
    return "governance"


def guess_owner(script_path: str) -> str:
    name = Path(script_path).name.lower()
    if any(x in name for x in ["gac", "mof", "ssot", "governance"]):
        return "governance-team"
    if any(x in name for x in ["state", "health", "radar"]):
        return "governance-team"
    if any(x in name for x in ["workflow", "agent"]):
        return "governance-team"
    if any(x in name for x in ["plan", "bet"]):
        return "governance-team"
    return "governance-team"


MAX_DESCRIPTION = 160
#: 非 Python 脚本的头部注释窗口 —— 摘要只在文件头这段里找, 避免捞到函数内注释。
HEADER_LINES = 20


def _header_comment_summary(path: Path) -> str:
    """非 Python 脚本的派生描述: 头部第一条**有内容**的 `#` 注释行。

    为什么需要: `derive_description` 原来只 `ast.parse`, 于是 `.sh` 脚本**永远**
    派生不出描述 —— 2026-12-13 实测 47 条空 description 里 30 条是 shell, 而它们的
    头部注释第一条与 Python docstring 同性质 (维护者手写的摘要)。

    边界 (诚实标注): 取的是头部窗口里**第一条有内容的列 0 注释**。若某脚本把说明
    写在代码之后, 派生结果可能是一条变更注记而不是摘要 (实测 `bin/ssot/verify-omo.sh`
    会派生出 `sync_omo_state.py 已随 … 归档 …`)。它只用于 `register` / `backfill`
    的自动填充, 人工登记仍以维护者手写为准。
    """
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    for line in lines[:HEADER_LINES]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#!"):
            continue
        if not line.startswith("#"):
            continue
        body = line.lstrip("#").strip()
        # 跳过空注释、纯分隔线 (`# ====`) 与「只写了文件名」的行
        if not body or set(body) <= set("=-_ "):
            continue
        if body in (path.name, str(path)):
            continue
        return body
    return ""


def derive_description(path: Path) -> str:
    """从脚本自身派生登记描述 (首行, 折叠空白, 截断)。

    Python 取模块 docstring 首行; 其余脚本 (`.sh` 等) 取头部注释首行。

    登记面的意义是**可发现性**, 而 `register()` 此前把 `description` 硬写成 `""`
    —— 744 条登记里 587 条因此为空, 等于放弃这个字段。脚本自己的 docstring /
    头部注释是现成的、由维护者手写的权威摘要, 直接取来用, 不需要第二份人工描述。
    """
    if path.suffix == ".py":
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, SyntaxError):
            return ""
        doc = ast.get_docstring(tree)
        if not doc:
            return ""
        first = " ".join(doc.strip().splitlines()[0].split())
    else:
        first = " ".join(_header_comment_summary(path).split())
    if not first:
        return ""
    if len(first) > MAX_DESCRIPTION:
        first = first[:MAX_DESCRIPTION].rstrip() + "…"
    return first


def backfill_descriptions(dry_run: bool = False) -> None:
    """把既有登记里 `description: ""` 的条目按脚本 docstring 回填。

    只改这一行 (文本级替换), 不动其余字段与键序; 无 docstring 的留空, 不猜。
    """
    filled = skipped_missing = skipped_nodoc = 0
    for entry in sorted(REGISTRY_DIR.rglob("*.yaml")):
        text = entry.read_text(encoding="utf-8")
        if 'description: ""' not in text and "description: ''" not in text:
            continue
        data = yaml.safe_load(text) or {}
        rel = data.get("id")
        if not rel:
            continue
        script = REPO_ROOT / str(rel)
        if not script.is_file():
            skipped_missing += 1
            continue
        desc = derive_description(script)
        if not desc:
            skipped_nodoc += 1
            continue
        new_text = text.replace(
            'description: ""', f"description: {json.dumps(desc, ensure_ascii=False)}", 1
        ).replace(
            "description: ''", f"description: {json.dumps(desc, ensure_ascii=False)}", 1
        )
        if dry_run:
            print(f"[dry-run] {entry.relative_to(REPO_ROOT)} <- {desc[:60]}")
        else:
            entry.write_text(new_text, encoding="utf-8")
        filled += 1
    verb = "会回填" if dry_run else "已回填"
    print(f"{verb} {filled} 条; 跳过: 脚本缺失 {skipped_missing}, 无 docstring {skipped_nodoc}")


def register(script_path: str, dry_run: bool = False) -> None:
    p = Path(script_path)
    if not p.is_absolute():
        p = REPO_ROOT / p
    if not p.exists():
        print(f"ERROR: {p} not found")
        sys.exit(1)

    rel = p.relative_to(REPO_ROOT)
    category = guess_category(str(rel))
    owner = guess_owner(str(rel))
    stem = rel.stem
    out = REGISTRY_DIR / category / f"{stem}.yaml"
    # Same-stem scripts in different directories would collide on the same file.
    # If the canonical file exists with a different id, disambiguate by parent dir.
    if out.exists():
        try:
            existing = yaml.safe_load(out.read_text()) if out.suffix == ".yaml" else None
            if existing and existing.get("id") != str(rel):
                out = REGISTRY_DIR / category / f"{stem}-{rel.parent.name}.yaml"
        except Exception:
            out = REGISTRY_DIR / category / f"{stem}-{rel.parent.name}.yaml"


    description = json.dumps(derive_description(p), ensure_ascii=False)
    content = f"""schema: script-registry/v1
id: {rel}
name: {stem.replace('-', ' ').replace('_', ' ').title()}
category: {category}
owner: {owner}
description: {description}
inputs: []
outputs:
  - type: exit_code
  - type: json
dependencies: []
triggers: []
related: []
maturity: draft
last_reviewed: "2026-08-24"
"""

    if dry_run:
        print(f"[dry-run] Would write: {out}")
        print(content)
        return

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content)
    print(f"Registered: {rel} -> {out}")


def collect_registrations(registry_dir: Path) -> tuple[set, dict]:
    """读登记面, 返回 (唯一 id 集合, id -> [来源 yaml 路径])。"""
    import yaml

    registered = set()
    sources = {}
    for f in Path(registry_dir).rglob("*.yaml"):
        try:
            data = yaml.safe_load(f.read_text())
            if data and "id" in data:
                sid = data["id"]
                registered.add(sid)
                sources.setdefault(sid, []).append(str(f))
        except Exception:
            continue
    return registered, sources


def find_duplicates(sources: dict) -> dict:
    """id -> [来源路径]，只保留被登记超过一次的。

    2026-11-14: 重复 id 此前被静默折叠进 set —— 于是同一脚本被两个 yaml 登记时
    校验照绿, 而「哪一份是权威」无人知道 (实测 3 组, 其中两组只是同名不同详细度,
    一组逐字节相同)。显式报错, 让重复变成要处理的事而不是要发现的事。
    """
    return {sid: fs for sid, fs in sorted(sources.items()) if len(fs) > 1}


INPUT_FLAG_RE = re.compile(r"--[A-Za-z][A-Za-z0-9-]*")


def declared_input_flags(payload: dict) -> set[str]:
    """登记条目 `inputs[].name` 里声明的 flag。

    `name` 是给人读的, 常把 flag 和散文写在一起 (`"--dry-run (只打印不修改)"`),
    所以按 token 抽, 不要求整串等于 flag。
    """
    flags: set[str] = set()
    for item in payload.get("inputs") or []:
        if isinstance(item, str):
            text = item
        elif isinstance(item, dict):
            text = str(item.get("name") or "")
        else:
            continue
        flags.update(INPUT_FLAG_RE.findall(text))
    return flags


def _py_flag_literals(text: str) -> set[str]:
    """Python 源码里真实出现的 flag 字面量, 剔除模块/函数/类的文档串。

    只认字面量: 动态拼接出来的 flag 无法静态判定, 显式留给人工。
    剔除文档串是因为「用法: xxx --flag」这类散文会让检测器对只写在
    docstring 里的 flag 恒绿 —— 那正是本判据要抓的形态。
    """
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set(INPUT_FLAG_RE.findall(text))
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = getattr(node, "body", [])
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                docstrings.add(id(body[0].value))
    flags: set[str] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
        ):
            flags.update(INPUT_FLAG_RE.findall(node.value))
    return flags


def _sh_flag_literals(text: str) -> set[str]:
    """Shell 源码里真实出现的 flag, 剔除 `#` 注释。

    与 Python 侧同一口径: 只认字面量。`#` 之后的内容不算 —— 否则注释里
    提一句 `--foo` 就能让检测器放过一个未实现的 flag。
    """
    flags: set[str] = set()
    for line in text.splitlines():
        flags.update(INPUT_FLAG_RE.findall(line.split("#", 1)[0]))
    return flags


def script_flag_literals(script: Path) -> set[str]:
    text = script.read_text(encoding="utf-8", errors="replace")
    if script.suffix == ".py":
        return _py_flag_literals(text)
    if script.suffix == ".sh":
        return _sh_flag_literals(text)
    return set()


def unknown_input_flags(registry_dir: Path = REGISTRY_DIR) -> list[str]:
    """登记条目声明了、目标脚本里查无字面量的 flag。

    2026-12-15: 首版检测器只认 argparse 的 `add_argument`, 于是 `sys.argv`
    手工解析的脚本 (harness 一族 5 个) 被误报 15 条 —— 检测器自身的盲区比
    它要抓的缺陷更显眼。改为「剔除注释/文档串后的字面量存在性」, 两种写法
    都覆盖 (argparse 的 flag 是字面量, `"--gate" in args` 也是)。
    """
    unknown: list[str] = []
    for f in sorted(registry_dir.rglob("*.yaml")):
        try:
            data = yaml.safe_load(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict) or not data.get("id"):
            continue
        script = REPO_ROOT / str(data["id"])
        if not script.is_file() or script.suffix not in {".py", ".sh"}:
            continue
        literals = script_flag_literals(script)
        for flag in sorted(declared_input_flags(data) - literals):
            unknown.append(f"UNKNOWN_INPUT_FLAG: {data['id']} 声明 {flag}, 脚本里查无此字面量 ({f})")
    return unknown


def validate() -> None:
    errors = []
    registered, sources = collect_registrations(REGISTRY_DIR)

    for sid, fs in find_duplicates(sources).items():
        errors.append(f"DUPLICATE_REGISTRATION: {sid} -> {', '.join(sorted(fs))}")

    actual_scripts = set()
    # 只验证 git tracked 脚本 (2026-08-27 深度复盘: iterdir 扫文件系统会把并行
    # agent 的进行中未提交脚本算进来, 冻结所有人的 push — 应只问责已提交面)
    import subprocess
    ls = subprocess.run(
        ["git", "ls-tree", "-r", "HEAD", "--name-only", "--", "bin", "scripts"],
        cwd=REPO_ROOT, capture_output=True, text=True, check=False,
    )
    for line in ls.stdout.splitlines():
        line = line.strip()
        if not line.endswith((".py", ".sh")):
            continue
        parts = Path(line).parts
        # `bin/_registry/**` 是登记表自身，不是被登记对象；`scripts/tools/` 是真实脚本面。
        if len(parts) > 1 and parts[1].startswith("_"):
            continue
        actual_scripts.add(line)

    missing = actual_scripts - registered
    extra = registered - actual_scripts

    if missing:
        errors.append(f"Missing registrations: {len(missing)}")
        for m in sorted(missing)[:20]:
            errors.append(f"  - {m}")
    if extra:
        errors.append(f"Orphaned registrations: {len(extra)}")
        for e in sorted(extra)[:20]:
            errors.append(f"  - {e}")

    unknown = unknown_input_flags()
    if unknown:
        errors.append(f"Unknown input flags: {len(unknown)}")
        for u in unknown[:20]:
            errors.append(f"  - {u}")

    if errors:
        print("VALIDATION FAILED")
        for e in errors:
            print(e)
        sys.exit(1)
    else:
        print(f"VALIDATION PASSED: {len(registered)} scripts registered")


def query(category: str = None, owner: str = None, depends_on: str = None) -> None:
    import yaml

    matches = []
    for f in REGISTRY_DIR.rglob("*.yaml"):
        try:
            data = yaml.safe_load(f.read_text())
            if not data or "id" not in data:
                continue
            if category and data.get("category") != category:
                continue
            if owner and data.get("owner") != owner:
                continue
            if depends_on and depends_on not in data.get("dependencies", []):
                continue
            matches.append(data)
        except Exception:
            continue

    for m in matches:
        print(f"{m.get('id', 'N/A')} | {m.get('name', 'N/A')} | {m.get('category', 'N/A')} | {m.get('owner', 'N/A')}")


def generate_index() -> None:
    import yaml

    by_category = {}
    for f in sorted(REGISTRY_DIR.rglob("*.yaml")):
        try:
            data = yaml.safe_load(f.read_text())
            if not data or "id" not in data:
                continue
            cat = data.get("category", "unknown")
            by_category.setdefault(cat, []).append(data)
        except Exception:
            continue

    lines = [
        "# Script Registry Index",
        "",
        "> Auto-generated by `bin/ssot/script-registry.py generate-index`",
        "",
        f"Total scripts: {sum(len(v) for v in by_category.values())}",
        "",
    ]
    for cat in sorted(by_category.keys()):
        lines.append(f"## {cat.title()}")
        lines.append("")
        for s in sorted(by_category[cat], key=lambda x: x.get("id", "")):
            lines.append(f"- `{s.get('id', 'N/A')}` — {s.get('name', 'N/A')} (owner: {s.get('owner', 'N/A')})")
        lines.append("")

    print("\n".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser(description="Script registry management")
    sub = parser.add_subparsers(dest="cmd")

    p_reg = sub.add_parser("register", help="Register a script")
    p_reg.add_argument("path", help="Script path")
    p_reg.add_argument("--dry-run", action="store_true")

    sub.add_parser("validate", help="Validate all registrations")

    p_query = sub.add_parser("query", help="Query registry")
    p_query.add_argument("--category", default=None)
    p_query.add_argument("--owner", default=None)
    p_query.add_argument("--depends-on", default=None)

    sub.add_parser("generate-index", help="Generate markdown index")

    p_back = sub.add_parser(
        "backfill-descriptions",
        help="把 description: "" 的既有登记按脚本 docstring 回填 (只改这一行)",
    )
    p_back.add_argument("--dry-run", action="store_true")

    args = parser.parse_args()

    if args.cmd == "register":
        register(args.path, args.dry_run)
    elif args.cmd == "validate":
        validate()
    elif args.cmd == "query":
        query(args.category, args.owner, args.depends_on)
    elif args.cmd == "generate-index":
        generate_index()
    elif args.cmd == "backfill-descriptions":
        backfill_descriptions(args.dry_run)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
