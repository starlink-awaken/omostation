#!/usr/bin/env python3
"""CI 平面可观测性检测器 (ADR-0379 E-3).

基于 .omo/_truth/registry/ci-surfaces.yaml SSOT 检查 CI 平面健康:

0. missing-tool (error) — SSOT 登记的工具文件不存在 (死登记).
1. unregistered-check (error) — workflows / sgf-policy 中执行的 check 类工具
   未在 SSOT 登记 (新增检查未登记 = CI 面 drift).
2. gate-parity (error) — sgf-policy gate 命令引用的工具未在 SSOT 登记.
3. orphan-script (warn) — bin/**/check-*.py 存在但未接线到任何 workflow/gate,
   且未在 SSOT 显式登记 status: orphan. (扫描面 2026-12-10 从 scripts/ 改成 bin/**:
   scripts/ 早在 #1839 就整体迁走, 旧面一个 check-*.py 都没有 ⇒ 该 warn 空转)
4. overlap (warn) — 同一 tool 在 2+ 个 workflow 执行且未在 also_in 声明 (重复计算嫌疑).
5. double-trigger (error) — workflow 用 `on: [push, pull_request]` 无 main 分支限制,
   PR 分支每个 push 跑两遍 (E-4 根因).

用法:
  python3 bin/gac/check-ci-surfaces.py           # 人类可读报告
  python3 bin/gac/check-ci-surfaces.py --json    # JSON (healthcheck/仪表盘)
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[2]
CI_SURFACES = WORKSPACE / ".omo" / "_truth" / "registry" / "ci-surfaces.yaml"
WORKFLOWS_DIR = WORKSPACE / ".github" / "workflows"
SGF_POLICY = WORKSPACE / "projects" / "ecos" / "src" / "ecos" / "ssot" / "mof" / "m1" / "governance" / "sgf-policy.yaml"

# check 类工具路径前缀 (非 check 的 util/install/setup 不算 CI 检查面)
CHECK_PREFIX = (
    "scripts/check-",
    "bin/gac/",
    "bin/ssot/",
    "bin/mof/",
    "bin/adr/",
    "bin/sweep/",
)

# 已知故意 double-trigger 豁免 (无 main 分支限制但确有意义的) — 默认空, 只允许显式登记
DOUBLE_TRIGGER_EXEMPT = set()


def _load_yaml(path: Path) -> dict:
    import yaml

    if not path.exists():
        return {}
    try:
        docs = [d for d in yaml.safe_load_all(path.read_text(encoding="utf-8")) if d]
    except Exception:
        return {}
    return docs[-1] if docs else {}


def _workflow_triggers(text: str) -> list[str]:
    """提取 workflow 触发集合 (简化分类)."""
    triggers: list[str] = []
    if "workflow_call" in text:
        triggers.append("callable")
    if "schedule:" in text:
        triggers.append("scheduled")
    if "workflow_dispatch" in text:
        triggers.append("manual")
    if "on: [push, pull_request]" in text or "on: [push,pull_request]" in text:
        triggers += ["push", "per_pr"]
    else:
        if re.search(r"^\s+push:\s*$", text, re.MULTILINE):
            triggers.append("push")
        if re.search(r"^\s+pull_request:\s*$", text, re.MULTILINE):
            triggers.append("per_pr")
    return triggers


#: 「workflow 执行了某检查」的判据 —— 解释器与工具路径必须**同一行**。
#:
#: ⚠️ 旧式 `uv run[^|]*` 的 `[^|]` **会匹配换行**且贪婪 ⇒ 一处 `uv run pytest src/...`
#: 会吞掉其后所有 step 的 `bin/*.py` 只捕获最后一个 (2026-09-29 实证:
#: `bin/gac/check-l0-constraints.py` 这条**单行执行**的 required L0 检查因此长期对本检查器失明;
#: 而 `documents_domain_jobs.py` 是被这个 bug 的「取最后一个」顺手捕获的 — 两者都是错的)。
#:
#: 现式两点:
#: 1. `[^|\n]*?` 非贪婪 + 同行 ⇒ 一行内多条 `python3 bin/a.py && python3 bin/b.py` 都会捕获;
#: 2. 折叠块 (`run: >-` 后逐行的文件列表, 如 `uv run --with ruff ruff check` 的 lint 目标)
#:    不再被误判为「执行该工具」(它们是 lint 参数, 不是被执行的检查)。
# 允许 `../../` 前缀: governance-verify 的 cwd 在 projects/omo, 工具以
# `python3 ../../bin/ssot/xxx.py` 调用 —— 旧正则要求路径紧跟解释器, 漏认这种形态。
WIRED_COMMAND_RE = re.compile(r"(python3|python|uv run[^|\n]*?|bash|sh|zsh)[ \t]+((?:\.\./)*(?:bin|scripts)/[\w./-]+\.(?:py|sh))")


def _sgf_policy_present() -> bool:
    """ecos 侧 sgf-policy 是否在本检出里 —— 它贡献了本地门禁的相当一部分工具集。"""
    return (WORKSPACE / "projects" / "ecos" / "src" / "ecos" / "ssot" / "mof"
            / "m1" / "governance" / "sgf-policy.yaml").is_file()


def _wiring_undeterminable(declared: str) -> bool:
    """声明由 gac-local-gate 聚合派发, 且 sgf-policy 缺席 ⇒ 接线判不了。

    为什么不算「未接线」: gac-local-gate 的门禁集有相当一部分来自 ecos 子模块的
    sgf-policy.yaml (子模块未 init 的检出里那份文件不存在)。此时工具既不在
    workflow 文本里、也不在 gac-local-gate.py 的字面命令表里, 但**可能**是
    sgf-policy 的 gate —— 把它计成缺口就是按装置缺席报假读数。

    判不了 ≠ 未接线: 前者单列计数, 不进 `declared_missing_count`。
    """
    if _sgf_policy_present() or not declared or declared == "(none)":
        return False
    wf_path = WORKFLOWS_DIR / declared
    if not wf_path.is_file():
        return False
    return "gac-local-gate.py" in wf_path.read_text(encoding="utf-8", errors="ignore")


def _cron_registered_tools() -> set[str]:
    """cron 登记面里出现过的工具路径 (按 basename 与 command 文本匹配)。

    为什么需要: `_discover_wiring` 只扫 workflows + sgf-policy + ci-check-runner,
    **不含 cron**; 于是 cron 在跑的作业会被列进 `unwired_tools`, 读起来像
    「从不运行」。这里只报「cron 里出现过」这个事实, 不主张它是门禁 ——
    cron 面本身没有生产者 (债务 CRON-REGISTRY-REALITY-NO-PRODUCER), 所以
    「登记了」不等于「真在跑」, 但至少不等于「没人调用」。
    """
    registry = WORKSPACE / ".omo" / "cron" / "registry.yaml"
    if not registry.is_file():
        return set()
    try:
        data = _load_yaml(registry) or {}
    except Exception:  # noqa: BLE001 — 解析失败按缺席处理, 不假装有 cron 面
        return set()
    names: set[str] = set()
    for job in data.get("jobs") or []:
        if not isinstance(job, dict):
            continue
        cmd = str(job.get("command") or "")
        for path in re.findall(r"[\w./$-]+\.(?:py|sh)\b", cmd):
            names.add(path)
            names.add(Path(path).name)
        # `steps` 是 cron 作业的**声明执行面**(工具路径列表) —— 只读 `command` 会
        # 漏掉它们, 于是这些工具被当成「无人调用」(2026-12-10 实证:
        # check-scheduler-heartbeats 经 omostation-periodic-batch 的 step 在跑)。
        for step in job.get("steps") or []:
            if isinstance(step, str) and step.endswith((".py", ".sh")):
                names.add(step)
                names.add(Path(step).name)
    return names


def _local_gate_tools() -> set[str]:
    """gac-local-gate.py 实际会执行的检查工具。

    `gac-gate.yml:203-209` 以 `--strict` 调它；它再按：
      ① ecos policy（`projects/ecos/.../sgf-policy.yaml`，与 _discover_wiring 同源）
      ② 文件内 DEFAULT_POLICY / root gates 字面量
    执行。只读 gac-local-gate.py 文本会漏掉 ① —— 子模块未初始化的检出里
    那份文件不存在，那条路径整块消失。
    """
    tools: set[str] = set()
    policy = WORKSPACE / "projects" / "ecos" / "src" / "ecos" / "ssot" / "mof" / "m1" / "governance" / "sgf-policy.yaml"
    if policy.is_file():
        try:
            data = _load_yaml(policy) or {}
        except Exception:  # noqa: BLE001 — 解析失败按缺省策略处理
            data = {}
        for gate in data.get("gates") or []:
            for part in (gate.get("command") or []):
                if isinstance(part, str) and part.endswith(".py"):
                    tools.add(part)
    path = WORKSPACE / "bin" / "gac" / "gac-local-gate.py"
    if not path.is_file():
        return tools
    text = path.read_text(encoding="utf-8", errors="ignore")
    tools |= set(re.findall(r'["\'](bin/[A-Za-z0-9_./-]+\.py)["\']', text))
    return tools


def _discover_wiring() -> dict[str, dict]:
    """扫描 workflows + sgf-policy + ci-check-runner 的登记面分派, 返回 tool -> {workflows, gate}."""
    tools: dict[str, dict] = {}
    runner_covered: set[str] = set()
    for wf in sorted(WORKFLOWS_DIR.glob("*.yml")):
        text = wf.read_text(encoding="utf-8", errors="ignore")
        name = wf.name
        if "ci-check-runner.py" in text:
            m = re.search(r"--workflow\s+([\w.-]+\.y*ml)", text)
            if m:
                runner_covered.add(m.group(1))
        for m in WIRED_COMMAND_RE.finditer(text):
            tool = m.group(2)
            entry = tools.setdefault(tool, {"workflows": [], "gate": False})
            if name not in entry["workflows"]:
                entry["workflows"].append(name)
    # registry-driven 承接面: workflow 里 `ci-check-runner.py --workflow <自己>` 会按
    # ci-surfaces 的 workflow 字段分派执行, 所以这些登记项同样算「已接线」。
    # 不读这一层, wired_tools 会系统性少算 (2026-11-12 实测少算 2 条:
    # bin/ssot/check-interfaces.py / bin/ssot/governance_closed_loop.py,
    # 它们声明 workflow: governance-check.yml, 由该 workflow 的 runner 步分派)。
    for surface in (_load_yaml(CI_SURFACES) or {}).get("surfaces") or []:
        if not isinstance(surface, dict):
            continue
        tool = str(surface.get("tool") or "")
        wf_name = str(surface.get("workflow") or "")
        if tool and wf_name in runner_covered:
            entry = tools.setdefault(tool, {"workflows": [], "gate": False})
            if wf_name not in entry["workflows"]:
                entry["workflows"].append(wf_name)
    policy = _load_yaml(SGF_POLICY)
    for gate in policy.get("gates") or []:
        for part in gate.get("command") or []:
            if part.endswith(".py") and part.startswith(("bin/", "scripts/")):
                entry = tools.setdefault(part, {"workflows": [], "gate": False})
                entry["gate"] = True
    return tools


def _invoked_tools(text: str) -> set[str]:
    """文本里以**调用**形态出现的工具路径（归一化掉 `../../` 前缀）。

    「被这条 workflow 执行」必须是调用, 不是「文本里提过」—— 路径过滤器、
    ruff 参数表、注释里的同路径提及都不是执行。
    """
    return {m.group(2).lstrip("./") for m in WIRED_COMMAND_RE.finditer(text)}


def _is_check_tool(tool: str) -> bool:
    if tool.startswith(CHECK_PREFIX):
        return True
    # 根级 bin/*.py 里的 check/guard/audit/lint/verify 工具同样算 CI 检查面。
    # 前缀列表漏认它们 ⇒ bin/change-lane-check.py (sgf-policy 门禁) 与
    # bin/layer-dependency-check.py (gac-gate.yml 执行) 既不进登记、也不被
    # gate-parity 点名 (2026-11-11 实测: 两者在 bin/_registry/scripts/ 有登记,
    # 在 ci-surfaces 里完全没有条目)。
    name = tool.rsplit("/", 1)[-1]
    return tool.count("/") == 1 and any(k in name for k in ("check", "guard", "audit", "lint", "verify"))


def check_workflow_trigger_drift(registry: dict, workflow_dir: Path) -> list[str]:
    """ADR-0381 E-5: workflow 实际触发/path-filter 与 ci-surfaces workflow_triggers 登记比对."""
    warnings: list[str] = []
    registered = {
        str(w.get("workflow")): w
        for w in (registry.get("workflow_triggers") or [])
        if isinstance(w, dict) and w.get("workflow")
    }
    for wf in sorted(workflow_dir.glob("*.yml")):
        text = wf.read_text(encoding="utf-8", errors="ignore")
        name = wf.name
        triggers = []
        if "workflow_call" in text:
            triggers.append("callable")
        if re.search(r"^\s+schedule:\s*$", text, re.MULTILINE) or "schedule:" in text:
            triggers.append("scheduled")
        if "workflow_dispatch" in text:
            triggers.append("manual")
        if "on: [push, pull_request]" in text or "on: [push,pull_request]" in text:
            triggers += ["push", "per_pr"]
        else:
            if re.search(r"^\s+push:\s*$", text, re.MULTILINE):
                triggers.append("push")
            if re.search(r"^\s+pull_request:\s*$", text, re.MULTILINE):
                triggers.append("per_pr")
        # 内联 paths: [...] 数组形式 (agora/ecos/kairon 等子项目 CI 常用) + 多行块形式
        path_filtered = bool(re.search(r"^\s+paths:\s*(\[|$)", text, re.MULTILINE))
        entry = registered.get(name)
        if entry is None:
            warnings.append(f"trigger-drift: {name} 未登记在 ci-surfaces workflow_triggers")
            continue
        reg_trig = sorted(str(x) for x in (entry.get("triggers") or []))
        if sorted(set(triggers)) != reg_trig:
            warnings.append(
                f"trigger-drift: {name} 实际触发 {sorted(set(triggers))} != 登记 {reg_trig} (重跑 ci-surfaces 生成器)"
            )
        if bool(entry.get("path_filtered")) != path_filtered:
            warnings.append(
                f"trigger-drift: {name} path_filtered 实际={path_filtered} 登记={entry.get('path_filtered')}"
            )
        if path_filtered:
            actual_paths = set()
            # 内联数组: paths: ['a', 'b']
            for m in re.finditer(r"^\s+paths:\s*\[([^\]]*)\]", text, re.MULTILINE):
                for item in re.findall(r"'([^']*)'|\"([^\"]*)\"", m.group(1)):
                    actual_paths.add(item[0] or item[1])
            paths_re = re.compile(r"^\s+paths:\s*$((?:\n\s+- [^\n]+)*)", re.MULTILINE)
            for m in paths_re.finditer(text):
                for line in m.group(1).split("\n"):
                    pm = re.match(r"\s+- (.*)$", line)
                    if pm:
                        actual_paths.add(pm.group(1).strip().strip("'\""))
            reg_paths = {str(x) for x in (entry.get("paths") or [])}
            if actual_paths != reg_paths:
                warnings.append(
                    f"trigger-drift: {name} paths 实际={len(actual_paths)} 条 != 登记 {len(reg_paths)} 条 (重跑生成器)"
                )
    return warnings


def check_ci_surfaces() -> dict:
    """执行全部检测, 返回结构化报告."""
    errors: list[str] = []
    warnings: list[str] = []

    registry = _load_yaml(CI_SURFACES)
    surfaces = registry.get("surfaces") or []
    registered_tools = {str(s.get("tool") or ""): s for s in surfaces if isinstance(s, dict) and s.get("tool")}
    orphan_registered = {str(s.get("tool")) for s in surfaces if isinstance(s, dict) and s.get("status") == "orphan"}

    # 0. missing-tool: 登记的工具文件必须存在 —— 2026-09-28 清出 25 条指向已不存在 scripts/ 的
    #    status: orphan 死登记 (scripts 子模块退役后遗留), 登记校验此前不查文件。
    for tool in sorted(registered_tools):
        if not (WORKSPACE / tool).is_file():
            errors.append(
                f"missing-tool: ci-surfaces 登记的工具文件不存在 {tool} (删登记或恢复文件, CR-CI-SURFACE-SSOT)"
            )

    wiring = _discover_wiring()

    # 2.4 声明了 workflow 的 surface 必须真的被那条 workflow 执行。
    # _discover_wiring() 只认 workflow 文本与 sgf-policy，不认 gac-local-gate.py
    # 这个聚合器（gac-gate.yml:203-209 以 --strict 调它），于是本地门禁工具在
    # wired_tools 计数里被系统性少算；更要命的是「声明了 workflow 却无人执行」
    # 这一形状在旧实现里**完全不体现** —— 实测 perception-coverage 声明
    # workflow: gac-gate.yml 却从未被执行（CI-SURFACE-FALSE-WIRING-PERCEPTION-COVERAGE）。
    local_gate_tools = _local_gate_tools()
    cron_tools = _cron_registered_tools()
    for tool, entry in sorted(registered_tools.items()):
        # `status: orphan` = 已撤执行声称 (BET-Y2Q4-T10-385 一批退场工具的登记法)。
        # 它还留着 `workflow:` 字段时, 那条声明是**历史残留**, 不是「声称被这条
        # workflow 执行」—— 判它 false-wiring 等于要求一个已退场的工具仍被接线。
        if tool in orphan_registered:
            continue
        declared = str(entry.get("workflow") or "")
        if not declared or declared == "(none)":
            continue
        wf_path = WORKFLOWS_DIR / declared
        if not wf_path.is_file():
            warnings.append(
                f"false-wiring: {tool} 声明的 workflow {declared} 不存在 (CR-CI-SURFACE-SSOT)"
            )
            continue
        text = wf_path.read_text(encoding="utf-8", errors="ignore")
        via_local_gate = "gac-local-gate.py" in text and tool in local_gate_tools
        if not via_local_gate and "gac-local-gate.py" in text and not _sgf_policy_present():
            # 判不了：gac-local-gate 的门禁集有相当一部分来自 ecos 子模块的
            # sgf-policy；子模块未初始化的检出里那份文件不存在，此时对它下
            # 「无人执行」的结论就是按装置缺席报假警（实测 script-registry 如此）。
            continue
        # 「被这条 workflow 执行」= 出现**调用**形态, 不是「文本里提过」——
        # 路径过滤器、ruff 参数表、注释里的同路径提及都不是执行。
        # 旧判据 `tool in text` 把提及当执行 ⇒ bin/gac/documents_domain_jobs.py
        # (只在 phase-gate-enforce.yml 的路径过滤器与 ruff 参数里出现) 与
        # bin/ssot/check-interfaces.py (workflow 里只有注释提到它) 两条假声明
        # 因此长期漏报 (2026-11-11 实测)。
        invoked = _invoked_tools(text)
        # cron 登记也是**执行面** (只是不在 CI): 一个工具声明 `workflow: X` 却由
        # cron 在跑时, 它并不是「无人执行」—— 旧实现只把 `cron_tools` 当**注解**
        # 打在输出的 `[cron 登记在跑]` 上, 不参与本判据 (债
        # CI-SURFACES-FALSE-WIRING-BLIND-SPOTS 盲点二)。
        executed = (
            tool in invoked
            or ("ci-check-runner.py" in text and f"--workflow {declared}" in text)
            or via_local_gate
            or tool in cron_tools
            or Path(tool).name in cron_tools
        )
        if not executed:
            warnings.append(
                f"false-wiring: {tool} 声明由 {declared} 执行, 但该 workflow 既不含此工具、"
                f"也不以 --workflow {declared} 调 ci-check-runner.py、也不经 gac-local-gate.py 执行它、"
                f"cron 登记面里也没有它"
                f" (接线或改声明, CR-CI-SURFACE-SSOT)"
            )

    # 1/2. unregistered + gate-parity: wiring 中 check 工具不在 SSOT
    for tool, meta in sorted(wiring.items()):
        if not _is_check_tool(tool):
            continue
        # gate-parity 0: 引用的工具文件必须真实存在 — 2026-09-24 走查实证:
        # 7 个并行 agent 的 untracked 临时脚本曾被补录进 sgf-policy 且畅通过
        # gate-parity (登记校验不查文件) → "ALL GREEN" 又一次变成假绿。
        if not (WORKSPACE / tool).is_file():
            errors.append(f"gate-parity: sgf-policy gate 引用的检查工具文件不存在 {tool} (CR-CI-SURFACE-SSOT)")
            continue
        if tool in registered_tools:
            continue
        if meta["gate"]:
            errors.append(f"gate-parity: sgf-policy gate 引用了未登记的检查工具 {tool} (CR-CI-SURFACE-SSOT)")
        else:
            errors.append(
                f"unregistered-check: workflow {','.join(meta['workflows'])} 执行了未登记的检查 {tool} (CR-CI-SURFACE-SSOT)"
            )

    # 2.5 E-5: workflow 触发/path-filter 登记 drift (workflow_triggers section)
    warnings.extend(check_workflow_trigger_drift(registry, WORKFLOWS_DIR))

    # 3. orphan-script: 磁盘上 check-*.py 未接线且未登记为 orphan
    # 2026-12-10 修: 扫描面原是 `scripts/check-*.py`, 而 `scripts/` 早在 #1839
    # 就整体迁到 `bin/` —— 那个目录下一个 check-*.py 都没有, 于是这条 warn
    # 自迁移起**从未命中**(空转)。改成 `bin/**`(排除 _archive); 同时把
    # `_cron_registered_tools()` 算作已接线 —— cron steps 也是执行面, 而该
    # helper 此前只喂给别人, 没喂给这条判据。
    cron_names = _cron_registered_tools()
    for script in sorted(WORKSPACE.glob("bin/**/check-*.py")):
        if "_archive" in script.parts:
            continue
        rel = script.relative_to(WORKSPACE).as_posix()
        if rel in registered_tools or rel in orphan_registered or rel in wiring:
            continue
        if rel in cron_names or script.name in cron_names:
            continue
        # gac-local-gate 的 root-owned append 段不经过 workflow, 所以不在 `wiring` 里,
        # 但它确实执行 —— 用现成的 `_local_gate_tools()` 认它 (否则 check-bin-quota-diff /
        # check-pitfall-gat006 这些真在跑的要被误报)。
        if rel in local_gate_tools:
            continue
        warnings.append(f"orphan-script: {rel} 未接线到任何 workflow/gate 且未在 ci-surfaces.yaml 登记 (接线或删除)")

    # 4. overlap: 同一 tool 在 2+ workflow (runner 是多 workflow 执行引擎, 豁免)
    OVERLAP_EXEMPT = {"bin/gac/ci-check-runner.py", "bin/gac/check-ci-surfaces.py"}
    for tool, meta in sorted(wiring.items()):
        if not _is_check_tool(tool):
            continue
        if tool in OVERLAP_EXEMPT:
            continue
        if len(meta["workflows"]) > 1:
            # 登记里 workflow + also_in 已声明的多处执行是有意为之 (不同触发/模式), 不再告警;
            # 只报未声明的重复
            entry = registered_tools.get(tool) or {}
            declared = {str(entry.get("workflow") or "")} | {str(w) for w in (entry.get("also_in") or [])}
            undeclared = sorted(set(meta["workflows"]) - declared)
            if undeclared:
                warnings.append(
                    f"overlap: {tool} 在 {len(meta['workflows'])} 个 workflow 执行: {','.join(meta['workflows'])}"
                    f" (未在 also_in 声明: {','.join(undeclared)})"
                )

    # 5. double-trigger: on: [push, pull_request] 无 main 分支限制
    for wf in sorted(WORKFLOWS_DIR.glob("*.yml")):
        text = wf.read_text(encoding="utf-8", errors="ignore")
        if "on: [push, pull_request]" not in text and "on: [push,pull_request]" not in text:
            continue
        if wf.name in DOUBLE_TRIGGER_EXEMPT:
            continue
        errors.append(
            f"double-trigger: {wf.name} 用 on: [push, pull_request] — PR 分支每个 push 双跑; "
            "改为 push: {branches: [main]} + pull_request (ADR-0379 E-4)"
        )

    # 「判不了」与「未接线」必须分开: 后者是**证明了**没人跑, 前者是仪器缺件。
    # 准入条件与 2.4 节 false-wiring 的跳过条件逐字相同 (那条在
    # `not via_local_gate and "gac-local-gate.py" in text and not _sgf_policy_present()`
    # 时不下结论)。两边下不同结论 ⇒ 同一份登记面在两种检出上读出不同答案:
    # 2026-12-12 实测, 有 sgf-policy `declared_missing=0`, 无则 `=4`, 而那 4 条
    # (check-ci-surfaces / check-llm-gateway-only / check-silent-workflows /
    # scene-v3-guardrail) 正是 sgf-policy 里的 gate 命令。
    undetermined_rows: list[dict] = []
    unwired_rows: list[dict] = []
    for tool in sorted(registered_tools):
        if tool in (set(wiring) | local_gate_tools):
            continue
        row = {
            "tool": tool,
            "declared_workflow": str((registered_tools[tool] or {}).get("workflow") or ""),
            # 本判据只扫 workflows + sgf-policy + gac-local-gate, **不扫 cron 面**;
            # 不标注的话, cron 在跑的作业会被读成「从不运行」(2026-11-23 实测:
            # log-rotate 由 cron `log-rotate-daily` 每天跑, 却出现在未接线名单里)。
            "cron_registered": tool in cron_tools,
        }
        if _wiring_undeterminable(row["declared_workflow"]):
            undetermined_rows.append(row)
        else:
            unwired_rows.append(row)
    # 「未接线」曾是单一计数, 把两类混在一起: 一类**声明了** workflow 却没人跑
    # (真缺口), 一类**声明了 `workflow: (none)`** —— 按定义就没有 CI 平面, 不是缺口。
    # 2026-12-10 实测 14 条全是后者, 而总结行旁边还印着「✅ CI 平面干净」——
    # 读数与「14 个工具没接线」同形 (债 CI-SURFACES-FALSE-WIRING-BLIND-SPOTS 盲点三)。
    declared_none_count = sum(
        1
        for row in unwired_rows
        if not row["declared_workflow"] or row["declared_workflow"] == "(none)"
    )

    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "error_count": len(errors),
        "warn_count": len(warnings),
        "surfaces": len(surfaces),
        "registered_tools": len(registered_tools),
        "orphan_registered": len(orphan_registered),
        "declared_none_count": declared_none_count,
        # 只含**证明了**没人跑的条目; sgf-policy 缺席时判不了的走 undetermined_*。
        "declared_missing_count": len(unwired_rows) - declared_none_count,
        # 「已接线的登记面」= (workflow/sgf-policy 接的 ∪ gac-local-gate 执行的) ∩ 已登记。
        # 旧口径是 len(wiring)（含未登记工具、漏本地门禁工具）⇒ 同一份注册表读出 147，
        # 而 registered∩wired 只有 134、并上本地门禁是 138 —— 一个数字三种含义。
        "wired_tools": len((set(wiring) | local_gate_tools) & set(registered_tools)),
        # 点名未接线的登记项: 只报总数 (wired=N/M) 时, 「哪 M-N 条没接」要人自己去差集,
        # 而「0 error / 0 warning」的总结会让 14 条未接线看起来像仪器没接上。
        # 每条带上它自己声明的 workflow —— 多数正是「声明了 workflow 但该 workflow
        # 不跑 ci-check-runner」这种声明与执行面不符 (2026-11-23 实测 14 条)。
        "unwired_count": len(unwired_rows),
        "unwired_tools": unwired_rows,
        # 判不了 (sgf-policy 缺席, 声明经 gac-local-gate 聚合派发): 单列, 不混进
        # 未接线计数 —— 混进去就是「仪器缺件」被读成「工具没接线」。
        "undetermined_count": len(undetermined_rows),
        "undetermined_tools": undetermined_rows,
    }


def _tool_id(tool: str) -> str:
    return tool.replace("/", "-").replace(".", "-").rstrip("-")


def fix_ci_surfaces() -> dict:
    """Auto-register missing surfaces and workflow_triggers. Return summary."""
    import yaml

    registry = _load_yaml(CI_SURFACES)
    surfaces = list(registry.get("surfaces") or [])
    wf_triggers = list(registry.get("workflow_triggers") or [])
    registered_tools = {str(s.get("tool") or "") for s in surfaces if isinstance(s, dict) and s.get("tool")}
    registered_wfs = {str(w.get("workflow") or "") for w in wf_triggers if isinstance(w, dict) and w.get("workflow")}

    wiring = _discover_wiring()
    added_surfaces = 0
    added_wf_triggers = 0

    for tool, meta in sorted(wiring.items()):
        if not _is_check_tool(tool):
            continue
        if tool in registered_tools:
            continue
        surfaces.append(
            {
                "id": _tool_id(tool),
                "tool": tool,
                "workflow": meta["workflows"][0] if meta["workflows"] else "(none)",
                "gate": meta["gate"],
                "triggers": [],
                "status": "active",
                "note": "auto-registered by check-ci-surfaces.py --fix",
            }
        )
        added_surfaces += 1

    for wf in sorted(WORKFLOWS_DIR.glob("*.yml")):
        name = wf.name
        if name in registered_wfs:
            continue
        text = wf.read_text(encoding="utf-8", errors="ignore")
        triggers = []
        if "workflow_call" in text:
            triggers.append("callable")
        if "schedule:" in text:
            triggers.append("scheduled")
        if "workflow_dispatch" in text:
            triggers.append("manual")
        if re.search(r"^\s+push:\s*$", text, re.MULTILINE):
            triggers.append("push")
        if re.search(r"^\s+pull_request:\s*$", text, re.MULTILINE):
            triggers.append("per_pr")
        path_filtered = bool(re.search(r"^\s+paths:\s*$", text, re.MULTILINE))
        entry: dict = {
            "workflow": name,
            "triggers": triggers,
            "path_filtered": path_filtered,
        }
        if path_filtered:
            paths_re = re.compile(r"^\s+paths:\s*$((?:\n\s+- [^\n]+)*)", re.MULTILINE)
            paths = []
            for m in paths_re.finditer(text):
                for line in m.group(1).split("\n"):
                    pm = re.match(r"\s+- (.*)$", line)
                    if pm:
                        paths.append(pm.group(1).strip().strip("'\""))
            if paths:
                entry["paths"] = paths
        wf_triggers.append(entry)
        added_wf_triggers += 1

    if added_surfaces or added_wf_triggers:
        surfaces.sort(key=lambda s: str(s.get("tool", "")))
        wf_triggers.sort(key=lambda w: str(w.get("workflow", "")))
        registry["surfaces"] = surfaces
        registry["workflow_triggers"] = wf_triggers
        with open(CI_SURFACES, "w", encoding="utf-8") as f:
            yaml.dump(
                registry,
                f,
                default_flow_style=False,
                allow_unicode=True,
                sort_keys=False,
            )

    return {"added_surfaces": added_surfaces, "added_wf_triggers": added_wf_triggers}


def main() -> int:
    args = sys.argv[1:]
    json_mode = "--json" in args
    fix_mode = "--fix" in args

    if fix_mode:
        result = fix_ci_surfaces()
        if json_mode:
            import json

            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(f"fix: +{result['added_surfaces']} surfaces, +{result['added_wf_triggers']} workflow_triggers")
        report = check_ci_surfaces()
        if not json_mode:
            for e in report["errors"]:
                print(f"  ❌ {e}")
            for w in report["warnings"]:
                print(f"  ⚠️  {w}")
            if not report["errors"] and not report["warnings"]:
                print("✅ CI 平面干净")
        return 1 if report["errors"] else 0

    report = check_ci_surfaces()
    if json_mode:
        import json

        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1 if report["errors"] else 0
    print("=== CI 平面可观测性 (check-ci-surfaces.py, ADR-0379) ===")
    none_count = report["declared_none_count"]
    undetermined_count = report["undetermined_count"]
    print(
        f"SSOT: ci-surfaces.yaml | surfaces={report['surfaces']} wired={report['wired_tools']}/{report['surfaces']} "
        f"unwired={report['unwired_count']} (声明无 CI 平面={none_count}, 声明了但没接={report['declared_missing_count']}) "
        f"orphan_registered={report['orphan_registered']}"
    )
    if undetermined_count:
        print(
            f"SSOT: 另有 {undetermined_count} 条**判不了** (sgf-policy 缺席, 声明经 gac-local-gate 聚合派发) —— "
            "不计入未接线"
        )
    for row in report["unwired_tools"]:
        cron = "  [cron 登记在跑]" if row["cron_registered"] else ""
        declared = row["declared_workflow"] or "—"
        # 声明 (none) 的条目按定义没有 CI 平面, 标成 UNWIRED 会读成「漏接线」。
        label = "NO-CI-PLANE" if declared == "(none)" else "UNWIRED"
        print(f"  {label}  {row['tool']}  (声明 workflow: {declared}){cron}")
    for row in report["undetermined_tools"]:
        print(f"  UNKNOWN  {row['tool']}  (声明 workflow: {row['declared_workflow']}) — sgf-policy 缺席, 判不了")
    if not _sgf_policy_present():
        # 缺生可见: wired_tools 来自 workflow 文本 + sgf-policy; 后者在子模块未
        # init 的检出里缺席 ⇒ 计数静默偏低 (实测 154 面里 wired 146 => 95)。
        # 不说清楚, 读者会把「计数低」读成「这些工具没接线」。
        print("  ⚠️  sgf-policy.yaml 缺席 (子模块未 init): wired_tools 计数偏低, 不代表这些工具未接线")
        if undetermined_count:
            print("  ⚠️  同上, 这些工具是否接线也判不了 —— 已单列 UNKNOWN, 别读成漏接线")
    for e in report["errors"]:
        print(f"  ❌ {e}")
    for w in report["warnings"]:
        print(f"  ⚠️  {w}")
    if not report["errors"] and not report["warnings"]:
        print("✅ CI 平面干净")
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
