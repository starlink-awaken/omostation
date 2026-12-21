#!/usr/bin/env python3
"""日志轮转 — 可观测性 P1.2 (design: docs/observability-unified-architecture.md).

轮转分散的 launchd 守护日志 (此前无 logrotate/RotatingFileHandler, 无限增长).
规则:
  - 超过 --max-bytes (默认 5MB) 的文件 → 轮转 (保留 --keep 份 .1/.2/...)
  - 保留份数 (--keep, 默认 3)
  - 轮转 = 历史份 rename 链 (log.1 → log.2 → ...) + 当前份 copytruncate (复制到 log.1 后原地截断)
    当前份不能 rename: launchd 守护的 StandardOutPath 在进程启动时打开一次, rename 后进程继续写
    旧 inode, 下一轮删掉 .N 即写进已删除文件 → 日志不可见 (agent-tick-daemon 2026-09-28 实测)。
    launchd 以 O_APPEND 打开, 截断后进程从 0 续写, 与 logrotate copytruncate 语义一致。

用法:
  python3 bin/ssot/log-rotate.py --dry-run     # 只看不动
  python3 bin/ssot/log-rotate.py               # 执行轮转
  python3 bin/ssot/log-rotate.py --max-bytes 10485760 --keep 5
"""

from __future__ import annotations

import argparse
import os
import shutil
import time
from pathlib import Path

HOME = Path.home()
WORKSPACE = Path(__file__).resolve().parents[2]

# 已知日志路径 (launchd StandardOut/ErrorPath + 守护输出)
LOG_PATHS = [
    HOME / ".agora" / "logs",
    WORKSPACE / ".omo" / "_delivery",
    # 2026-09-28: .omo/_delivery 直属无 .log, 日志全在子目录, 非递归 glob 漏掉
    # resident-orchestrator/daemon.log (18.75MB, 超 5MB 阈值 3.7 倍, 2026-09-15 起
    # 持续增长而从不轮转 —— --dry-run 曾报 "0 over 5242880 bytes")。
    # 此处**只补这一个目录**, 不改成 rglob: /tmp 同在 LOG_PATHS 内, rglob 会扫到
    # 并发 agent 的 worktree/scratchpad (101 个文件), 且 .omo/_delivery 下的
    # 追加式账本 (*.jsonl) 会被 --daily 按 mtime 轮转清零。详见下方 SKIP_NAMES。
    WORKSPACE / ".omo" / "_delivery" / "resident-orchestrator",
    # 2026-09-29: T16-02 shadow 报出的 3 个 uncovered(log) 目录, 纳入扫描面。
    # 三个目录各含 cron.log (~200KB) + watermark.json (去重状态)。后者当前
    # 不匹配任何 LOG_PATTERN (.json 不在列), 但已在 log-surfaces.yaml 登记为
    # class=state 做防御 —— 若日后有人往 LOG_PATTERNS 加 *.json, 它不会被动到。
    WORKSPACE / ".omo" / "_delivery" / "event-ingest",
    WORKSPACE / ".omo" / "_delivery" / "perception-inbox",
    WORKSPACE / ".omo" / "_delivery" / "personal-signals",
    # T16-02 AC03: 第四目录仍只扫直属 pattern 匹配。events.jsonl 按 state 排除;
    # 隐藏日志仅在注册表精确文件路径登记 class=log 时放行, 目录登记不能放行。
    WORKSPACE / ".omo" / "_delivery" / "agent-workflows",
    WORKSPACE / ".omo" / "_log",
    WORKSPACE / "runtime" / "logs",
    HOME / ".local" / "state" / "omostation",
    HOME / ".omostation" / "logs",
    Path("/tmp"),
]

LOG_PATTERNS = ("*.log", "*.out.log", "*.err.log", "*.jsonl", "*.err")
# T9-01 ②: 裸 .err (launchd StandardErrorPath) 此前不匹配任何 pattern —
# 旧错误无限累积并被误读为当前问题 (2026-08-08 Xcode 路径旧错案)
SKIP_NAMES = {
    "agora-events.json",
    "agora-proxy-services.json",
    "agora-audit.db",
    # 2026-09-28: 追加式账本不是日志 —— 轮转 = copytruncate = 清零 = 证据链丢失。
    # receipts.jsonl 随新增的 resident-orchestrator 目录进入扫描范围, 必须排除。
    # 同族账本 (未纳入本 LOG_PATHS, 故暂无暴露, 一并登记以防将来被加进来):
    #   .omo/_delivery/agent-workflows/events.jsonl   workflow 事件账本
    #   .omo/_delivery/ingress/value-evidence.jsonl  BET 价值证据
    #   .omo/_delivery/observability/events.jsonl
    # T16-02 起: 追加式账本的分类权威已迁至 .omo/_truth/registry/log-surfaces.yaml
    # (schema: log-surfaces/v1, 按**路径**登记 class=state)。此处仅作历史兜底, 且按
    # 文件名匹配本就脆弱 —— 同名不同路径挡不住。
    "receipts.jsonl",
}


def _fallback_state_paths() -> set[Path]:
    """始终保护四条已确认账本, 不推断其他文件的分类。"""
    protected: set[Path] = set()
    for relative in (
        ".omo/_delivery/agent-workflows/events.jsonl",
        ".omo/_delivery/resident-orchestrator/receipts.jsonl",
        ".omo/_delivery/ingress/value-evidence.jsonl",
        ".omo/_delivery/observability/events.jsonl",
    ):
        target = WORKSPACE / relative
        protected.add(target)
        try:
            protected.add(target.resolve())
        except OSError:
            pass
    return protected


def _load_log_surfaces() -> dict:
    """T16-02: 读日志面分类注册表 (schema: log-surfaces/v1, ADR-0458).

    返回 state 排除路径、未覆盖日志目录、分类计数与 shadow 报告用的文件/目录集合。
    四条已确认账本的精确路径始终受保护, 不因有效注册表漏登记而解除。
    注册表缺失、坏 YAML 或语义无效时普通日志仍走历史规则;
    分类集合和计数保持为空, 不把安全保护冒充注册表分类。
    """
    import yaml

    reg = WORKSPACE / ".omo" / "_truth" / "registry" / "log-surfaces.yaml"
    state_paths: set[Path] = _fallback_state_paths()
    classified_files: set[Path] = set()
    classified_dirs: set[Path] = set()
    registered_log_files: set[Path] = set()
    registered_projection_files: set[Path] = set()
    uncovered: list[Path] = []
    counts = {"log": 0, "state": 0, "projection": 0}
    if not reg.is_file():
        return {"state_paths": _fallback_state_paths(), "uncovered_logs": uncovered, "counts": counts,
                "classified_files": classified_files, "classified_dirs": classified_dirs,
                "registered_log_files": registered_log_files,
                "registered_projection_files": registered_projection_files,
                "registry": str(reg), "registry_present": False}
    try:
        # 本仓注册表惯例是「frontmatter + markdown body」= 多文档 YAML (safe_load 会报
        # "expected a single document")。schema 在 frontmatter 文档、surfaces 在正文
        # 文档, 故合并全部 dict 文档后再取。
        merged: dict = {}
        for doc in yaml.safe_load_all(reg.read_text(encoding="utf-8")):
            if isinstance(doc, dict):
                merged.update(doc)
        data = merged
        surfaces = data.get("surfaces")
        if (
            data.get("schema") != "log-surfaces/v1"
            or not isinstance(surfaces, list)
            or not surfaces
            or any(
                not isinstance(item, dict)
                or not isinstance(item.get("path"), str)
                or not item["path"].strip()
                or "\x00" in item["path"]
                or not isinstance(item.get("class"), str)
                or item["class"] not in {"log", "state", "projection"}
                for item in surfaces
            )
        ):
            raise ValueError("invalid log-surfaces/v1 registry")
    except Exception:  # noqa: BLE001 — 注册表坏掉不得阻断轮转, 但也不能假装有分类
        return {"state_paths": _fallback_state_paths(), "uncovered_logs": uncovered, "counts": counts,
                "classified_files": classified_files, "classified_dirs": classified_dirs,
                "registered_log_files": registered_log_files,
                "registered_projection_files": registered_projection_files,
                "registry": str(reg), "registry_present": False}
    for item in data.get("surfaces") or []:
        if not isinstance(item, dict):
            continue
        raw, cls = item.get("path"), item.get("class")
        if not isinstance(raw, str) or not raw or not isinstance(cls, str):
            continue
        counts[cls] = counts.get(cls, 0) + 1
        p = Path(raw)
        target = p if p.is_absolute() else (WORKSPACE / p)
        if cls in {"log", "state", "projection"}:
            # 只供 shadow 报告: 文件登记仅匹配本身, 目录登记仅匹配直属候选,
            # 不扩大非递归扫描面, 也不改变 state 排除或轮转资格。
            classified = classified_dirs if target.is_dir() else classified_files
            classified.add(target)
            try:
                classified.add(target.resolve())
            except OSError:
                pass
        if cls in {"log", "projection"} and not target.is_dir():
            # 隐藏文件例外只认精确文件登记, 不继承父目录 class=log。
            # 同一实体若还登记为 projection, 也不能凭 log 例外进入候选。
            registered = registered_log_files if cls == "log" else registered_projection_files
            registered.add(target)
            try:
                registered.add(target.resolve())
            except OSError:
                pass
        if cls == "state":
            # 同时登记原始与 resolve 后的路径: 若 WORKSPACE 本身是软链(仓库迁移 /
            # 挂载 / 容器 bind), 扫描出的 p.resolve() 会是真路径而注册表里是软链路径,
            # 二者不相等 → 排除**静默失效**。两种形态都收, 该失效形态即被根除。
            state_paths.add(target)
            try:
                state_paths.add(target.resolve())
            except OSError:
                pass
        elif cls == "log" and target.is_dir():
            # 登记为可轮转但所在目录不在 LOG_PATHS → 非递归 glob 扫不到
            scanned = {base.resolve() for base in LOG_PATHS if base.is_dir()}
            if target.resolve() not in scanned:
                uncovered.append(target)
    return {"state_paths": state_paths, "uncovered_logs": uncovered, "counts": counts,
            "classified_files": classified_files, "classified_dirs": classified_dirs,
            "registered_log_files": registered_log_files,
            "registered_projection_files": registered_projection_files,
            "registry": str(reg), "registry_present": True}


def _unclassified_candidates(candidates: list[Path], surfaces: dict) -> list[Path]:
    """从实际候选中列出未分类路径; 仅作 shadow 报告, 不参与轮转决策。"""
    files = surfaces["classified_files"]
    dirs = surfaces["classified_dirs"]
    unclassified = []
    for p in candidates:
        try:
            resolved = p.resolve()
        except OSError:
            resolved = p
        if (
            p not in files
            and resolved not in files
            and p.parent not in dirs
            and resolved.parent not in dirs
        ):
            unclassified.append(p)
    return sorted(set(unclassified))


def _candidate_files() -> tuple[list[Path], list[Path]]:
    """返回 (候选, 被 state 排除)。T16-02 起 state 排除为**路径级**且可观测。"""
    surfaces = _load_log_surfaces()
    state_paths = surfaces["state_paths"]
    registered_log_files = surfaces["registered_log_files"]
    registered_projection_files = surfaces["registered_projection_files"]
    out: list[Path] = []
    excluded: list[Path] = []
    for base in LOG_PATHS:
        if not base.is_dir():
            continue
        for pattern in LOG_PATTERNS:
            for p in base.glob(pattern):
                # T16-02: 注册表 class=state 的路径硬性排除 (按路径, 不按文件名)。
                # **必须排在 SKIP_NAMES 之前** —— 否则被旧的文件名规则先拦下的文件
                # 永远不会走到这里, --dry-run 会报 "0 state excluded" 而实际是靠
                # 旧规则挡住的, 使报告与真实防护来源不符 (实测 receipts.jsonl 即如此)。
                try:
                    resolved = p.resolve()
                except OSError:
                    resolved = p
                if resolved in state_paths or p in state_paths:
                    excluded.append(p)
                    continue
                if p.name.startswith(".") and (
                    (p not in registered_log_files and resolved not in registered_log_files)
                    or p in registered_projection_files
                    or resolved in registered_projection_files
                ):
                    continue
                if p.name in SKIP_NAMES:
                    continue
                out.append(p)
    # 去重 (可能有重叠 glob)
    return sorted(set(out)), sorted(set(excluded))


def _rotate_one(path: Path, keep: int, dry_run: bool) -> bool:
    size = path.stat().st_size
    if size == 0:
        return False
    # rename 链: log.keep-1 → 删; log.N → log.N+1; log → log.1
    for i in range(keep - 1, 0, -1):
        src = path.with_name(f"{path.name}.{i}")
        dst = path.with_name(f"{path.name}.{i + 1}")
        if src.exists():
            if dry_run:
                print(f"  [dry-run] {src.name} -> {dst.name}")
            else:
                dst.unlink(missing_ok=True)
                src.rename(dst)
    if dry_run:
        print(f"  [dry-run] {path.name} ({size} bytes) -> {path.name}.1")
    else:
        dst = path.with_name(f"{path.name}.1")
        dst.unlink(missing_ok=True)
        shutil.copyfile(path, dst)
        os.truncate(path, 0)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-bytes", type=int, default=5 * 1024 * 1024, help="轮转阈值 (默认 5MB)")
    parser.add_argument("--keep", type=int, default=3, help="保留份数 (默认 3)")
    parser.add_argument(
        "--daily",
        action="store_true",
        help="按天轮转模式: 跨天 (mtime 非今日) 的日志即使未超阈值也轮转 (T9-01 ②)",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    candidates, excluded_state = _candidate_files()
    surfaces = _load_log_surfaces()
    over = [p for p in candidates if p.stat().st_size > args.max_bytes]
    if args.daily:
        today = time.strftime("%Y-%m-%d", time.localtime())
        stale_daily = [
            p
            for p in candidates
            if p not in over
            and p.stat().st_size > 0
            and time.strftime("%Y-%m-%d", time.localtime(p.stat().st_mtime)) != today
        ]
        over = over + stale_daily
    print(f"log-rotate: {len(candidates)} candidate(s), {len(over)} over {args.max_bytes} bytes")
    # T16-02: 排除必须可见, 不允许像旧 SKIP_NAMES 那样静默生效
    reg = surfaces["registry"]
    state_flag = "present" if surfaces["registry_present"] else "ABSENT(精确账本保护 + SKIP_NAMES)"
    print(
        f"log-rotate: log-surfaces {state_flag} "
        f"(log={surfaces['counts'].get('log', 0)} "
        f"state={surfaces['counts'].get('state', 0)} "
        f"projection={surfaces['counts'].get('projection', 0)})"
    )
    print(f"log-rotate: {len(excluded_state)} state surface(s) excluded from rotation")
    for p in excluded_state:
        print(f"  exclude(state): {p}")
    if args.dry_run:
        unclassified = _unclassified_candidates(candidates, surfaces)
        print(
            f"log-rotate: {len(unclassified)} unclassified candidate(s) "
            f"(shadow; rotation eligibility unchanged)"
        )
        for p in unclassified:
            print(f"  unclassified: {p}")
    if surfaces["uncovered_logs"]:
        print(
            f"log-rotate: {len(surfaces['uncovered_logs'])} registered log dir(s) NOT scanned "
            f"(非递归 glob 的覆盖面缺口, ADR-0457 同族)"
        )
        for p in surfaces["uncovered_logs"]:
            print(f"  uncovered(log): {p}")
    rotated = 0
    for p in over:
        print(f"  rotate: {p} ({p.stat().st_size} bytes)")
        if _rotate_one(p, args.keep, args.dry_run):
            rotated += 1
    print(f"log-rotate: {'[dry-run] ' if args.dry_run else ''}{rotated} rotated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
