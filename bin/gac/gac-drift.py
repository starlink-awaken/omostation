#!/usr/bin/env python3
"""GaC 治理即代码 — drift 检测器 (ADR-0106, 阶段 2/4, 机制 4).

动态一致性机制 4 (drift 检测): 注册表声明 vs 实际执行/状态.

静态 drift (本脚本, 文件系统 + 配置层面):
  - target 存在检查 (规则声明的 target 文件在不在)
  - executor 合法检查 (executor 字段引用的通道在 EXECUTOR_ENUM)
  - ssot_pointer drift (forbid_copy_in 扫描: SSOT 值是否被复制到禁止位置)
    ← 治 health 分三处不一致病根 (CR-ENG-SSOT-POINTER-01)

动态 drift (阶段 1 hook 绑定后补): hook/MCP/gate 实际注册了哪些规则.

用法:
  python3 bin/gac/gac-drift.py              # drift 检测, exit 0=无 drift, 1=有 drift
  python3 bin/gac/gac-drift.py --gate       # CI gate (drift 则 fail)
  python3 bin/gac/gac-drift.py --report     # 详细

对标: gac-validate.py (规则结构) + evidence-smoke.py (BOS resolve drift).
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[2]
REGISTRY = WORKSPACE / ".omo" / "_truth" / "registry" / "governance-checks.yaml"

# 已知执行通道 (和 governance-checks.yaml::gac.schema.executor_enum 对齐)
EXECUTOR_ENUM = {
    "hook_pre_edit",
    "hook_post",
    "ci_gate",
    "omo_audit",
    "mcp_tool",
    "mof_validate",
    "mof_audit",
    "evidence_smoke",
    "radar_cron",
    "gc_cron",
    "gac_local_gate",
    "foundry_cron",  # ADR-0220: 独立 launchd daily, 破自指死循环
    "sweep_index_cli",  # ADR-0373 C5: bin/sweep/sweep_index.py 5 源对齐
}

# severity 推导 (宪法 Wave 2, ADR-0171): 抽取共享 bin/gac/gac_severity.py (code-review #1 DRY)
import sys as _sys

_sys.path.insert(0, str(WORKSPACE / "bin"))
from gac_severity import derive_severity

_sys.path.insert(0, str(WORKSPACE / "bin" / "lib"))
from input_absence import unchecked_submodule  # noqa: E402


def load_gac_rules(path: Path) -> list[dict]:
    """加载 governance-checks.yaml::gac.rules (多文档 strip frontmatter)."""
    import yaml

    docs = [d for d in yaml.safe_load_all(path.read_text(encoding="utf-8")) if d]
    if not docs:
        return []
    main = docs[-1]
    return main.get("gac", {}).get("rules", [])


def check_target_exists(rule: dict) -> list[str]:
    """target 文件存在检查 (静态 drift: 声明的 target 文件在不在)."""
    drifts: list[str] = []
    target = rule.get("target", "")
    if not target:
        return drifts
    # target 格式: "path::field" / "path" / "描述 (含空格括号)"
    path_part = target.split("::")[0].split(" (")[0]
    # 跳过非路径 target (描述性/外部/通配/裸文件名), 详见 _is_pathlike_target
    if not _is_pathlike_target(path_part):
        return drifts
    # glob 模式 (含 * ? [) 不检查具体存在 (匹配多文件)
    if any(c in path_part for c in "*?["):
        return drifts
    fpath = WORKSPACE / path_part
    # 运行时/生成态面: 存在性取决于本机或生成步骤, 静态检查不适用 (见 _is_runtime_plane)
    if _is_runtime_plane(path_part):
        return drifts
    # 运行时派生面 (gitignored _derived 等) 存在性取决于本地生成, 静态检查不适用
    if _is_excluded(fpath):
        return drifts
    # 目标落在**已声明但未检出的子模块**里 (干净检出 / claim 快速路径) ⇒ 实现不在这棵树,
    # 属「输入没备齐」而非漂移。判据复用 bin/lib/input_absence.py (单一实现)。
    # 用**严口径** `unchecked_submodule`: 宽口径的 `input_absent` 会对任何
    # `projects/<name>/...` 判缺席, 于是 `projects/does-not-exist-xyz/x` 这类
    # 根本不是子模块的真失效 target 会被静默放过 (2026-12-14 由
    # tests/test_gac_drift_indexed_rule.py 当场抓到)。
    if unchecked_submodule(path_part, WORKSPACE):
        return drifts
    if not fpath.exists():
        drifts.append(f"{rule['id']}: target 文件不存在 {path_part}")
    return drifts


def check_executor_valid(rule: dict) -> list[str]:
    """executor 合法检查 (executor 字段引用的通道在 EXECUTOR_ENUM)."""
    drifts: list[str] = []
    for ex in rule.get("executor", []):
        if ex not in EXECUTOR_ENUM:
            drifts.append(f"{rule['id']}: executor '{ex}' 不在已知通道 {sorted(EXECUTOR_ENUM)}")
    return drifts


# drift 扫描排除目录 (依赖/历史面/缓存/运行时派生面; 这些 hardcode 合法, 非活文档)
EXCLUDE_DIRS = {
    ".venv",
    "node_modules",
    ".git",
    "__pycache__",
    ".mypy_cache",
    "_archive",
    "_knowledge",
    "_delivery",
    "_log",  # 历史面/交付面 (记录当时值合法)
    "_derived",  # 运行时派生面 (ADR-0377 G11): m4-health.json 等本地生成产物, fresh checkout 必然缺失
}


def _is_excluded(fpath: Path) -> bool:
    """文件是否在排除目录 (依赖/历史面; hardcode 合法)."""
    try:
        parts = fpath.relative_to(WORKSPACE).parts
    except ValueError:
        return True
    return any(p in EXCLUDE_DIRS for p in parts)


# 运行时/生成态面 (存在性取决于本机或生成步骤, 不是静态属性)
RUNTIME_PLANE_PREFIXES = (
    ".omo/state/",  # ADR-0456 B5: system.yaml 已摘库, 由 materialize-system-state.py
    # 从 .omo/goals + .omo/tasks 派生; .gitignore:316 ⇒ fresh checkout 按构造不存在
)


def _is_runtime_plane(path_part: str) -> bool:
    """target 是否指向运行时/生成态面 (存在性不可静态判定).

    2026-12-08 实证: 本机有 `.omo/state/system.yaml`、干净检出没有 ⇒ 不豁免就是
    **判据对环境敏感** (本地 0 drift / CI 报 1 条), 已由新接入的 CI 阻断步当场抓到。
    """
    return path_part.startswith(RUNTIME_PLANE_PREFIXES)


# 非路径 target 的前缀 (外部/运行时面, 本仓不存在对应文件)
_NON_PATH_PREFIXES = ("~", "$", "http", "sha256", "kos::")


def _is_pathlike_target(path_part: str) -> bool:
    """target 的 path 段是否是一个可按文件系统判存在的仓内路径.

    旧判据是 `startswith((".", "/", "projects"))` —— 白名单漏掉了
    `bin/` `docs/` `tests/` `runtime/` 等顶段, 于是这些 target 永不被检查
    (2026-12-08 实测: 90 条规则里 10 条落在盲区, 其中
    `CR-COMMIT-LLM-ASSIST -> bin/gac/commit-assist.py` 已失效)。
    新判据改为「排除法」: 只跳过可辨识的非路径形状 ——
    含空格/通配符、外部前缀、以及**不含 `/` 的裸文件名**
    (如 `governance-checks.yaml::gac.rules vs ...` 的 path 段, 那是描述不是路径)。
    """
    if not path_part:
        return False
    if " " in path_part or any(c in path_part for c in "*?["):
        return False
    if path_part.startswith(_NON_PATH_PREFIXES):
        return False
    if not path_part.startswith("/") and "/" not in path_part:
        return False
    return True


def check_ssot_drift(rule: dict) -> list[str]:
    """ssot_pointer drift: forbid_copy_in 活文档是否复制了 target field 值.

    检测 SSOT 规则违反 (机制 4 核心): 规则声明值不复制, 但活文档硬编码了值.
    排除: 依赖 (.venv/node_modules) + 历史面 (_knowledge/_delivery, 记录当时值合法) + 指针引用.
    """
    drifts: list[str] = []
    if rule.get("check_type") != "ssot_pointer":
        return drifts
    target = rule.get("target", "")
    if "::" not in target:
        return drifts
    field = target.split("::", 1)[1]
    forbid = rule.get("forbid_copy_in", [])
    if not forbid:
        return drifts

    # 搜 field + 数字 (YAML key 冒号 only; 排除 Python = 赋值 / 字典 ["] / 属性 . — 多是代码示例假阳性).
    # (?<![\[\.]) lookbehind 排除字典/属性访问; : 只 YAML key (排除 = Python 赋值).
    pattern = re.compile(rf"(?<![\[\.]){re.escape(field)}\s*:\s*\d")
    # 反引号代码跨度 (inline code span) 内的匹配一律不算 —— 那是「展示格式/快照内容」,
    # 不是把当前值复制进正文。实测 docs/superpowers/specs/2026-10-07-brief-null-shape-consumer.md
    # 为说明测试夹具写了 `health_score: 46`(钉在 #4671 的历史快照), 被本尺误报三次。
    code_span = re.compile(r"`[^`\n]*`")

    for glob_pattern in forbid:
        for fpath in WORKSPACE.glob(glob_pattern):
            if not fpath.is_file() or _is_excluded(fpath):
                continue
            try:
                content = fpath.read_text(encoding="utf-8")
            except OSError:
                continue
            # 反引号代码跨度整体挖掉, 剩下的才是正文 —— 挖完再匹配, 位置不回算
            # (本函数只上报文件相对路径, 不需要列号).
            content = code_span.sub("", content)
            for match in pattern.finditer(content):
                # 排除指针引用 (上下文含 _ref/见/see/指向/SSOT/system.yaml; +80 覆盖同行 SSOT 注释)
                start = max(0, match.start() - 40)
                ctx = content[start : match.end() + 80]
                if any(
                    kw in ctx
                    for kw in [
                        "_ref",
                        "见 ",
                        "see ",
                        "指向",
                        "指针",
                        "SSOT",
                        "system.yaml",
                    ]
                ):
                    continue  # 指针引用, 合法
                drifts.append(
                    f"{rule['id']}: SSOT drift — {fpath.relative_to(WORKSPACE)} 复制了 {field} 值 "
                    f"(违反 SSOT, 应改指针引用 system.yaml)"
                )
    return drifts


def check_indexed_drift(rule: dict) -> list[str]:
    """indexed 规则 drift: source_ref 指向的文件是否存在, 规则 ID 是否在源文件中找到.

    检测 GaC indexed 条目与 source_ref 真值文件之间的漂移.
    不比较字段值 (enforcement 等), 只验证:
    1. source_ref 文件存在
    2. 规则 ID 在源文件中能找到 (rule_id 字符串匹配)
    """
    drifts: list[str] = []
    source_type = rule.get("source_type", "native")
    if source_type != "indexed":
        return drifts

    source_ref = rule.get("source_ref", "")
    if not source_ref:
        drifts.append(f"{rule['id']}: indexed 规则缺少 source_ref")
        return drifts

    # 解析 source_ref: "path::field" 格式
    ref_parts = source_ref.split("::")
    ref_path_str = ref_parts[0]
    ref_path = WORKSPACE / ref_path_str

    if not ref_path.exists():
        drifts.append(f"{rule['id']}: source_ref 文件不存在 {ref_path_str}")
        return drifts

    # 检查规则 ID 是否在源文件中出现
    try:
        content = ref_path.read_text(encoding="utf-8")
    except OSError:
        return drifts

    rule_id = rule.get("id", "")
    # ADR-0374: legacy_index 规则 (id 形如 CR-*-SSOT) 自身就是 SSOT 索引名,
    # 不是源文件中的某条具体 rule. 因此 source_ref 存在 + 可解析 即视为对齐.
    # 老逻辑: rule_id in content (literal string match) — 对索引规则永远 False.
    is_ssot_index_rule = rule_id.endswith("-SSOT") or rule.get("check_type") == "legacy_index"
    if rule_id and rule_id not in content and not is_ssot_index_rule:
        drifts.append(f"{rule['id']}: 规则 ID 在 source_ref ({ref_path_str}) 中未找到 — 可能已重命名或删除")

    return drifts


def _record_drift_vitality(
    rule_drift_results: dict[str, bool],
    rules: list[dict],
) -> None:
    """Record per-rule vitality entries after drift scan (BET-Y1Q2-T6-01)."""
    import importlib.util

    tracker_path = WORKSPACE / "bin" / "gac" / "rule-vitality-tracker.py"
    if not tracker_path.exists():
        return
    try:
        spec = importlib.util.spec_from_file_location("rule_vitality_tracker", str(tracker_path))
        if spec is None or spec.loader is None:
            return
        tracker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tracker)
    except Exception:
        return

    enforcement_map: dict[str, str] = {}
    for r in rules:
        enforcement_map[r["id"]] = r.get("enforcement", "required")

    for rule_id, has_drift in rule_drift_results.items():
        try:
            tracker.record_vitality(
                rule_id,
                "gac-drift",
                violated=has_drift,
                enforcement=enforcement_map.get(rule_id, "required"),
            )
        except Exception:
            pass


def main() -> int:
    args = sys.argv[1:]
    gate_mode = "--gate" in args
    report_mode = "--report" in args
    json_mode = "--json" in args

    if not REGISTRY.exists():
        print(f"❌ 注册表不存在: {REGISTRY}")
        return 1

    rules = load_gac_rules(REGISTRY)

    all_drifts: list[str] = []
    red_drifts: list[str] = []  # 宪法 Wave 2 (ADR-0171): red rule drift 优先修
    gray_drifts: list[str] = []
    rule_drift_results: dict[str, bool] = {}
    for rule in rules:
        sev = derive_severity(rule)
        rule_drifts = []
        rule_drifts.extend(check_target_exists(rule))
        rule_drifts.extend(check_executor_valid(rule))
        rule_drifts.extend(check_ssot_drift(rule))
        rule_drifts.extend(check_indexed_drift(rule))
        rule_drift_results[rule["id"]] = len(rule_drifts) > 0
        for d in rule_drifts:
            tagged = f"[{sev.upper()}] {d}"
            all_drifts.append(tagged)
            (red_drifts if sev == "red" else gray_drifts).append(tagged)

    _record_drift_vitality(rule_drift_results, rules)

    # JSON 模式 (阶段 4 仪表盘/cron 数据源): 输出 JSON, 跳过人读 print
    if json_mode:
        import json

        print(
            json.dumps(
                {
                    "rules": len(rules),
                    "drifts": all_drifts,
                    "drift_count": len(all_drifts),
                    "red_drifts": red_drifts,
                    "gray_drifts": gray_drifts,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        _strict_js = os.environ.get("GAC_DRIFT_STRICT") == "1"
        _blk_js = red_drifts if not _strict_js else (red_drifts + gray_drifts)
        return 1 if (gate_mode and _blk_js) else 0  # GAC_DRIFT_STRICT=1 gray 也 blocking

    rel = REGISTRY.relative_to(WORKSPACE)
    print(f"=== GaC drift 检测 ({rel}) ===")
    print(f"规则数: {len(rules)}")

    if all_drifts:
        print(
            f"\n⚠️  发现 {len(all_drifts)} 处 drift (🔴 red: {len(red_drifts)} blocking, 🟡 gray: {len(gray_drifts)} warn-only):"
        )
        if red_drifts:
            print("  🔴 red rule drift (优先修, 阻塞规则声明失效):")
            for d in red_drifts:
                print(f"    - {d}")
        if gray_drifts:
            print("  🟡 gray rule drift (审计规则声明失效):")
            for d in gray_drifts:
                print(f"    - {d}")
    else:
        print("✅ GaC drift 检测通过 (0 drift)")

    if report_mode:
        print("\n规则 target/executor 明细:")
        for r in rules:
            tgt = r.get("target", "")[:60]
            print(f"  - {r['id']}: target={tgt} executor={r.get('executor')}")

    _strict = os.environ.get("GAC_DRIFT_STRICT") == "1"  # code-review #4: gray 也 blocking (CI 可选)
    _blocking = red_drifts if not _strict else (red_drifts + gray_drifts)
    if gate_mode and _blocking:
        return 1  # 默认仅 red blocking; GAC_DRIFT_STRICT=1 gray 也 blocking
    return 0


if __name__ == "__main__":
    sys.exit(main())
