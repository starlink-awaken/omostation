#!/usr/bin/env python3
"""
文档索引自动生成脚本 (Phase 5 of DocGov)

功能:
1. 扫描仓库所有 .md 文件
2. 解析 frontmatter (type: ssot | derived | ephemeral)
3. 检查 SSOT 引用完整性
4. 输出 docs/generated/doc-inventory.md (SSOT 清单)
5. 检测孤立文档 (未被任何 SSOT 引用也未引用任何 SSOT)
6. 检测过期 ephemeral 文档

用法:
  python3 bin/ssot/generate-docs-index.py [--check] [--json]
  --check: 有异常时 exit 1 (用于 CI)
  --json:  额外输出 JSON 格式到 stdout

SSOT: docs/generated/doc-gov-framework.md (本脚本的行为由该框架定义)
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

# --- 配置 ---
# 产物 docs/generated/doc-inventory.md 是入库文档 ⇒ 落 code_root；CI 在
# doc-gov-check.yml:26,29 直接跑本脚本且从不设 WORKSPACE_ROOT。
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from repo_root import code_root

ROOT = code_root()
DOCS_DIR = ROOT / "docs"
GENERATED_DIR = DOCS_DIR / "generated"
OUTPUT_FILE = GENERATED_DIR / "doc-inventory.md"
OMO_DIR = ROOT / ".omo"
GITMODULES = ROOT / ".gitmodules"

# 忽略路径
IGNORE_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    ".worktrees",
    "archive-*",
    "kos",
    ".pytest_cache",
    ".ruff_cache",
    # 工具产物/镜像目录: gitignore 的本地快照与 subtree 镜像, 非治理文档面
    ".codebase-memory",
    ".subtrees",
}
IGNORE_FILES = {"LAYER-INDEX.md"}  # 由其他脚本生成

SSOT_LIFESPAN_DAYS = 180
EPHEMERAL_LIFESPAN_DAYS = 90
# ephemeral 文档的终态（契约 `.omo/standards/doc-ssot-contract.md`：「一次性文档 frontmatter
# 写 `type: ephemeral` + `status: completed`（完成后）」）。只认 archived 会让 39 份已完成
# 的 ephemeral 文档永远停在「未判」一侧。
EPHEMERAL_TERMINAL_STATUSES = frozenset({"archived", "completed"})

GOVERNANCE_REGISTRY = ROOT / ".omo" / "_truth" / "registry" / "document-governance.yaml"

_REVIEW_DAYS_CACHE: list[tuple[re.Pattern, int]] | None = None


def _gitglob_to_regex(pattern: str) -> re.Pattern:
    """git glob 语义: `*` 不跨 `/`, `**` 跨目录。"""
    out: list[str] = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def registered_review_days() -> list[tuple[re.Pattern, int]]:
    """从 `document-governance.yaml` 读「surface → review_days」注册口径。

    复审节奏的 SSOT 是那份 registry (`doc-governance-check` 用的就是它)。本脚本此前
    硬编码 180 天, 与注册值冲突: `.omo/_knowledge/**` 注册为 **365** 天, 硬编码 180
    会把整个知识面成批误判成过期 (2026-12-21 实测 9 份卡线, 其中 4 份还会在一周内
    陆续越界)。读不到 registry 时回落 180, 不静默改判。
    """
    global _REVIEW_DAYS_CACHE
    if _REVIEW_DAYS_CACHE is not None:
        return _REVIEW_DAYS_CACHE
    out: list[tuple[re.Pattern, int]] = []
    try:
        import yaml
    except ImportError:
        _REVIEW_DAYS_CACHE = out
        return out
    if GOVERNANCE_REGISTRY.is_file():
        try:
            for doc in yaml.safe_load_all(GOVERNANCE_REGISTRY.read_text(encoding="utf-8")):
                if not isinstance(doc, dict):
                    continue
                for surface in doc.get("surfaces") or []:
                    try:
                        days = int(surface.get("review_days"))
                    except (TypeError, ValueError):
                        continue
                    for pattern in surface.get("patterns") or []:
                        out.append((_gitglob_to_regex(str(pattern)), days))
        except Exception:  # 注册表损坏时回落硬编码, 不抛
            out = []
    _REVIEW_DAYS_CACHE = out
    return out


def review_days_for(path: str) -> int:
    """该文档按注册 surface 的复审天数; 未落在任何 surface 时回落 180。"""
    for rx, days in registered_review_days():
        if rx.fullmatch(path):
            return days
    return SSOT_LIFESPAN_DAYS


def should_ignore(path: Path) -> bool:
    """检查路径是否在忽略列表中 —— 按**仓内相对**路径匹配。

    匹配必须相对 ROOT：用绝对路径的 parts 会让 `.worktrees` 这条规则命中 worktree
    自身的所在地 (`<root>/.worktrees/<session>/...`)，于是本脚本在 worktree 里
    扫到 **0 份**、印 `合规问题: 0` + PASS —— 与「缺输入 ⇒ PASS 的空绿」同族。
    """
    try:
        parts = path.relative_to(ROOT).parts
    except ValueError:
        parts = path.parts
    for part in parts:
        if part in IGNORE_DIRS:
            return True
        for pattern in IGNORE_DIRS:
            if "*" in pattern and part.startswith(pattern.rstrip("*")):
                return True
    return False


def parse_frontmatter(content: str) -> dict:
    """解析 YAML frontmatter (简化版，仅支持 key: value)"""
    fm = {}
    if not content.startswith("---"):
        return fm
    end = content.find("---", 3)
    if end == -1:
        return fm
    block = content[3:end].strip()
    for line in block.splitlines():
        if ":" in line:
            key, _, val = line.partition(":")
            fm[key.strip()] = val.strip().strip('"').strip("'")
    return fm


def scan_md_files() -> list[dict]:
    """扫描所有 .md 文件并提取元数据"""
    results = []
    for md in ROOT.rglob("*.md"):
        if should_ignore(md):
            continue
        rel = md.relative_to(ROOT)
        if rel.name in IGNORE_FILES:
            continue
        try:
            content = md.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        fm = parse_frontmatter(content)
        stat = md.stat()
        mtime = datetime.fromtimestamp(stat.st_mtime)
        results.append(
            {
                "path": str(rel),
                "type": fm.get("type", "untyped"),
                "source": fm.get("source", ""),
                "owner": fm.get("owner", ""),
                "status": fm.get("status", ""),
                "lifecycle": fm.get("lifecycle", ""),
                "last_updated": fm.get("last_updated", ""),
                "last-reviewed": fm.get("last-reviewed", ""),
                "mtime": mtime.isoformat()[:10],
                "size": stat.st_size,
                "lines": content.count("\n") + 1,
                "md5": hashlib.md5(content.encode()).hexdigest(),
            }
        )
    return results


def fix_missing_metadata(files: list[dict], owner: str, date: str) -> int:
    """--fix 模式: 对 type: ssot 缺 owner / 缺 last_updated+last-reviewed 的文档,
    在 frontmatter 块内追加缺失键 (文本级最小 diff, 不重排文件)。
    返回修复的文件数。判定与 check_compliance 完全一致。"""
    fixed = 0
    for f in files:
        if f["type"] != "ssot":
            continue
        need_owner = not f["owner"]
        need_date = not (f["last_updated"] or f.get("last-reviewed"))
        if not need_owner and not need_date:
            continue
        path = ROOT / f["path"]
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if not content.startswith("---"):
            continue
        end = content.find("---", 3)
        if end == -1:
            continue
        block = content[3:end]
        additions = []
        if need_owner:
            additions.append(f"owner: {owner}")
        if need_date:
            additions.append(f"last-reviewed: {date}")
        # 块末尾补齐换行, 追加缺失键, 保持原键序不动
        if block and not block.endswith("\n"):
            block += "\n"
        block += "\n".join(additions) + "\n"
        path.write_text(content[:3] + block + content[end:], encoding="utf-8")
        fixed += 1
    return fixed


def classify_files(rules: list[dict], owner: str, date: str) -> tuple[int, dict[str, int]]:
    """--classify 模式: 按目录规则给 UNTYPED 文档批量写 type[/status]。
    ssot 类同时补 owner/last-reviewed (与 --fix 同口径), 单次操作完成,
    避免跑全局 --fix 弄脏子模块工作区。
    规则匹配: 路径以 dir + '/' 开头 (目录边界), 最长前缀优先。
    返回 (修复文件数, {规则: 命中数})。"""
    files = scan_md_files()
    ordered = sorted(rules, key=lambda r: len(r.get("dir", "")), reverse=True)
    fixed = 0
    stats: dict[str, int] = {}
    for f in files:
        if f["type"] != "untyped":
            continue
        rule = next(
            (r for r in ordered if f["path"].startswith(r.get("dir", "").rstrip("/") + "/")),
            None,
        )
        if rule is None:
            continue
        new_type = rule.get("type", "")
        if new_type not in ("ssot", "derived", "ephemeral"):
            print(f"[doc-index --classify] 跳过非法 type: {rule}")
            continue
        additions = [f"type: {new_type}"]
        status = rule.get("status", "")
        if status:
            additions.append(f"status: {status}")
        if new_type == "ssot":
            # 与 --fix 同口径: 已有 owner/date 不重复写 (避免重复键)
            if not f.get("owner"):
                additions.append(f"owner: {owner}")
            if not (f.get("last_updated") or f.get("last-reviewed")):
                additions.append(f"last-reviewed: {date}")
        path = ROOT / f["path"]
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if content.startswith("---"):
            end = content.find("---", 3)
            if end == -1:
                continue
            block = content[3:end]
            if block and not block.endswith("\n"):
                block += "\n"
            block += "\n".join(additions) + "\n"
            path.write_text(content[:3] + block + content[end:], encoding="utf-8")
        else:
            # 无 frontmatter: 新建块 (与正文间空行分隔)
            fm = "---\n" + "\n".join(additions) + "\n---\n\n"
            path.write_text(fm + content, encoding="utf-8")
        fixed += 1
        key = f"{rule['dir']} -> {new_type}" + (f" ({status})" if status else "")
        stats[key] = stats.get(key, 0) + 1
    return fixed, stats


def check_compliance(files: list[dict]) -> list[str]:
    """合规检查，返回问题列表"""
    issues = []
    now = datetime.now()

    for f in files:
        path = f["path"]

        # 1. SSOT 类型必须有 owner 和 last_updated
        if f["type"] == "ssot":
            if not f["owner"]:
                issues.append(f"[SSOT-NO-OWNER] {path}: SSOT 缺少 owner")
            # last_updated 或 last-reviewed 均可满足保鲜要求
            has_date = f["last_updated"] or f.get("last-reviewed")
            if not has_date:
                issues.append(f"[SSOT-NO-DATE] {path}: SSOT 缺少 last_updated 或 last-reviewed")
            else:
                # 龄用 **frontmatter 的日期**算, 不用 mtime: mtime 是检出时刻,
                # 干净检出上恒等于「今天」⇒ 这条判据结构性恒不响 (1784 份 SSOT 实测
                # 两种基准都得 0, 但 mtime 基准在旧检出上会整片假红、在新检出上整片假绿)。
                try:
                    updated = datetime.strptime(has_date, "%Y-%m-%d")
                    # `lifecycle: history` 是冻结的历史记录 (P45 审计标记的 archived
                    # phase closeout / 历史决策): 内容不再变更, 套复审 SLA 是自相矛盾的 ——
                    # 周期戳只会像日期农场一样集体越界。同一口径早已在
                    # `bin/ssot/doc-governance-check.py` 的 stale_review 判定里生效。
                    #
                    # 天数取**注册口径** (`document-governance.yaml` 的 surface review_days),
                    # 不用硬编码: 注册值是复审节奏的 SSOT, 硬编码 180 与 `.omo/_knowledge/**`
                    # 的 365 冲突, 会把知识面成批误判 (2026-12-21 实测 9 份卡线)。
                    review_days = review_days_for(path)
                    if (now - updated).days > review_days and f.get("lifecycle") != "history":
                        issues.append(
                            f"[SSOT-STALE] {path}: SSOT {has_date} 未更新 (>{review_days}天)"
                        )
                except ValueError:
                    pass

        # 2. derived 类型必须有 source
        if f["type"] == "derived" and not f["source"]:
            issues.append(f"[DERIVED-NO-SOURCE] {path}: derived 类型缺少 source")

        # 3. ephemeral 过期检测 (终态见 EPHEMERAL_TERMINAL_STATUSES)
        if f["type"] == "ephemeral" and f["status"] not in EPHEMERAL_TERMINAL_STATUSES:
            if f["last_updated"]:
                try:
                    updated = datetime.strptime(f["last_updated"], "%Y-%m-%d")
                    if (now - updated).days > EPHEMERAL_LIFESPAN_DAYS:
                        issues.append(f"[EPHEMERAL-EXPIRED] {path}: ephemeral 已过期 (>{EPHEMERAL_LIFESPAN_DAYS}天)")
                except ValueError:
                    pass

        # 4. 所有文档建议声明 type
        if f["type"] == "untyped":
            issues.append(f"[UNTYPED] {path}: 未声明 type (建议添加 frontmatter)")

    # 排序: 入参顺序来自 `ROOT.rglob`, 而 readdir 顺序是**文件系统相关**的 ——
    # 不排序的话同一份内容在 macOS 与 Linux 会产出不同的 `## 合规问题` 列表,
    # 跟踪产物 `doc-inventory.md` 与 CI 的「索引是否最新」就永远对不上
    # (2026-12-15 实测: CI 报 327+/327-, 逐行文字相同、只是顺序不同)。
    return sorted(issues)


def submodule_paths() -> list[str]:
    """`.gitmodules` 声明的子模块路径 (仓内相对)。"""
    if not GITMODULES.exists():
        return []
    out = subprocess.run(
        ["git", "config", "-f", str(GITMODULES), "--get-regexp", "path"],
        capture_output=True, text=True, cwd=ROOT, check=False,
    ).stdout
    return [line.split(None, 1)[1].strip() for line in out.strip().splitlines() if line.strip()]


def index_scope(files: list[dict]) -> tuple[list[dict], int]:
    """本索引的面 = **父仓自有文档**; 返回 (入索引的, 因属子模块而排除的份数)。

    `projects/<sub>/` 是子仓, 各有自己的治理与索引 (债
    DOC-INDEX-SCAN-SURFACE-DEPENDS-ON-SUBMODULE-INIT 选项①)。更硬的一条理由:
    子模块**是否检出是可选检出状态**, 而本产物是**跟踪**的 —— 把它放进来, 产物
    内容就随检出形态变 (实测同一份代码 5180 份 vs 5078 份; CI 的 `doc-gov-check`
    不检子模块 ⇒ 那条 `git status` 比对只是从「恒响」变成「看谁生成」)。
    """
    subs = submodule_paths()
    keep: list[dict] = []
    dropped = 0
    for f in files:
        if any(f["path"] == s or f["path"].startswith(s + "/") for s in subs):
            dropped += 1
        else:
            keep.append(f)
    return keep, dropped


def count_unmeasured_ephemeral(files: list[dict]) -> int:
    """ephemeral 面里**过期判据读不到日期**的份数 (判不了, 不是合规)。

    过期判据只读 `last_updated`。加 `last-reviewed` 兜底会把命中从 8 抬到 231,
    其中多数落在只靠**目录位置**表达归档的面上 —— 那需要先定「归档」判据
    (债 DOC-INDEX-EPHEMERAL-FRESHNESS-FIELD-MISMATCH), 本函数**不改判定语义**,
    只把「缺字段 ⇒ 静默跳过」变成显式读数 (缺字段报「未测」, 不报通过)。
    """
    return sum(
        1
        for f in files
        if f["type"] == "ephemeral"
        and f["status"] not in EPHEMERAL_TERMINAL_STATUSES
        and not f["last_updated"]
    )


def find_orphans(files: list[dict]) -> list[str]:
    """查找孤立文档 (无 SSOT 引用关系)"""
    ssot_paths = {f["path"] for f in files if f["type"] == "ssot"}
    referenced = set()
    for f in files:
        if f["source"]:
            referenced.add(f["path"])
    orphans = []
    for f in files:
        if f["type"] == "untyped" and f["path"] not in ssot_paths and f["path"] not in referenced:
            orphans.append(f["path"])
    # 同 `check_compliance`: 排序, 否则产出随 readdir 顺序漂移
    return sorted(orphans)


def generate_inventory(files: list[dict], issues: list[str], orphans: list[str]) -> str:
    """生成 doc-inventory.md

    输出必须是**可复现**的: 不写运行时刻, 也不写检出时刻 (mtime), **也不写 git
    提交日** —— 前两者每次运行/检出都变; 提交日则会在「任何一次提交碰到被索引的
    文件」时变(本仓 1695 份 SSOT, 几乎必然), 二者都让 `doc-gov-check.yml` 那个
    `git status --porcelain` 型比对永远报警 (2026-12-15 实测: 提交版停在
    2026-09-24, 每次重生成差 2232+/2799-), 真漂移被噪声淹掉。
    文档自身的日期在各自 frontmatter (`last_updated` / `last-reviewed`) 里, 索引
    不再复制一份会漂移的副本。
    """
    ssots = [f for f in files if f["type"] == "ssot"]
    deriveds = [f for f in files if f["type"] == "derived"]
    ephemerals = [f for f in files if f["type"] == "ephemeral"]
    untyped = [f for f in files if f["type"] == "untyped"]

    lines = [
        "# 文档索引 (自动生成)",
        "",
        f"> 总文档数: {len(files)}",
        "> 本文件由 `bin/ssot/generate-docs-index.py` 自动维护，不要手动编辑。",
        "",
        "## 统计",
        "",
        "| 类型 | 数量 |",
        "|------|------|",
        f"| SSOT | {len(ssots)} |",
        f"| derived | {len(deriveds)} |",
        f"| ephemeral | {len(ephemerals)} |",
        f"| untyped | {len(untyped)} |",
        "",
        "## SSOT 清单",
        "",
        "| 路径 | Owner | 行数 |",
        "|------|-------|------|",
    ]
    for f in sorted(ssots, key=lambda x: x["path"]):
        lines.append(f"| {f['path']} | {f['owner'] or '-'} | {f['lines']} |")

    lines += ["", "## 派生文档", "", "| 路径 | Source | 同步时间 |", "|------|--------|----------|"]
    for f in sorted(deriveds, key=lambda x: x["path"]):
        lines.append(f"| {f['path']} | {f['source'] or '-'} | {f['last_updated'] or '-'} |")

    if ephemerals:
        lines += ["", "## 一次性文档", "", "| 路径 | 状态 | 创建日期 |", "|------|------|----------|"]
        for f in sorted(ephemerals, key=lambda x: x["path"]):
            lines.append(f"| {f['path']} | {f['status'] or '-'} | {f['last_updated'] or '-'} |")

    if issues:
        lines += ["", f"## 合规问题 ({len(issues)})", ""]
        for i in issues:
            lines.append(f"- {i}")

    if orphans:
        lines += ["", f"## 孤立文档 ({len(orphans)})", "", "> 未声明 type，也不引用任何 SSOT。", ""]
        for o in orphans[:50]:  # 限制输出量
            lines.append(f"- {o}")
        if len(orphans) > 50:
            lines.append(f"- ... 和另外 {len(orphans) - 50} 个文档")

    return "\n".join(lines) + "\n"


def canonical_warning_paths() -> set[tuple[str, int]]:
    """Read the authoritative tracked-scope warning decision, never infer a waiver.

    Only stale_review warnings that the canonical checker actually accepted under
    its existing registered budget may be reconciled. Other index findings and
    unknown paths remain blocking. Missing/failed/malformed evidence is a failure.
    """
    result = subprocess.run(
        [sys.executable, str(ROOT / "bin/ssot/doc-governance-check.py"),
         "--scope", "tracked", "--no-new-warnings", "--json"],
        cwd=ROOT, capture_output=True, text=True, timeout=120,
    )
    if result.returncode != 0:
        raise ValueError(f"canonical document governance failed (exit {result.returncode})")
    report = json.loads(result.stdout)
    if not isinstance(report, dict):
        raise ValueError("canonical document governance report is not an object")
    baseline = report.get("warning_baseline")
    summary = report.get("summary")
    findings = report.get("findings")
    if (
        report.get("ok") is not True
        or report.get("scope") != "tracked"
        or report.get("no_new_warnings") is not True
        or report.get("strict") is not False
        or not isinstance(report.get("files_scanned"), int)
        or report["files_scanned"] <= 0
        or not isinstance(report.get("surfaces"), int)
        or report["surfaces"] <= 0
        or not isinstance(summary, dict)
        or summary.get("errors") != 0
        or not isinstance(baseline, dict)
        or baseline.get("configured") is not True
        or baseline.get("mode") != "no-new-warnings"
        or baseline.get("policy") != "no-new-warnings"
        or baseline.get("ok") is not True
        or baseline.get("violations") != []
        or baseline.get("expired") != []
        or baseline.get("unbaselined") != []
        or baseline.get("over_budget") != []
        or not isinstance(findings, list)
        or any(not isinstance(f, dict) or f.get("severity") == "error" for f in findings)
        or summary.get("warnings") != sum(f.get("severity") == "warning" for f in findings)
    ):
        raise ValueError("canonical document governance decision missing, incomplete or not accepted")
    matched = set()
    for finding in findings:
        if finding.get("rule") != "stale_review" or finding.get("severity") != "warning":
            continue
        path = finding.get("path")
        evidence = finding.get("evidence")
        if not isinstance(path, str) or not isinstance(evidence, str):
            raise ValueError("malformed canonical stale_review finding")
        threshold = re.fullmatch(r"age=\d+d threshold=(\d+)d", evidence)
        if not threshold:
            raise ValueError(f"malformed canonical stale_review evidence: {path}")
        matched.add((path, int(threshold.group(1))))
    return matched


def reconcile_governed_staleness(blocking: list[str], warnings: set[tuple[str, int]]) -> tuple[list[str], list[str]]:
    """Keep unmatched dates and non-staleness defects hard; report accepted warnings."""
    remaining, accepted = [], []
    for issue in blocking:
        m = re.fullmatch(r"\[SSOT-STALE\] (.+): SSOT \d{4}-\d{2}-\d{2} 未更新 \(>(\d+)天\)", issue)
        if m and (m.group(1), int(m.group(2))) in warnings:
            accepted.append(issue)
        else:
            remaining.append(issue)
    return remaining, accepted


def main():
    parser = argparse.ArgumentParser(description="文档索引生成器")
    parser.add_argument("--check", action="store_true", help="合规检查模式，有问题时 exit 1")
    parser.add_argument("--strict", action="store_true", help="严格模式 (UNTYPED 等软信号也计入失败)")
    parser.add_argument("--respect-governance-baseline", action="store_true",
                        help="CI: 仅核对已被 canonical no-new-warnings 接受的精确 stale_review warning")
    parser.add_argument("--json", action="store_true", help="输出 JSON 格式")
    parser.add_argument("--fix", action="store_true",
                        help="自愈模式: 批量补 type:ssot 缺失的 owner/last-reviewed (文本级最小 diff)")
    parser.add_argument("--classify", metavar="RULES",
                        help="批量分类模式: 按规则 YAML 给 UNTYPED 文档写 type[/status] (ssot 同时补 owner/date; 需 pyyaml)")
    parser.add_argument("--owner", default="governance-team", help="--fix 模式补写的 owner 值")
    parser.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"),
                        help="--fix 模式补写的 last-reviewed 日期 (默认今天)")
    args = parser.parse_args()
    if args.respect_governance_baseline and (not args.check or args.strict or args.fix or args.classify):
        parser.error("--respect-governance-baseline requires --check without --strict/--fix/--classify")

    if args.classify:
        try:
            import yaml  # noqa: F401  -- 仅 --classify 需要 (一次性治理操作)
        except ImportError:
            print("[doc-index --classify] 需要 pyyaml: uv run --with pyyaml python3 bin/ssot/generate-docs-index.py --classify <rules>")
            return 2
        rules_path = Path(args.classify)
        rules_doc = yaml.safe_load(rules_path.read_text(encoding="utf-8")) or {}
        rules = rules_doc.get("rules") or []
        if not rules:
            print(f"[doc-index --classify] 规则文件无 rules 列表: {rules_path}")
            return 2
        fixed, stats = classify_files(rules, args.owner, args.date)
        print(f"[doc-index --classify] 分类 {fixed} 个文件")
        for key, n in sorted(stats.items(), key=lambda kv: -kv[1]):
            print(f"  {key}: {n}")
        # 分类后重扫验证: 硬阻塞应维持 0
        files2, _ = index_scope(scan_md_files())
        hard_after = [i for i in check_compliance(files2) if not i.startswith("[UNTYPED]")]
        print(f"[doc-index --classify] 剩余硬阻塞 {len(hard_after)}")
        for i in hard_after[:10]:
            print(f"  残留: {i[:110]}")
        untyped_after = sum(1 for f in files2 if f["type"] == "untyped")
        print(f"[doc-index --classify] UNTYPED 剩余 {untyped_after}")
        return 0

    if args.fix:
        files = scan_md_files()
        fixed = fix_missing_metadata(files, args.owner, args.date)
        # 修复后重扫验证: 硬阻塞应归零 (仅统计本轮判定范围)
        files2, _ = index_scope(scan_md_files())
        hard_after = [i for i in check_compliance(files2) if not i.startswith("[UNTYPED]")]
        print(f"[doc-index --fix] 修复 {fixed} 个文件; 剩余硬阻塞 {len(hard_after)}")
        for i in hard_after[:10]:
            print(f"  残留: {i[:110]}")
        return 0

    files = scan_md_files()
    indexed, sub_docs = index_scope(files)
    issues = check_compliance(indexed)
    orphans = find_orphans(indexed)
    # --check 是只读验证：不写产物、不建目录。否则本地跑一次 --check 就重写跟踪的
    # docs/generated/doc-inventory.md，把生成态扫进交付 commit (AGENTS.md §7
    # 「生成态会被交付动作扫进 commit」)。--json 同理 (它只是把同一份 issues 打印出来)。
    if not args.check:
        GENERATED_DIR.mkdir(parents=True, exist_ok=True)

    # 生成 Markdown 报告 (前置 date-free frontmatter, 满足 doc-lifecycle lint;
    # derived 类型必须带 source 以通过 check_compliance [DERIVED-NO-SOURCE])
    report = generate_inventory(indexed, issues, orphans)
    if not report.startswith("---"):
        report = (
            "---\n"
            "type: derived\n"
            "lifecycle: generated\n"
            "owner: governance-team\n"
            "source: bin/ssot/generate-docs-index.py\n"
            "---\n\n"
        ) + report

    if not args.check:
        OUTPUT_FILE.write_text(report, encoding="utf-8")
        print(f"[doc-index] 扫描 {len(indexed)} 个 MD 文件 → {OUTPUT_FILE}")
    else:
        print(f"[doc-index] 扫描 {len(indexed)} 个 MD 文件 (只读检查, 未写产物)")
    print(
        f"[doc-index] SSOT: {sum(1 for f in indexed if f['type'] == 'ssot')}, "
        f"derived: {sum(1 for f in indexed if f['type'] == 'derived')}, "
        f"ephemeral: {sum(1 for f in indexed if f['type'] == 'ephemeral')}, "
        f"untyped: {sum(1 for f in indexed if f['type'] == 'untyped')}"
    )
    print(f"[doc-index] 合规问题: {len(issues)}, 孤立文档: {len(orphans)}")
    # 索引面 = 父仓自有文档 (子模块各自治理)。这句话必须打出来: 否则「总文档数」
    # 少掉子模块那部分时, 读者无从判断是刻意还是漏扫。
    print(
        f"[doc-index] 索引面: 父仓 {len(indexed)} 份"
        + (f" (另有子模块 {sub_docs} 份**不入本索引**, 由各子仓自管)" if sub_docs else "")
    )
    unmeasured = count_unmeasured_ephemeral(indexed)
    if unmeasured:
        # 与「计数含观察者」「缺输入 ⇒ PASS 的空绿」同族: 判不了的要说判不了,
        # 否则「合规问题: N」会被读成「其余都合规」。
        print(
            f"[doc-index] 另有 {unmeasured} 份 ephemeral 无 last_updated —— 过期判据**未判定**"
            " (不等于合规; 加 last-reviewed 兜底需先定「归档」判据, 见债 DOC-INDEX-EPHEMERAL-FRESHNESS-FIELD-MISMATCH)"
        )

    if args.json:
        print(
            json.dumps(
                {
                    "total": len(files),
                    "by_type": {
                        "ssot": sum(1 for f in files if f["type"] == "ssot"),
                        "derived": sum(1 for f in files if f["type"] == "derived"),
                        "ephemeral": sum(1 for f in files if f["type"] == "ephemeral"),
                        "untyped": sum(1 for f in files if f["type"] == "untyped"),
                    },
                    "issues": issues,
                    "orphan_count": len(orphans),
                    "scan_surface": {
                        "parent_repo": len(indexed),
                        "submodules": sub_docs,
                        "submodules_checked_out": [p for p in submodule_paths() if (ROOT / p / ".git").exists()],
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
        )

    if args.check:
        # --strict: 全量问题 (含 UNTYPED 软信号) 均阻塞; 非 strict: 仅硬合规问题阻塞,
        # UNTYPED 只报告不判 FAIL (与 --help 语义一致)。
        blocking = issues if args.strict else [i for i in issues if not i.startswith("[UNTYPED]")]
        soft_skipped = len(issues) - len(blocking)
        accepted = []
        if args.respect_governance_baseline:
            try:
                blocking, accepted = reconcile_governed_staleness(blocking, canonical_warning_paths())
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                print(f"[doc-index] FAIL: canonical warning policy could not be verified: {exc}", file=sys.stderr)
                sys.exit(1)
            for issue in accepted:
                print(f"[canonical-warning] {issue}")
            print(f"[doc-index] {len(accepted)} exact stale_review warnings accepted by registered policy; remain review debt")
        if blocking:
            for issue in blocking:
                print(f"[blocking] {issue}")
            print(f"\n[doc-index] FAIL: {len(blocking)} 个合规问题")
            sys.exit(1)
        if soft_skipped:
            print(f"[doc-index] PASS ({soft_skipped} 个 UNTYPED 软信号已报告但不阻塞; 用 --strict 纳入判定)")
        else:
            print("[doc-index] PASS")


if __name__ == "__main__":
    main()
