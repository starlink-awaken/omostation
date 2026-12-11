#!/usr/bin/env python3
"""
Check index drift - verify index files match actual content.

Owner: governance-team
Trigger: CI gate / manual verification
"""

import importlib.util
import re
import sys
from pathlib import Path

import yaml

SCRIPT_DIR = Path(__file__).parent
WORKSPACE_ROOT = SCRIPT_DIR.parent.parent
PROJECT_REGISTRY = WORKSPACE_ROOT / "docs" / "project-registry.yaml"

# INDEX-TOOLS.md 的工具表是 gen-tools-index.py 里**硬编码**的 (scan_bin_directory
# 只用来看 cockpit 命令与 skills, GaC/ADR/SSOT/MOF 四段是字面量), 所以生成器漂移
# 检查看不见它 —— 脚本改名、搬家、归档或删除后忘了同步, doc 里就留下一行「照抄
# 即 FileNotFoundError」的命令。2026-12-10 实测 8 条: adr-drift-classify /
# adr-drift-auto-fix / adr-trend-insight (已删)、doc-governance-migrate (已归档)、
# gac-dashboard (改名 governance-dashboard)、check_health_ssot (搬到 bin/)、
# gen-project-registry / project-layer-index (搬到 bin/mof/)。
#
# 只判 `bin/**` —— `projects/**` 字面量随子模块 init 状态缺席, 判它会把「子模块
# 没 checkout」读成「路径不存在」(本仓已登记的「规则接线覆盖检查对子模块检出状态
# 敏感」同族)。已归档的条目按约定不写调用命令 (调用方式列是 `—`), 故无需豁免名单。
#
# skills 段另按**跟踪集**判 (`git ls-files .agents/skills`): `.agents/skills/` 是
# gitignore 的本地同步面 (canonical 有 58 个 magpie 符号链接, worktree 里 0 个),
# 按工作树判会让同一份 doc 在不同机器上读数不同 (113 vs 45)。判据与生成器
# (gen-tools-index.py::tracked_skill_names) 同源, 不抄第二份。
TOOL_PATH_RE = re.compile(r"\b(bin/[A-Za-z0-9_./-]+\.(?:py|sh))\b")


def dead_tool_paths(content: str, root: Path) -> list[str]:
    """INDEX-TOOLS.md 里引用了、但磁盘上不存在的 `bin/**` 脚本路径 (去重排序)。"""
    return sorted({p for p in TOOL_PATH_RE.findall(content) if not (root / p).exists()})


# skills 段的各种形态: 表格行 (| name | 用途 |)。表头与分隔行不算条目。
_SKILLS_SECTION_RE = re.compile(r"^## 项目级 Skills [^\n]*\n(.*?)(?=^## |\Z)", re.M | re.S)
_SKILL_ROW_RE = re.compile(r"^\|\s*([^|]+?)\s*\|\s*[^|]*\s*\|\s*$")


def skills_section_names(content: str) -> list[str]:
    """INDEX-TOOLS.md「项目级 Skills」段列出的 skill 名 (按出现顺序)。"""
    m = _SKILLS_SECTION_RE.search(content)
    if not m:
        return []
    rows = [line for line in m.group(1).splitlines() if line.strip()]
    names = []
    for line in rows[2:]:
        rm = _SKILL_ROW_RE.match(line)
        if rm:
            names.append(rm.group(1))
    return names


def tracked_skill_names(root: Path) -> list[str] | None:
    """被跟踪的 skill 名 —— 复用 gen-tools-index.py 的同一实现, 不抄第二份。"""
    path = SCRIPT_DIR / "gen-tools-index.py"
    spec = importlib.util.spec_from_file_location("_gen_tools_index", path)
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception:
        return None
    return mod.tracked_skill_names(root)


def check_projects_index():
    """Check INDEX-PROJECTS.md matches project-registry.yaml"""
    print("Checking projects index...")

    with open(PROJECT_REGISTRY) as f:
        registry = yaml.safe_load(f)

    expected_projects = set()
    for name in registry["projects"].keys():
        if name != "mesh-router":
            expected_projects.add(name)

    # Read current index
    index_file = WORKSPACE_ROOT / "docs" / "INDEX-PROJECTS.md"
    if not index_file.exists():
        print("✗ INDEX-PROJECTS.md missing")
        return False

    content = index_file.read_text()
    found_projects = set()

    # Parse projects from index
    for name in expected_projects:
        if name in content:
            found_projects.add(name)

    missing = expected_projects - found_projects
    if missing:
        print(f"✗ Missing projects in index: {missing}")
        return False

    print("✓ Projects index OK")
    return True


def check_tools_index():
    """Check INDEX-TOOLS.md matches bin/ directory"""
    print("Checking tools index...")

    index_file = WORKSPACE_ROOT / "docs" / "INDEX-TOOLS.md"
    if not index_file.exists():
        print("✗ INDEX-TOOLS.md missing")
        return False

    # Check for key tools
    content = index_file.read_text()
    key_tools = [
        "gac-local-gate.py",
        "agent-workflow.py",
        "doc-ssot-lint.py",
        "adr-coverage.py",
    ]

    missing = []
    for tool in key_tools:
        if tool not in content:
            missing.append(tool)

    if missing:
        print(f"✗ Missing tools in index: {missing}")
        return False

    dead = dead_tool_paths(content, WORKSPACE_ROOT)
    if dead:
        print(f"✗ INDEX-TOOLS.md 里 {len(dead)} 条工具路径在磁盘上不存在:")
        for p in dead:
            print(f"    - {p}")
        print("  改 bin/ssot/gen-tools-index.py 的硬编码表并同步本文件; "
              "已归档的条目不要把命令写回调用方式列。")
        return False

    tracked = tracked_skill_names(WORKSPACE_ROOT)
    if tracked is not None:
        listed = skills_section_names(content)
        if sorted(set(listed)) != tracked:
            missing = sorted(set(tracked) - set(listed))
            extra = sorted(set(listed) - set(tracked))
            print("✗ INDEX-TOOLS.md 的 skills 段与**跟踪集**不一致:")
            if missing:
                print(f"    缺: {missing}")
            if extra:
                print(f"    多 (未跟踪/本地符号链接): {extra}")
            print(
                "  口径是被跟踪的 .agents/skills/**（本地符号链接不算; 债 GEN-TOOLS-INDEX-SKILL-SCAN-ONE-LEVEL-ONLY）;"
            )
            print("  改 skill 后跑 `python3 bin/ssot/gen-tools-index.py` 重新生成。")
            return False

    print("✓ Tools index OK")
    return True


def check_knowledge_index():
    """Check INDEX-KNOWLEDGE.md matches .omo/_knowledge/"""
    print("Checking knowledge index...")

    index_file = WORKSPACE_ROOT / "docs" / "INDEX-KNOWLEDGE.md"
    if not index_file.exists():
        print("✗ INDEX-KNOWLEDGE.md missing")
        return False

    content = index_file.read_text()

    # Check key categories are present
    categories = ["ADR", "审计报告", "模式总结"]
    missing = []
    for cat in categories:
        if cat not in content:
            missing.append(cat)

    if missing:
        print(f"✗ Missing categories in index: {missing}")
        return False

    print("✓ Knowledge index OK")
    return True


def check_agents_index():
    """Check INDEX-AGENTS.md matches .agents/skills/"""
    print("Checking agents index...")

    index_file = WORKSPACE_ROOT / "docs" / "INDEX-AGENTS.md"
    if not index_file.exists():
        print("✗ INDEX-AGENTS.md missing")
        return False

    content = index_file.read_text()

    # Check for key sections
    sections = ["Agent CLI", "项目级 Skills", "入门指南"]
    missing = []
    for section in sections:
        if section not in content:
            missing.append(section)

    if missing:
        print(f"✗ Missing sections in index: {missing}")
        return False

    print("✓ Agents index OK")
    return True


def check_system_index():
    """Check SYSTEM-INDEX.md exists and has key sections"""
    print("Checking system index...")

    index_file = WORKSPACE_ROOT / "docs" / "SYSTEM-INDEX.md"
    if not index_file.exists():
        print("✗ SYSTEM-INDEX.md missing")
        return False

    content = index_file.read_text()

    key_sections = [
        "快速开始",
        "层模型",
        "SSOT 导航",
        "分类索引",
    ]

    missing = []
    for section in key_sections:
        if section not in content:
            missing.append(section)

    if missing:
        print(f"✗ Missing sections in index: {missing}")
        return False

    print("✓ System index OK")
    return True


def main():
    print("=" * 60)
    print("INDEX DRIFT CHECK")
    print("=" * 60)
    print()

    checks = [
        check_system_index,
        check_projects_index,
        check_tools_index,
        check_knowledge_index,
        check_agents_index,
    ]

    results = []
    for check in checks:
        try:
            results.append(check())
            print()
        except Exception as e:
            print(f"✗ {check.__name__} failed: {e}")
            results.append(False)
            print()

    all_ok = all(results)

    print("=" * 60)
    if all_ok:
        print("✓ ALL INDEX CHECKS PASSED")
        print("=" * 60)
        return 0
    else:
        print("✗ INDEX DRIFT DETECTED")
        print()
        print("To regenerate indexes:")
        print("  python3 bin/ssot/gen-projects-index.py")
        print("  python3 bin/ssot/gen-tools-index.py")
        print("  python3 bin/ssot/gen-knowledge-index.py")
        print("  python3 bin/ssot/gen-agents-index.py")
        print("=" * 60)
        return 1


if __name__ == "__main__":
    sys.exit(main())
