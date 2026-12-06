#!/usr/bin/env python3
"""Guard for the runtime projection plane (P74 stage 2, P71 类 A 复发拦截).

Verifies that:
  1. Every canonical path declared in .omo/_truth/registry/runtime-projections.yaml
     exists in the workspace.
  2. Each declared projection is parseable YAML or JSON.
  3. Every legacy alias is either absent or equal to the canonical content
     (consistency check; allows cosmetic divergence but flags size mismatch).
  4. A projection whose `generator` names a script owned by a service declares a
     live writer: if that service is `enabled: false`, the projection is reported
     as `writer_disabled` (observe-only unless the projection sets
     `require_writer: true`).

Exit code: 0 when the registry is consistent, 1 otherwise. JSON output to stdout.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path, PurePosixPath

import yaml

WORKSPACE = Path(__file__).resolve().parents[2]
REGISTRY = WORKSPACE / ".omo/_truth/registry/runtime-projections.yaml"
SERVICES_REGISTRY = WORKSPACE / ".omo/_truth/registry/services.yaml"
CRON_REGISTRY = WORKSPACE / ".omo/cron/registry.yaml"
GENERATOR_SCRIPT_RE = re.compile(r"([\w./-]+\.(?:py|sh))")


def load_projection_registry() -> dict[str, dict[str, str]]:
    if not REGISTRY.exists():
        raise SystemExit(f"runtime-projections registry missing: {REGISTRY}")
    documents = [doc for doc in yaml.safe_load_all(REGISTRY.read_text(encoding="utf-8")) if doc]
    for document in documents:
        if isinstance(document, dict) and "projections" in document:
            raw = document.get("projections") or {}
            if not isinstance(raw, dict):
                return {}
            normalized: dict[str, dict[str, str]] = {}
            for name, payload in raw.items():
                if isinstance(payload, dict):
                    state = str(payload.get("state") or "active").strip().lower()
                    if state not in {"active", "pending", "deprecated"}:
                        state = "active"
                    normalized[str(name)] = {
                        "canonical": str(payload.get("canonical") or ""),
                        "legacy": str(payload.get("legacy") or ""),
                        "lane": str(payload.get("lane") or ""),
                        "generator": str(payload.get("generator") or ""),
                        "state": state,
                        # true ⇒ 写手停用即阻断 (缺省 false = observe-only)。
                        # 缺省不阻断是照 AGENTS.md §7「新判据缺省 observe-only,
                        # 升级由注册表内容决定」的先例。
                        "require_writer": bool(payload.get("require_writer")),
                    }
            return normalized
    raise SystemExit(f"runtime-projections registry has no projections document: {REGISTRY}")


def load_script_writers() -> dict[str, dict[str, object]]:
    """脚本名 -> 写者清单 (services 的 program.entrypoint + cron 命令)。

    **必须以脚本为键把所有写者并起来看** —— 同一个脚本可能同时被多处引用。
    实证: `bin/gac/anomaly-detector.py` 既是 `services.yaml` 里一个
    `enabled: false` 的 service 的 entrypoint, 又是活跃 cron `anomaly-alert-daily`
    的命令; 只按 service 判会造出一条假阳性。同 `docs/pitfalls.md`「核对声明↔接线
    必须以 tool 路径为键, 并把命令字段当语料」。

    缺席/不可解析一律略过该来源 (fail-open): services.yaml 是机器面声明,
    缺它时任何结论都不可信。
    """
    writers: dict[str, dict[str, object]] = {}

    def _entry(script: str) -> dict[str, object]:
        return writers.setdefault(PurePosixPath(str(script)).name, {"services": [], "cron": []})

    if SERVICES_REGISTRY.is_file():
        try:
            docs = [
                d
                for d in yaml.safe_load_all(SERVICES_REGISTRY.read_text(encoding="utf-8"))
                if isinstance(d, dict)
            ]
        except yaml.YAMLError:
            docs = []
        services = (docs[-1].get("services") or []) if docs else []
        for svc in services:
            if not isinstance(svc, dict):
                continue
            # `entrypoint` 挂在 `program:` 下 (services.yaml 的形状), 不在顶层。
            program = svc.get("program")
            entrypoint = program.get("entrypoint") if isinstance(program, dict) else svc.get("entrypoint")
            if entrypoint:
                _entry(entrypoint)["services"].append(
                    {"entrypoint": str(entrypoint), "enabled": bool(svc.get("enabled"))}
                )

    if CRON_REGISTRY.is_file():
        try:
            jobs = (yaml.safe_load(CRON_REGISTRY.read_text(encoding="utf-8")) or {}).get("jobs") or []
        except yaml.YAMLError:
            jobs = []
        for job in jobs:
            if not isinstance(job, dict) or job.get("status", "active") != "active":
                continue
            cmd = str(job.get("command") or "")
            for token in GENERATOR_SCRIPT_RE.findall(cmd):
                _entry(token)["cron"].append(str(job.get("name") or ""))
            # 批承载 (2026-12-06 调度面分层复活): active 批条目 (.sh) 的批内脚本
            # 同为活跃写者。两级数据源: ① registry `steps` 字段 (声明化, CI 可用);
            # ② 宿主批脚本 run_step 语料 (存在时补充, 覆盖 steps 未收录的 step)。
            # 只看 command 字面会把批承载写手 (anomaly-detector 等) 全部判死。
            batch = GENERATOR_SCRIPT_RE.search(cmd)
            batch_src = ""
            if batch and batch.group(1).endswith(".sh"):
                try:
                    batch_src = (WORKSPACE / batch.group(1)).read_text(
                        encoding="utf-8", errors="replace"
                    )
                except OSError:
                    batch_src = ""
            corpus = "\n".join(str(s) for s in (job.get("steps") or [])) + "\n" + batch_src
            if corpus.strip():
                for token in GENERATOR_SCRIPT_RE.findall(corpus):
                    _entry(token)["cron"].append(f"{job.get('name') or 'batch'}::step")
    return writers


def probe_writer(generator: str, writers: dict[str, dict[str, object]]) -> dict[str, object]:
    """generator 点名的脚本**没有任何在跑的写者** ⇒ 报 writer_disabled。

    「在跑」= 有 `enabled: true` 的 service 条目, 或有 `status: active` 的 cron 条目。
    对不上任何写者 (写手在仓外 / 是 omo 子命令 / 纯手工) 一律**不判** —— 那属于
    `RUNTIME-PROJECTIONS-GENERATOR-SHAPE-MIXED` 讲的「generator 形状不可解析」,
    不在本判据内, 强行判会造假阳性。

    背景: `docs/pitfalls.md` 已用手写 grep 记过「cross-domain-trend 全仓无调用者」
    (2026-11-13) —— 本判据把那次手工发现变成常驻检查。
    """
    match = GENERATOR_SCRIPT_RE.search(generator or "")
    if not match:
        return {"checked": False}
    record = writers.get(PurePosixPath(match.group(1)).name)
    if record is None:
        return {"checked": False}
    live = any(s["enabled"] for s in record["services"]) or bool(record["cron"])
    return {
        "checked": True,
        "live": live,
        "services": record["services"],
        "cron": record["cron"],
    }


def probe(path_str: str) -> dict[str, object]:
    """探测 canonical 落点 —— **state 写面** (ADR-0456), 不是检出。

    registry 里 `canonical` 声明的是 state 写面 (`state_root()/.omo/state/runtime/**`),
    与 `repo_root.projection_read()` 的读侧语义一致; 旧实现探 `WORKSPACE / path`
    (检出), 于是即便写方按 ADR-0456 落在 state 根, 本守卫也永远看不见 ——
    2026-12-01 实测: 两条写手已落 state 根, 守卫仍报 canonical_missing。
    未声明 profile 时 `state_root() == code_root()`, 读数与旧实现逐字节相同。
    """
    if not path_str:
        return {"path": "", "exists": False, "kind": "missing", "size": 0}
    sys.path.insert(0, str(WORKSPACE / "bin" / "lib"))
    from repo_root import state_root  # noqa: E402

    path = Path(state_root()) / path_str
    if not path.exists():
        return {"path": path_str, "exists": False, "kind": "missing", "size": 0}
    size = path.stat().st_size
    kind = "unknown"
    if path.suffix in {".yaml", ".yml"}:
        try:
            list(yaml.safe_load_all(path.read_text(encoding="utf-8")))
            kind = "yaml-ok"
        except yaml.YAMLError as exc:
            kind = f"yaml-error:{exc}"
    elif path.suffix == ".json":
        try:
            json.loads(path.read_text(encoding="utf-8"))
            kind = "json-ok"
        except json.JSONDecodeError as exc:
            kind = f"json-error:{exc}"
    elif path.suffix == ".md":
        kind = "markdown"
    return {"path": path_str, "exists": True, "kind": kind, "size": size}


def main() -> int:
    parser = argparse.ArgumentParser(description="Runtime projection plane guard")
    parser.add_argument("--json", action="store_true", help="emit JSON report")
    parser.add_argument(
        "--advisory",
        action="store_true",
        help="只报告不阻断 (exit 0); 供 ci-check-runner 登记为 advisory 用",
    )
    args = parser.parse_args()

    registry = load_projection_registry()
    writers = load_script_writers()
    findings: list[dict[str, object]] = []
    ok = True

    for name, payload in registry.items():
        state = payload.get("state", "active")
        # 写手存活性**独立于** canonical 是否存在, 且必须先于下面的
        # canonical_missing / canonical_pending 分支 —— 那两条会 `continue`。
        writer = probe_writer(payload["generator"], writers)
        if writer.get("checked") and writer.get("live") is False:
            required = bool(payload.get("require_writer"))
            findings.append(
                {
                    "severity": "halt" if required else "warn",
                    "projection": name,
                    "kind": "writer_disabled",
                    "generator": payload["generator"],
                    "services": writer["services"],
                    "cron": writer["cron"],
                    "require_writer": required,
                }
            )
            if required:
                ok = False
        canonical = probe(payload["canonical"])
        if not canonical["exists"]:
            if state == "pending":
                findings.append(
                    {
                        "severity": "info",
                        "projection": name,
                        "kind": "canonical_pending",
                        "path": payload["canonical"],
                    }
                )
                continue
            ok = False
            findings.append(
                {
                    "severity": "halt",
                    "projection": name,
                    "kind": "canonical_missing",
                    "path": payload["canonical"],
                }
            )
            continue
        if isinstance(canonical["kind"], str) and canonical["kind"].startswith(("yaml-error", "json-error")):
            ok = False
            findings.append(
                {
                    "severity": "halt",
                    "projection": name,
                    "kind": "canonical_parse_error",
                    "path": payload["canonical"],
                    "detail": canonical["kind"],
                }
            )
        if payload["legacy"]:
            legacy = probe(payload["legacy"])
            if legacy["exists"] and legacy["size"] != canonical["size"]:
                findings.append(
                    {
                        "severity": "warn",
                        "projection": name,
                        "kind": "legacy_size_drift",
                        "canonical_path": payload["canonical"],
                        "legacy_path": payload["legacy"],
                        "canonical_size": canonical["size"],
                        "legacy_size": legacy["size"],
                    }
                )
    report = {
        "ok": ok,
        "projection_count": len(registry),
        "findings": findings,
    }

    if args.json:
        json.dump(report, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        status = "OK" if ok else "FAIL"
        print(f"[{status}] omo-state-projection-guard: {len(registry)} projections, {len(findings)} findings")
        for finding in findings:
            print(f"  [{finding['severity']}] {finding['kind']}: {finding}")

    return 0 if (ok or args.advisory) else 1


if __name__ == "__main__":
    raise SystemExit(main())
