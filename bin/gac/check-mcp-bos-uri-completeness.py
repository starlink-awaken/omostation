#!/usr/bin/env python3
"""check-mcp-bos-uri-completeness.py — BET-Y1Q4-T6-19

Validates that every registered MCP tool has complete URI data (tool_name,
server, transport) and that the tool/server names are unique across the
registry. Also cross-checks BOS domain URIs against the standard.

Exit codes:
  0 — all checks pass
  1 — missing required field (tool_name / server / project)
  2 — duplicate tool_name or server detected
  3 — BOS URI not in standard domains
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

WS = Path(__file__).resolve().parents[2]
MCP_DIR = WS / "projects/ecos/src/ecos/ssot/mof/m1/mcptool"
BOS_STANDARD = WS / ".omo/standards/bos-uri-domain-standard.md"
BOS_SERVICES = WS / "projects/agora/etc/bos-services.yaml"
BOS_ROUTES_DIR = WS / "projects/ecos/src/ecos/ssot/mof/m1/bosroute"
BOS_DOMAINS_DIR = WS / "projects/ecos/src/ecos/ssot/mof/m1/domain"

# 测试/示例专用域，不在任何注册表但允许在测试代码里出现
_EXEMPT_TEST_DOMAINS: frozenset[str] = frozenset({
    "nonexistent", "example", "bad", "test",
    "domain", "custom",  # 文档里的占位示例: bos://domain/package/action、bos://custom/my-agent/invoke
    "_workflow",   # ecos 内部 workflow engine 保留域（下划线开头，正则不匹配）
})


def _load_bos_domains_from_standard() -> set[str]:
    """从多个权威来源聚合所有合法 BOS domain：
    1. bos-uri-domain-standard.md — 规范文档
    2. bos-services.yaml — 运行时注册表
    3. BOSROUTE-*.yaml name 字段 — ecos 路由规范声明
    4. DOMAIN-*.yaml — ecos 域节点声明（文件名即域名）
    (2026-09-28 起不再读 bos-pending-registrations.yaml: 待登记清单只追踪积压, 不作合法域来源;
     历史/遗留域登记在 bos-uri-domain-standard.md 的「遗留域」一节)
    6. _EXEMPT_TEST_DOMAINS — 测试/示例豁免域
    """
    domains: set[str] = set()
    domains.update(_EXEMPT_TEST_DOMAINS)

    if BOS_STANDARD.exists():
        text = BOS_STANDARD.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r"`bos://([a-z][a-z0-9_-]+)/?`", text):
            domains.add(m.group(1))
        # 域表形态: `` | `domain` | <数量> | <说明> | `` —— 标准文档**自己的域清单**
        # 用的是这种形态 (不带 bos:// 前缀)。漏读它 ⇒ 凡只在域表里声明的域都会被
        # check_bos_uri_standard 报成「未登记」(2026-12-13 实测: agent-cell / bcos /
        # documents / harness / perception / resident / system 等 10 条假阳性; 其中
        # 多数在 bos-services/BOSROUTE/DOMAIN 里也有, 所以 CI 一直没红 —— 潜伏)。
        # 第 2 列必须是**数字**才认, 避免把 `` | `name` | `desc` | `` 这类表也吸进来。
        for m in re.finditer(r"^\|\s*`([a-z][a-z0-9_-]+)`\s*\|\s*\d+", text, re.MULTILINE):
            domains.add(m.group(1))

    # 运行时注册表 — domain 字段 + URI 路径
    if BOS_SERVICES.exists():
        text = BOS_SERVICES.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r"^\s+domain:\s+([a-z][a-z0-9_-]+)", text, re.MULTILINE):
            domains.add(m.group(1))
        for m in re.finditer(r"bos://([a-z][a-z0-9_-]+)/", text):
            domains.add(m.group(1))

    # BOSROUTE yaml name 字段（`name: bos://<domain>/**`）
    if BOS_ROUTES_DIR.exists():
        for f in BOS_ROUTES_DIR.glob("BOSROUTE-*.yaml"):
            try:
                content = f.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            for m in re.finditer(r"^name:\s+bos://([a-z][a-z0-9_-]+)", content, re.MULTILINE):
                domains.add(m.group(1))

    # DOMAIN-*.yaml 文件名（去掉 DOMAIN- 前缀和 .yaml 后缀即域名）
    if BOS_DOMAINS_DIR.exists():
        for f in BOS_DOMAINS_DIR.glob("DOMAIN-*.yaml"):
            # 文件名格式: DOMAIN-<name>.yaml，name 须为小写
            stem = f.stem[len("DOMAIN-"):]
            if re.match(r"^[a-z][a-z0-9_-]*$", stem):
                domains.add(stem)

    return domains


VALID_DOMAINS = _load_bos_domains_from_standard()


def _parse_simple_yaml(content: str) -> dict:
    """轻量 yaml 解析 — 顶层 key: value，并提升 properties: 块内的字段。

    规则:
    - 顶层 key: value（无缩进）直接写入 result
    - 遇到顶层 ``properties:`` 键时进入 properties 上下文
    - properties 上下文中，``  key: value``（2 空格缩进）的条目也写入 result
    - 遇到下一个顶层键时退出 properties 上下文
    """
    result: dict[str, str] = {}
    in_properties = False
    for line in content.splitlines():
        line_strip = line.rstrip()
        if not line_strip or line_strip.startswith("#"):
            continue

        is_indented = line_strip.startswith("  ") or line_strip.startswith("\t")

        # 顶层键检测（无缩进且含冒号）
        if not is_indented and ":" in line_strip:
            key, _, value = line_strip.partition(":")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key == "properties":
                in_properties = True
                continue
            else:
                in_properties = False
                if key and value:
                    result[key] = value
            continue

        # properties 块内的 2-space 缩进字段
        if in_properties and is_indented and ":" in line_strip:
            # 跳过列表项（"- xxx"）和更深的嵌套
            stripped = line_strip.lstrip()
            if stripped.startswith("- "):
                continue
            key, _, value = stripped.partition(":")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and value:
                # properties 里的值不覆盖顶层已有值
                result.setdefault(key, value)

    return result


# 子类型默认值推断表：subtype → {field: default_value}
_SUBTYPE_DEFAULTS: dict[str, dict[str, str]] = {
    "CockpitTool": {"transport": "stdio", "project": "cockpit"},
    "ForgeTool": {"transport": "stdio", "project": "aetherforge"},
}


def _has_tools_list(content: str) -> bool:
    """判断 yaml 内容是否包含 tools: 列表（聚合节点标志）"""
    for line in content.splitlines():
        stripped = line.rstrip()
        if stripped == "tools:" or stripped.startswith("tools:"):
            return True
    return False


def check_mcp_completeness(workspace: Path):
    """返回 (issues, total, tools, servers)"""
    issues: list[str] = []
    if not MCP_DIR.exists():
        return issues, 0, 0, 0

    seen_tools: dict[str, str] = {}
    seen_servers: dict[str, str] = {}
    total = 0

    for yaml_file in sorted(MCP_DIR.glob("MCPTOOL-*.yaml")):
        total += 1
        try:
            content = yaml_file.read_text(encoding="utf-8")
            data = _parse_simple_yaml(content)
        except Exception as e:
            issues.append(f"{yaml_file.name}: parse error {e}")
            continue

        tool_id = data.get("id", yaml_file.stem)

        # 聚合型节点（tool_count 或 tools 字段存在）代表整个工具集，不检查单工具字段
        if data.get("tool_count") or _has_tools_list(content):
            continue

        # 用子类型默认值填充缺失字段
        subtype = data.get("subtype", "").strip()
        defaults = _SUBTYPE_DEFAULTS.get(subtype, {})
        for field, default in defaults.items():
            data.setdefault(field, default)

        tool_name = data.get("tool_name", "").strip()
        server = data.get("server", "").strip()
        project = data.get("project", "").strip()
        transport = data.get("transport", "").strip()

        if not tool_name:
            issues.append(f"{tool_id}: tool_name empty")
        if not server:
            issues.append(f"{tool_id}: server empty")
        if not project:
            issues.append(f"{tool_id}: project empty")
        if not transport:
            issues.append(f"{tool_id}: transport empty")

        if tool_name:
            if tool_name in seen_tools:
                issues.append(f"{tool_id}: duplicate tool_name {tool_name!r} (also {seen_tools[tool_name]})")
            else:
                seen_tools[tool_name] = tool_id
        # server 不要求全局唯一：一个 server（如 c2g）可以提供多个工具
        if server:
            seen_servers[server] = tool_id

    return issues, total, len(seen_tools), len(seen_servers)


# 不扫: 版本库/依赖与虚拟环境、索引缓存、其他 worktree 与 wip 快照的副本 (同一文件多份, 可能是旧内容)、归档、
#       以及 `_done/` 计划归档 —— 历史计划里引用的域可能从未落地 (实测 `local-ai` 域只出现在
#       `Plans/_done/*.md` 与记录该案的文档; 记录里**刻意不逐字写出该 URI**, 否则会被自己扫出来,
#       见 docs/pitfalls.md「自指假命中」), 而本检查守的是**活** URI 面; 历史/遗留域归
#       `.omo/standards/bos-uri-domain-standard.md` 的「遗留域」一节管 (该节明写「本节只减不增」,
#       不因扫描命中而扩)。
_SKIP_SCAN_PARTS = frozenset(
    {".git", "node_modules", ".venv", "site-packages", ".codebase-memory", ".worktrees", "wip-snapshots", "_archive", "archive", "archived", "_done"}
)


def check_bos_uri_standard(workspace: Path):
    """校验 bos:// URI 引用的 domain 都在标准内, 返回 (issues, domains)"""
    issues: list[str] = []
    domains_seen: set[str] = set()
    if not BOS_STANDARD.exists():
        return issues, domains_seen  # standard not present, skip silently

    # 扫所有 yaml/md 文件里的 bos:// URI
    uri_re = re.compile(r"bos://([a-zA-Z0-9_-]+)/")
    for ext in ("*.yaml", "*.md"):
        for f in workspace.rglob(ext):
            rel = f.relative_to(workspace).parts
            if _SKIP_SCAN_PARTS.intersection(rel):
                continue
            try:
                content = f.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            for m in uri_re.finditer(content):
                domains_seen.add(m.group(1))

    for d in sorted(domains_seen):
        if d not in VALID_DOMAINS and d not in _EXEMPT_TEST_DOMAINS:
            issues.append(f"BOS domain {d!r} not in standard ({sorted(VALID_DOMAINS)})")

    return issues, domains_seen


def main() -> int:
    parser = argparse.ArgumentParser(description="MCP/BOS URI completeness check")
    parser.add_argument("--workspace", default=str(WS), help="workspace root")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--mcp-only", action="store_true", help="only check MCP tools")
    parser.add_argument("--bos-only", action="store_true", help="only check BOS URIs")
    parser.add_argument("--warn", action="store_true",
                        help="exit 0 even when issues found (audit-only mode)")
    args = parser.parse_args()

    ws = Path(args.workspace).resolve()
    mcp_issues, mcp_total, mcp_tools, mcp_servers = check_mcp_completeness(ws)
    bos_issues, bos_domains = check_bos_uri_standard(ws)

    all_issues = []
    if not args.bos_only:
        all_issues.extend(mcp_issues)
    if not args.mcp_only:
        all_issues.extend(bos_issues)

    if args.json:
        import json
        print(json.dumps({
            "mcp": {"total": mcp_total, "tools": mcp_tools, "servers": mcp_servers, "issues": mcp_issues},
            "bos": {"domains": sorted(bos_domains), "issues": bos_issues},
            "passed": not all_issues,
        }, indent=2, ensure_ascii=False))
    else:
        print(f"MCPTOOL 节点: {mcp_total} 个 (工具 {mcp_tools}, server {mcp_servers})")
        print(f"BOS domains:   {len(bos_domains)} 个 ({', '.join(sorted(bos_domains))})")
        print()
        if all_issues:
            print(f"❌ {len(all_issues)} 个问题:")
            for issue in all_issues:
                print(f"   - {issue}")
            if args.warn:
                print()
                print("⚠️  --warn 模式: 视作审计信号, 不阻断 (exit 0)")
                return 0
            # exit code by category
            if any("duplicate" in i for i in all_issues):
                return 2
            if any("not in standard" in i for i in all_issues):
                return 3
            return 1
        else:
            print("✅ 全部 PASS")

    return 0


if __name__ == "__main__":
    sys.exit(main())
