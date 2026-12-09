#!/usr/bin/env python3
"""ssot-guardian: SSOT 漂移守门员.

长期机制,防止 system.yaml / goals/current.yaml / tasks/registry/INDEX.md / 子模块指针 /
direct-omo-io 约束与真实状态漂移. 可手动跑、pre-commit 跑、cron 跑.

检测项:
  1. system.yaml task 计数 vs tasks/{active,planned,blocked,done} 顶层 yaml 文件数
  2. system.yaml current_wave vs goals/current.yaml current_wave
  3. 子模块指针是否落后于子仓库 HEAD (git submodule status '+' 前缀)
  4. direct-omo-io 红线: 脚本是否直接写入 .omo/

修复项(仅 --auto-fix 时):
  A. 调用 `omo state sync-tasks` 重算 system.yaml task 计数
  B. 如果 goals/current.yaml current_wave 落后 system.yaml, 同步为 system.yaml 的值
  (子模块漂移和 direct-omo-io 无法自动修复, 必须人工/OMO 处理)

用法:
  python3 bin/ssot/ssot-guardian.py              # 检测,有漂移返回 1
  python3 bin/ssot/ssot-guardian.py --auto-fix   # 检测并修复白名单字段
  python3 bin/ssot/ssot-guardian.py --emit       # 无论是否漂移都发事件

退出码:
  0 — 无漂移(或已修复)
  1 — 检测到未修复漂移
  2 — 运行错误
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from repo_root import state_file_read  # noqa: E402

WORKSPACE_ROOT = Path(__file__).resolve().parents[2]
OMO_DIR = WORKSPACE_ROOT / ".omo"
OMO_PROJECT_DIR = WORKSPACE_ROOT / "projects" / "omo"
GOALS_YAML = OMO_DIR / "goals" / "current.yaml"
INDEX_MD = OMO_DIR / "tasks" / "registry" / "INDEX.md"
TASKS_DIR = OMO_DIR / "tasks"


def system_yaml_path() -> Path:
    """system.yaml 的读取目标在**调用时刻**解析 (ADR-0456 §7)。

    它不再做成模块常量: import 时求值会把读取冻结在旧根上, 而声明 profile 后现值在
    state 根、检出那份是设计上的陈旧快照。
    """
    return state_file_read(".omo/state/system.yaml", root=WORKSPACE_ROOT)


def _utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=WORKSPACE_ROOT,
        capture_output=True,
        text=True,
        check=check,
    )


def _load_yaml_docs(path: Path) -> list[dict]:
    """极简多文档 YAML 读取: 只取顶层 key: value."""
    docs: list[dict] = []
    current: dict[str, object] = {}
    in_doc = False
    text = path.read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.strip() == "---":
            if in_doc:
                docs.append(current)
            current = {}
            in_doc = True
            continue
        if not in_doc:
            in_doc = True
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*):\s*(.*?)\s*$", line)
        if m:
            key, val = m.group(1), m.group(2).strip().strip('"').strip("'")
            current[key] = val
    if current:
        docs.append(current)
    return docs


def _load_system_value(key: str) -> object | None:
    text = system_yaml_path().read_text(encoding="utf-8")
    for line in text.splitlines():
        m = re.match(rf"^{re.escape(key)}:\s*(.*?)\s*$", line)
        if m:
            return m.group(1).strip().strip('"').strip("'")
    return None


def _count_tasks() -> dict[str, int]:
    counts = {}
    for sub in ("active", "planned", "blocked", "done"):
        d = TASKS_DIR / sub
        counts[sub] = len(list(d.glob("*.yaml"))) if d.exists() else 0
    # Include archived/done as completed tasks
    archived_done = TASKS_DIR / "archived" / "done"
    archived_count = len(list(archived_done.glob("*.yaml"))) if archived_done.exists() else 0
    counts["done"] += archived_count
    counts["total"] = counts["active"] + counts["planned"] + counts["blocked"] + counts["done"]
    return counts


def _sync_tasks(auto_fix: bool) -> dict:
    """调用 omo state sync-tasks, 返回差异信息."""
    cmd = [
        "uv",
        "run",
        "--project",
        str(OMO_PROJECT_DIR),
        "--frozen",
        "python",
        "-m",
        "omo.cli",
        "state",
        "sync-tasks",
    ]
    if not auto_fix:
        cmd.append("--dry-run")
    try:
        result = _run(cmd, check=False)
    except FileNotFoundError:
        return {"error": "omo CLI not found"}
    output = result.stdout + result.stderr
    drift = "114" not in output or "→" in output  # 粗略判断有变化
    return {
        "returncode": result.returncode,
        "output": output,
        "drift": drift,
    }


def _check_wave() -> dict:
    system_wave = _load_system_value("current_wave")
    docs = _load_yaml_docs(GOALS_YAML)
    goals_wave = docs[-1].get("current_wave") if docs else None
    return {
        "system_wave": system_wave,
        "goals_wave": goals_wave,
        "aligned": system_wave == goals_wave,
    }


def _fix_wave() -> dict:
    """current_wave 自动修复占位.

    当前没有 OMO CLI 子命令可以直接更新 goals/current.yaml current_wave.
    根据 direct-omo-io 约束,禁止在本脚本中直接 write_text() 到 .omo 文件.
    因此 auto-fix 仅发出事件并给出人工/未来 OMO 命令修复建议.
    """
    system_wave = _load_system_value("current_wave")
    if not system_wave:
        return {"fixed": False, "error": "cannot read system.yaml current_wave"}
    return {
        "fixed": False,
        "manual_action_required": True,
        "system_wave": system_wave,
        "suggested_command": "omo goal sync-wave (待 OMO P63+ 实现)",
        "fallback_command": "手动编辑 .omo/goals/current.yaml 使 current_wave 与 system.yaml 一致",
    }


def _emit_event(kind: str, payload: dict) -> None:
    try:
        _run(
            [
                "omo",
                "event",
                "emit",
                "--type",
                kind,
                "--source",
                "ssot-guardian",
                "--payload",
                json.dumps(payload, ensure_ascii=False),
            ],
            check=False,
        )
    except FileNotFoundError:
        pass


SUBMODULE_DIRECTIONS = {
    "checkout_ahead": "子仓库有未 bump 到根仓库的提交; 需先提交子仓库再更新根指针",
    "stale_checkout": "本地检出落后于根仓库指针 (陈旧检出, 不是别人未提交的工作); 修复: git submodule update --init -- <path>",
    "diverged": "本地检出与根仓库指针互不为祖先; 需人工核对两侧历史",
    "unverifiable": "判方向所需的 commit 对象或方向判具不可用 (浅检出 / 未 init), 按 '+' 原样报告",
}


def _drift_helper():
    """载入 bin/gac/check-submodule-pointer-drift.py 的判定原具, 不在守门员里造第二套方向口径。

    那份实现带着 GIT_DIR/GIT_WORK_TREE 泄漏清洗与浅克隆分流; 在这儿重写等于让两处判准分叉。
    载入失败不改变判定, 只降级为 unverifiable 措辞。
    """
    script = WORKSPACE_ROOT / "bin" / "gac" / "check-submodule-pointer-drift.py"
    if not script.is_file():
        return None
    spec = importlib.util.spec_from_file_location("gac_submodule_pointer_drift", script)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception:
        return None
    return module


def _classify_checkout(helper: Any, sub_path: str, local_sha: str, pin: str | None) -> dict:
    """把 '+' 行按方向分开: 检出领先 gitlink = 有未 bump 的提交; 落后 gitlink = 陈旧检出。"""
    if helper is None or not pin:
        return {"direction": "unverifiable", "diagnosis": SUBMODULE_DIRECTIONS["unverifiable"]}
    sub_dir = helper.REPO_ROOT / sub_path
    objects = [helper._git("cat-file", "-t", sha, cwd=sub_dir) for sha in (pin, local_sha)]
    if any(kind != "commit" for kind in objects):
        return {"direction": "unverifiable", "diagnosis": SUBMODULE_DIRECTIONS["unverifiable"]}
    if helper.is_ancestor(pin, local_sha, sub_path):
        direction = "checkout_ahead"
    elif helper.is_ancestor(local_sha, pin, sub_path):
        direction = "stale_checkout"
    else:
        direction = "diverged"
    return {"direction": direction, "diagnosis": SUBMODULE_DIRECTIONS[direction]}


def _submodule_drift_note(dirty: list[dict]) -> str:
    """按方向合成诊断文字 (判定与严重度由调用方按 count 决定, 这里只改措辞)。"""
    seen = dict.fromkeys(d.get("direction", "unverifiable") for d in dirty)
    return " | ".join(SUBMODULE_DIRECTIONS.get(direction, SUBMODULE_DIRECTIONS["unverifiable"]) for direction in seen)


def _check_submodules() -> dict:
    """检测子模块检出与根仓 gitlink 不一致 ('+' 前缀), 并按方向分开诊断.

    '+sha path (heads/main)' 只说明检出 commit ≠ index gitlink, 而两种成因的处置相反:
    检出不含 gitlink 才是"子仓库有未 bump 的提交", 检出落后于 gitlink 只是陈旧检出。
    """
    result = _run(["git", "submodule", "status"], check=False)
    if result.returncode != 0:
        return {"error": result.stderr, "dirty": []}
    helper = _drift_helper()
    dirty: list[dict] = []
    for line in result.stdout.splitlines():
        line = line.strip()
        if not line or not line.startswith("+"):
            continue
        # format: +sha path (ref)
        parts = line[1:].split()
        if len(parts) >= 2:
            entry = {"sha": parts[0], "path": parts[1], "ref": " ".join(parts[2:])}
            try:
                pin = helper.get_gitlink(entry["path"]) if helper else None
            except Exception:
                pin = None
            entry.update(_classify_checkout(helper, entry["path"], entry["sha"], pin))
            dirty.append(entry)
    return {"dirty": dirty, "count": len(dirty)}


def _run_omo_lint(subcmd: str) -> subprocess.CompletedProcess[str]:
    """调用真正的 omo governance lint 子命令 (projects/omo/.venv).

    全局 PATH 里的 `omo` 已被 oh-my-opencode 占用, 不能直接 `omo lint ...`.
    这里也避免 `uv --project projects/omo` 在嵌套 workspace 下误解析 root workspace。
    """
    venv_python = OMO_PROJECT_DIR / ".venv" / "bin" / "python"
    python = venv_python if venv_python.exists() else Path(sys.executable)
    env = os.environ.copy()
    env["PYTHONPATH"] = str(OMO_PROJECT_DIR / "src")
    result = subprocess.run(
        [str(python), "-m", "omo.omo_lint", subcmd],
        cwd=WORKSPACE_ROOT,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    if result.returncode != 0 and "ModuleNotFoundError" in result.stderr and shutil.which("uv"):
        # 隔离 worktree 的本地 venv 可能未安装治理依赖；保持同一 lint 规则，临时补齐最小运行时。
        fallback_env = env.copy()
        fallback_env["PYTHONPATH"] = str(OMO_PROJECT_DIR / "src")
        result = subprocess.run(
            [
                "uv",
                "run",
                "--no-project",
                "--with",
                "pyyaml>=6",
                "python",
                "-m",
                "omo.omo_lint",
                subcmd,
            ],
            cwd=WORKSPACE_ROOT,
            capture_output=True,
            text=True,
            check=False,
            env=fallback_env,
        )
    return result


def _check_direct_omo_io() -> dict:
    """运行 omo lint direct-omo-io, 检测直接 .omo/ 写入."""
    result = _run_omo_lint("direct-omo-io")
    passed = "PASS" in result.stdout or result.returncode == 0
    return {
        "passed": passed,
        "returncode": result.returncode,
        "summary": result.stdout.strip().splitlines()[-1] if result.stdout else "",
    }


def _check_bos_unimplemented() -> dict:
    """BOS 期房与失效路由检测.

    检测 bos-services.yaml 中**未**标为 [UNIMPLEMENTED] 的服务，
    验证其 package 是否存在，以及 package 对应的 do_default.py 中是否有分支支持该 action。
    [UNIMPLEMENTED] 是已知占位状态，不视为漂移。
    """
    import yaml

    yaml_path = WORKSPACE_ROOT / "projects" / "agora" / "etc" / "bos-services.yaml"
    if not yaml_path.exists():
        return {"passed": True, "note": "bos-services.yaml not found"}

    try:
        with open(yaml_path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except Exception as e:
        return {"passed": False, "error": f"Failed to parse bos-services.yaml: {e}"}

    services = data.get("services", [])
    broken: list[dict] = []

    for s in services:
        uri = s.get("uri", "")
        desc = s.get("description", "")
        package = s.get("package", "")
        action = s.get("action", "")

        if desc and desc.startswith("[UNIMPLEMENTED]"):
            # 已知未实现占位符，不视为漂移
            continue

        if not package:
            continue

            # 1. 检查 package 物理目录
            pkg_dir = None
            if package:
                # 优先在 projects/knowledge/kairon/packages/ 寻找
                kairon_pkg = WORKSPACE_ROOT / "projects" / "kairon" / "packages" / package
                generic_pkg = WORKSPACE_ROOT / "projects" / package
                if kairon_pkg.exists():
                    pkg_dir = kairon_pkg
                elif generic_pkg.exists():
                    pkg_dir = generic_pkg

            if not pkg_dir:
                broken.append(
                    {
                        "uri": uri,
                        "reason": f"Package '{package}' directory not found in workspace",
                    }
                )
                continue

            # 2. 检查 action 是否有代码分支支持 (针对 kairon 包的 do_default.py)
            do_default_py = pkg_dir / "src" / package.replace("-", "_") / "do_default.py"
            main_py = pkg_dir / "src" / package.replace("-", "_") / "__main__.py"

            if do_default_py.exists():
                code = do_default_py.read_text(encoding="utf-8")
                pattern = rf'action\s*==\s*[\'"]{action}[\'"]'
                if not re.search(pattern, code):
                    has_handler = False
                    if main_py.exists():
                        main_code = main_py.read_text(encoding="utf-8")
                        func_pattern = rf"def\s+do_{action.replace('-', '_')}\s*\("
                        if re.search(func_pattern, main_code):
                            has_handler = True
                    if not has_handler:
                        broken.append(
                            {
                                "uri": uri,
                                "reason": f"No code branch found for action '{action}' in do_default.py or __main__.py",
                            }
                        )
            elif main_py.exists():
                main_code = main_py.read_text(encoding="utf-8")
                func_pattern = rf"def\s+do_{action.replace('-', '_')}\s*\("
                if not re.search(func_pattern, main_code):
                    broken.append(
                        {
                            "uri": uri,
                            "reason": f"No handler function 'do_{action}' found in __main__.py",
                        }
                    )
            else:
                if s.get("transport") in ("stdio", "mcp_stdio"):
                    broken.append(
                        {
                            "uri": uri,
                            "reason": "Entry file do_default.py or __main__.py not found for stdio transport",
                        }
                    )

    return {"passed": len(broken) == 0, "broken": broken, "count": len(broken)}


def _check_hygiene() -> dict:
    """CR-HYG-01/02: 工作区卫生 (0字节文件 + 大小写 inode). 复用 gac-hygiene-check (DRY)."""
    result = _run(
        [
            "python3",
            str(WORKSPACE_ROOT / "bin" / "gac" / "gac-hygiene-check.py"),
            "--json",
        ],
        check=False,
    )
    try:
        data = json.loads(result.stdout) if result.stdout else {}
    except json.JSONDecodeError:
        return {"passed": False, "error": "gac-hygiene-check JSON parse failed"}
    return {
        "passed": result.returncode == 0,
        "zero_byte": data.get("zero_byte_count", 0),
        "case_conflicts": data.get("case_conflict_count", 0),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SSOT 漂移守门员")
    parser.add_argument("--auto-fix", action="store_true", help="自动修复白名单字段")
    parser.add_argument("--emit", action="store_true", help="无论是否漂移都发事件")
    parser.add_argument(
        "--warn-only",
        action="store_true",
        help="drift 只 warn 不 fail (用于 CI 不阻塞已知预存 drift, 如 task_count/main 预存债)",
    )
    args = parser.parse_args(argv)

    target = system_yaml_path()
    if not target.is_file():
        print(f"❌ system.yaml not found: {target}", file=sys.stderr)
        print("   该文件已摘库 (运行态产物); 缺失时先跑一次物化器:", file=sys.stderr)
        print("   python3 bin/gac/materialize-system-state.py", file=sys.stderr)
        return 2

    issues: list[dict] = []

    # 1. task 计数漂移
    real_counts = _count_tasks()
    system_completed = _load_system_value("completed_tasks")
    system_planned = _load_system_value("planned_tasks")
    system_active = _load_system_value("active_tasks")
    system_blocked = _load_system_value("blocked_tasks")
    system_total = _load_system_value("total_tasks")

    task_drift = (
        int(system_completed or 0) != real_counts["done"]
        or int(system_planned or 0) != real_counts["planned"]
        or int(system_active or 0) != real_counts["active"]
        or int(system_blocked or 0) != real_counts["blocked"]
        or int(system_total or 0) != real_counts["total"]
    )
    if task_drift:
        issues.append(
            {
                "type": "task_count_drift",
                "severity": "high",
                "system": {
                    "completed": system_completed,
                    "planned": system_planned,
                    "active": system_active,
                    "blocked": system_blocked,
                    "total": system_total,
                },
                "actual": real_counts,
            }
        )
        if args.auto_fix:
            sync_result = _sync_tasks(auto_fix=True)
            if sync_result.get("returncode") == 0:
                issues[-1]["fixed"] = True
                issues[-1]["fix_method"] = "omo state sync-tasks"
            else:
                issues[-1]["fixed"] = False
                issues[-1]["fix_error"] = sync_result.get("output", "")

    # 2. current_wave 不一致
    wave_check = _check_wave()
    if not wave_check["aligned"]:
        issues.append(
            {
                "type": "current_wave_mismatch",
                "severity": "medium",
                "system_wave": wave_check["system_wave"],
                "goals_wave": wave_check["goals_wave"],
            }
        )
        if args.auto_fix:
            fix_result = _fix_wave()
            if fix_result.get("fixed"):
                issues[-1]["fixed"] = True
                issues[-1]["fix_method"] = "sync goals/current.yaml to system.yaml"
            else:
                issues[-1]["fixed"] = False
                issues[-1]["fix_error"] = fix_result.get("error", "")

    # 3. 子模块指针漂移 (无法 auto-fix, 必须人工/后台 agent 提交后 bump)
    submodule_check = _check_submodules()
    if submodule_check.get("count", 0):
        issues.append(
            {
                "type": "submodule_pointer_drift",
                "severity": "high",
                "dirty": submodule_check["dirty"],
                "auto_fix": False,
                "note": _submodule_drift_note(submodule_check["dirty"]),
            }
        )

    # 4. direct-omo-io 红线检查 (无法 auto-fix, 必须修代码)
    dio_check = _check_direct_omo_io()
    if not dio_check.get("passed"):
        issues.append(
            {
                "type": "direct_omo_io_violation",
                "severity": "critical",
                "summary": dio_check.get("summary", ""),
                "auto_fix": False,
                "note": "脚本直接写入 .omo/; 必须改走 omo CLI / omo core / c2g ingress",
            }
        )

    # 5. BOS 期房与失效路由检查 (无法 auto-fix, 必须修代码/清理配置)
    bos_check = _check_bos_unimplemented()
    if not bos_check.get("passed"):
        issues.append(
            {
                "type": "unimplemented_bos_decay",
                "severity": "high",
                "broken": bos_check.get("broken", []),
                "auto_fix": False,
                "note": "bos-services.yaml 中定义了 [UNIMPLEMENTED] 路由，但未实现对应 CLI 接口/处理逻辑",
            }
        )

    # 6. CR-HYG-01/02 工作区卫生 (0字节 + 大小写 inode; 复用 gac-hygiene-check, DRY)
    hyg_check = _check_hygiene()
    if not hyg_check.get("passed"):
        issues.append(
            {
                "type": "workspace_hygiene",
                "severity": "medium",
                "zero_byte": hyg_check.get("zero_byte", 0),
                "case_conflicts": hyg_check.get("case_conflicts", 0),
                "auto_fix": False,
                "note": "0字节文件或大小写 inode 冲突 (CR-HYG-01/02); 见 bin/gac/gac-hygiene-check.py",
            }
        )

    # 报告
    unresolved = [i for i in issues if not i.get("fixed")]
    fixed = [i for i in issues if i.get("fixed")]

    if fixed:
        print(f"✅ 自动修复 {len(fixed)} 项:")
        for i in fixed:
            print(f"   - {i['type']}: {i.get('fix_method', '')}")

    if unresolved:
        print(f"❌ 检测到 {len(unresolved)} 项未修复 SSOT 漂移:")
        for i in unresolved:
            print(f"   - {i['type']} ({i['severity']})")
            if i["type"] == "task_count_drift":
                print(f"     system: {i['system']}")
                print(f"     actual: {i['actual']}")
            elif i["type"] == "current_wave_mismatch":
                print(f"     system={i['system_wave']} goals={i['goals_wave']}")
            elif i["type"] == "submodule_pointer_drift":
                for d in i.get("dirty", []):
                    print(f"     + {d['path']} ({d['sha']})")
            elif i["type"] == "direct_omo_io_violation":
                print(f"     {i.get('summary', '')}")
            elif i["type"] == "unimplemented_bos_decay":
                for b in i.get("broken", []):
                    print(f"     + {b['uri']}: {b['reason']}")
            elif i["type"] == "workspace_hygiene":
                print(f"     0字节={i['zero_byte']} 大小写冲突={i['case_conflicts']}")
    else:
        print("✅ SSOT 一致性检查通过")

    if args.emit or issues:
        _emit_event(
            "ssot_guardian_run",
            {
                "checked_at": _utc_now(),
                "auto_fix": args.auto_fix,
                "issues": issues,
                "unresolved_count": len(unresolved),
            },
        )

    if unresolved and args.warn_only:
        print(
            f"⚠️ --warn-only: {len(unresolved)} 项 drift 不阻塞 "
            f"(main 预存债 / 动态 drift, 见 memory decl-exec-gap-meta-pattern)"
        )
        return 0
    return 1 if unresolved else 0


if __name__ == "__main__":
    raise SystemExit(main())
