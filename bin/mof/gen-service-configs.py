#!/usr/bin/env python3
"""gen-service-configs — 从 services.yaml 生成调度配置 (launchd plist).

理想态调度契约 (P73 + governance-ssot-edit skill): plist 由注册生成, 不手写.
稳定锚点 (interpreter=stable-python3 → shutil.which) 杜绝 uv 临时路径炸弹.

用法:
  python3 bin/mof/gen-service-configs.py              # dry-run 打印 plist
  python3 bin/mof/gen-service-configs.py --write      # 生成写盘
  python3 bin/mof/gen-service-configs.py --check      # drift 检测 (plist vs services.yaml)
  python3 bin/mof/gen-service-configs.py --reality-check  # 注册表 vs 本机 launchd 现实 (E1-E4, 只读)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from xml.sax.saxutils import escape as _xml_escape

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from repo_root import canonical_root, install_root

_WORKSPACE_CACHE: Path | None = None


def workspace() -> Path:
    """本工具写的是机器级配置(~/Library/LaunchAgents), 必须锚定规范检出。

    2026-08-08 事故: 原实现用 parents[2], 于是在哪个 worktree 里跑就把 plist
    里的路径写成那个 worktree 的。多个 agent 在各自 worktree 触发后, omlx 网关 /
    autopilot / agora / cockpit 七个 plist 的程序路径先后被改写成
    ws-mass-deletion-gate、ws-observability-impl…… 全部失效。
    worktree 是临时的, 机器级配置不能指向它。

    解析规则只有一份, 在 bin/lib/repo_root.py:canonical_root() —— 它定位不到规范检出时
    raise, 而不是退回 __file__。原实现在环境变量与 ~/Workspace 都不命中时恰恰退回了
    __file__, 也就是把上面那类事故重新打开。

    惰性: 无规范检出时 raise 是规定行为, 但 `bin/ops/cli.py` 与单元测试只要本文件的
    纯函数(路径展开/plist 生成), 不该被 import 副作用判死。只有真要落笔机器级配置
    的那条调用路径才付这个解析。
    """
    global _WORKSPACE_CACHE
    if _WORKSPACE_CACHE is None:
        _WORKSPACE_CACHE = canonical_root()
    return _WORKSPACE_CACHE


def services_yaml_path() -> Path:
    return workspace() / ".omo" / "_truth" / "registry" / "services.yaml"


RUNTIME_ROOTS = ("checkout", "install")

STATE_ROOT_ENV = "OMOSTATION_STATE_ROOT"
# 「写根已分区」的定义随声明的码面而不同: 码在检出的服务，写跟检出走是 ADR-0456
# 未声明 profile 时的合法不变量；码已改到安装位的服务，写留在检出才是本轮要照出来的形状。
STATE_ROOT_OK_STATES = {
    "checkout": frozenset({"checkout", "undeclared"}),
    "install": frozenset({"profile"}),
}


def service_root(svc: dict) -> Path:
    """这一条服务的树根 —— 只由注册表内容决定，绝不看 env / CLI flag / cwd。

    为什么不做成参数或环境变量：E1 判据 run_e1_drift() 调的是无 flag 无 env 的
    `--check --json`，门禁调用点同样无参。任何调用侧选根的方式都会让 --write 与
    --check 走两个根，11 条相对入口当场全报 drift —— 那是测量装置没对齐，不是现实。

    install 缺席时报错而不是退回检出根：一份写着安装位、跑的却是检出的 plist，
    正是 ADR-0456 B4b 要消灭的那个谎。
    """
    selector = svc.get("runtime_root", "checkout")
    who = str(svc.get("label") or svc.get("id") or "?")
    if selector == "checkout":
        return workspace()
    if selector == "install":
        root = install_root()
        if root is None:
            raise ValueError(
                f"{who}: runtime_root=install 但运行时安装位不存在 —— 拒绝退回检出根 (ADR-0456 B4b)"
            )
        return root
    raise ValueError(f"{who}: runtime_root 取值非法 {selector!r} (允许: {'|'.join(RUNTIME_ROOTS)})")


def _is_transient_uv_path(p: str) -> bool:
    """uv 拥有生命周期的路径: GC 后失效或会切版本, 不能作为服务解释器落进 plist。"""
    return ".cache/uv" in p or "/.tmp" in p or "/.venv/bin" in p or "/.venv/" in p


def _which_stable(name: str) -> str | None:
    """在**过滤掉 uv 临时目录**的 PATH 上解析可执行名。

    2026-09-30: `resolve_interpreter` 的裸名分支原先用裸 `shutil.which(spec)`,
    而 `make gac-local-gate` 展开为 `uv run --with pyyaml python ...` —— uv 会把
    临时 venv 提到 PATH 最前, 于是 `shutil.which("python3")` 返回
    `/Users/xiamingxing/.cache/uv/builds-v0/.tmpXXXX/bin/python3`, 随即被本模块
    自己的守卫判为违规。表现为 `service-config-validate` / `service-config-drift`
    双双 FAIL, 且因为 service-config-validate 是 governance-semantic 的 blocking
    子检查, 连带把整个治理门禁翻转 —— **门禁用自身临时运行时污染了它要校验的产物**。

    这不是配置漂移: 用稳定解释器直接跑同一命令 `violation_count=0`。
    """
    for path in os.environ.get("PATH", "").split(os.pathsep):
        # 跳过 uv 临时目录 / uv 管理的 .venv 入口 (uv run 会把 .venv/bin 提到 PATH 最前)
        if _is_transient_uv_path(path):
            continue
        p = shutil.which(name, path=path)
        if p and not _is_transient_uv_path(p):
            return p
    return None


def _stable_python3() -> str:
    # Prefer machine-stable installations before scanning PATH.  `uv run`
    # prepends temporary/venv directories and, after those are skipped, can
    # make `/usr/bin/python3` win even when the installed plist was generated
    # with Homebrew Python.  A generator/check pair must choose one identity
    # independent of the caller's environment.
    for candidate in ("/opt/homebrew/bin/python3", "/usr/local/bin/python3"):
        if Path(candidate).is_file():
            return candidate

    return _which_stable("python3") or "/opt/homebrew/bin/python3"


INTERPRETERS = {"stable-python3": _stable_python3}


def _cron_tokens(svc: dict) -> set[str]:
    """Entry 的可匹配 token 集: id 尾段 (含连字符变体) + 显式 crontab_token。"""
    service_id = str(svc.get("id") or "")
    tail = service_id.rsplit(".", 1)[-1]
    tokens = {tail, tail.replace("_", "-")}
    token = svc.get("crontab_token")
    if isinstance(token, str) and token.strip():
        tokens.add(token.strip())
    return {t for t in tokens if len(t) >= 4}


def _cron_admission_violation(svc: dict) -> str | None:
    """Cron 准入 (BET-Y1Q4-T16): enabled cron 条目必须携带至少一个能与 crontab
    行匹配的 token — entrypoint basename 词边界命中 id 尾段, 或显式 crontab_token
    (显式声明即放行, 现实性由 ops check-signals 对本机 crontab 核验)。
    拒绝 `projects/omo` 类占位 entrypoint 无 token 混进注册表 (批次 18 误判根因)。
    仅校验 enabled=true (存量 disabled 占位 grandfather)。"""
    if not svc.get("enabled", True):
        return None
    service_id = str(svc.get("id") or "?")
    program = svc.get("program") or {}
    entrypoint = program.get("entrypoint") if isinstance(program, dict) else None
    if not isinstance(entrypoint, str) or not entrypoint.strip():
        return f"{service_id}: cron generator requires program.entrypoint"
    declared = svc.get("crontab_token")
    if isinstance(declared, str) and declared.strip():
        return None
    text = entrypoint.rsplit("/", 1)[-1]
    for token in _cron_tokens(svc):
        if re.search(rf"(?<![A-Za-z0-9_-]){re.escape(token)}(?![A-Za-z0-9_-])", text):
            return None
    return (
        f"{service_id}: cron 准入失败 — entrypoint basename 与 id 尾段词边界不匹配且无 crontab_token"
        f" (entrypoint={entrypoint!r})"
    )


def validate_service_declaration(svc: dict) -> list[str]:
    """Validate fields required before a launchd plist or crontab line can be generated."""
    service_id = str(svc.get("id") or "?")
    violations: list[str] = []
    if not svc.get("id"):
        violations.append("service 缺必填 id")
    scheduler = svc.get("scheduler")
    if not scheduler:
        violations.append("service 缺必填 scheduler")
    if "runtime_root" in svc and scheduler != "launchd":
        # 本生成器不写 crontab，挂在非 launchd 条目上的 runtime_root 没有消费者 ——
        # 声明它等于留一条"看着有根、实际没人读"的半镜像。
        violations.append(f"{service_id}: runtime_root 只适用于 scheduler=launchd 条目")
    elif svc.get("runtime_root", "checkout") not in RUNTIME_ROOTS:
        violations.append(
            f"{service_id}: runtime_root 取值非法 {svc.get('runtime_root')!r} (允许: {'|'.join(RUNTIME_ROOTS)})"
        )
    # require_kernel_root_match (E6) 与 require_state_root_partitioned (E7) 是同一形状的
    # 两个准入开关: 缺省 false = 只观测。它们必须挂在声明了 runtime_root 的 launchd 条目上
    # —— 没有声明根就没有「另一个根」可比，挂错位置的开关和被它要防的半镜像是同一个形状。
    for _pin_key in ("require_kernel_root_match", "require_state_root_partitioned"):
        if _pin_key in svc:
            if "runtime_root" not in svc:
                violations.append(f"{service_id}: {_pin_key} 需要条目先声明 runtime_root")
            if svc.get(_pin_key) is not True:
                violations.append(
                    f"{service_id}: {_pin_key} 只接受 true (缺省即不声明)"
                )
    if scheduler == "cron":
        violation = _cron_admission_violation(svc)
        if violation:
            violations.append(violation)
        return violations
    if scheduler != "launchd" or not svc.get("enabled", True) or not svc.get("generate", True):
        return violations
    if not isinstance(svc.get("label"), str) or not svc["label"].strip():
        violations.append(f"{service_id}: launchd generator requires label")
    program = svc.get("program")
    if not isinstance(program, dict) or not isinstance(program.get("interpreter"), str) or not program["interpreter"].strip():
        violations.append(f"{service_id}: launchd generator requires program.interpreter")
    if not isinstance(program, dict) or not isinstance(program.get("entrypoint"), str) or not program["entrypoint"].strip():
        violations.append(f"{service_id}: launchd generator requires program.entrypoint")
    return violations


def load_services(path: Path | None = None) -> list[dict]:
    reg = path or services_yaml_path()
    docs = [d for d in yaml.safe_load_all(reg.read_text(encoding="utf-8")) if d]
    return (docs[-1] if docs else {}).get("services", []) or []


def _launchd_dir() -> Path:
    return Path.home() / "Library" / "LaunchAgents"


def _resolve_path(p: str, root: Path | None = None) -> str:
    """~ 展开、绝对路径原样、其余相对 root（缺省 = 规范检出根）。

    原实现无条件 `WORKSPACE / p`, 于是 "~/.local/bin/x" 变成
    "<workspace>/~/.local/bin/x" —— 带字面量 ~ 的死路径。

    root 由 service_root(svc) 传入，不得由调用侧参数或环境变量决定（见该函数 docstring）。
    """
    p = str(p)
    if p.startswith("~"):
        return str(Path(p).expanduser())
    if p.startswith("/"):
        return p
    return str((root if root is not None else workspace()) / p)


def resolve_interpreter(spec: str) -> str:
    if spec in INTERPRETERS:
        interp = INTERPRETERS[spec]()
    elif spec.startswith("/") or spec.startswith("~"):
        interp = str(Path(spec).expanduser())
    else:
        # 未知别名原样落进 ProgramArguments[0] 会生成 "shell"、"uv" 这种
        # 不存在的程序名, launchd 静默起不来。宁可在生成期炸, 不要写坏 plist。
        # 2026-09-30: 必须走 _which_stable 而非裸 shutil.which —— 裸 which 在
        # `uv run` 下会解析到 uv 临时解释器, 见 _which_stable 的 docstring。
        resolved = _which_stable(spec)
        if not resolved:
            raise ValueError(
                f"未知 interpreter {spec!r} — 请用 {sorted(INTERPRETERS)} "
                f"或绝对路径 (services.yaml 里写 shell/uv 这类别名不受支持)"
            )
        interp = resolved
    # 校验禁 uv 临时路径 (治 P2 + uv run 时 shutil.which 返回 .tmp 的坑 — PR#77 不彻底)
    if ".cache/uv/builds" in interp or "/.tmp" in interp or "/.venv/bin" in interp:
        raise ValueError(f"interpreter 含 uv 临时路径 (禁, uv GC 后失效): {interp}")
    return interp


def _plist_program_args(plist_xml: str) -> list[str]:
    """从生成的 plist XML 里取 ProgramArguments 的字符串项(用于写盘前自检)。"""
    import re

    m = re.search(r"<key>ProgramArguments</key>\s*<array>(.*?)</array>", plist_xml, re.DOTALL)
    if not m:
        return []
    return re.findall(r"<string>(.*?)</string>", m.group(1), re.DOTALL)


def _strip_xml_comments(text: str) -> str:
    """剔除 XML 注释块 (<!-- ... --> 含多行); 注释是文档, 不参与 drift 判定."""
    return re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)


def _plist_equivalent(existing: str, generated: str) -> bool:
    """语义等价判定: plistlib 解析后深比较.

    BET-Y2Q4-T10-349: 2026-11-10 模板 bin/ops/launchd/*.plist 手工补解释器
    NOTE 文档并整份覆盖本机 (LAUNCHD-PLIST-INSTALLED-DIVERGED 的正确处置),
    而生成器从不产注释; 本机 plist 另用紧凑排版 —— 逐文本对比自此对所有
    本机 --check 永久假红。plistlib 解析后注释与排版自然消失, 只比配置语义;
    任一侧解析失败 (malformed) 回退剥注释文本对比, 保守判 drift。
    """
    try:
        return plistlib.loads(existing.encode()) == plistlib.loads(generated.encode())
    except Exception:
        return _strip_xml_comments(existing).strip() == _strip_xml_comments(generated).strip()


def _plist_field_diffs(existing: str, generated: str) -> list[str]:
    """语义差异的顶层字段名 —— 让 drift 读数可行动。

    债条目 OMO-DEBT-GATE-SERVICE-CONFIG-DRIFT-HOST-STATE-INPUT-NO-PROVENANCE:
    原先只报 label, 排障要另造 plistlib 装置去比出「到底哪个字段不一样」。
    任一侧解析失败 (含 plist 缺失时的空串) 返回 ["<unparseable>"]。
    """
    try:
        left = plistlib.loads(existing.encode())
        right = plistlib.loads(generated.encode())
    except Exception:
        return ["<unparseable>"]
    if not isinstance(left, dict) or not isinstance(right, dict):
        return ["<unparseable>"]
    return [key for key in sorted(set(left) | set(right)) if left.get(key) != right.get(key)]


def _iso_mtime(path: Path) -> str | None:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat()
    except OSError:
        return None


def gen_launchd_plist(svc: dict) -> str:
    label = svc["label"]
    root = service_root(svc)
    interp = resolve_interpreter(svc["program"]["interpreter"])
    # entrypoint 是「解释器的第一个参数」, 可能是脚本路径, 也可能是 flag。
    # 原实现无条件 `_resolve_path`, 于是 `-c` / `-B` 这类 flag 被拼成
    # "<service_root>/-c" —— launchd 拿它当脚本执行, 当场 exit 127
    # (`<cwd>/-c: No such file or directory`), 而 plist 看着生成成功。
    # 影响: services.yaml 里 7 个 `entrypoint: -c` 的服务全部会渲染成坏 plist。
    entry_spec = svc["program"]["entrypoint"]
    entry = entry_spec if entry_spec.startswith("-") else _resolve_path(entry_spec, root)
    args = [interp, entry, *svc["program"].get("args", [])]
    prog_xml = "".join(f"        <string>{_xml_escape(a)}</string>\n" for a in args)
    watch = svc.get("watch_paths", [])
    watch_xml = "".join(f"        <string>{_xml_escape(str(root / w))}</string>\n" for w in watch)
    env = svc.get("environment", {})
    env_xml = ""
    if env:
        items = "".join(
            f"        <key>{_xml_escape(k)}</key>\n        <string>{_xml_escape(v)}</string>\n"
            for k, v in env.items()
        )
        env_xml = f"    <key>EnvironmentVariables</key>\n    <dict>\n{items}    </dict>\n"
    res = svc.get("resilience", {})
    keepalive_xml = ""
    # always = 无条件常驻(退出即拉起); crashed = 仅崩溃后拉起。
    # 此前只认 crashed, 声明 always 的服务会静默失去常驻语义 ——
    # plist 看着生成成功, 但服务退出后不会被拉起, 且当场看不出来。
    if res.get("keepalive") == "always":
        keepalive_xml = "    <key>KeepAlive</key>\n    <true/>\n"
    elif res.get("keepalive") == "crashed":
        keepalive_xml = (
            "    <key>KeepAlive</key>\n    <dict>\n        <key>Crashed</key>\n        <true/>\n    </dict>\n"
        )
    throttle = res.get("throttle_interval")
    throttle_xml = f"    <key>ThrottleInterval</key>\n    <integer>{throttle}</integer>\n" if throttle else ""
    # trigger: interval → StartInterval (此前静默丢弃: interval 型服务退化成
    # RunAtLoad 一次性, load 后永不再调度 —— 角色 jobs 40min 水位 stale 的根因)
    trigger = svc.get("trigger", "")
    interval_sec = svc.get("interval_sec")
    start_interval_xml = (
        f"    <key>StartInterval</key>\n    <integer>{int(interval_sec)}</integer>\n"
        if trigger == "interval" and interval_sec else ""
    )
    # BET-Y2Q4-T10-349: working_directory —— 11-10 手工修复回填 SSOT。
    # 缺它时 bash -c 链依赖绝对路径, launchd 默认 cwd 下易踩相对路径坑。
    wd = svc.get("working_directory")
    wd_xml = (
        f"    <key>WorkingDirectory</key>\n    <string>{_xml_escape(_resolve_path(wd, root))}</string>\n"
        if wd
        else ""
    )
    # trigger: calendar → StartCalendarInterval(此前不支持: 每日定时的服务只能手写
    # plist, 全仓 4 个 calendar 型服务全是 generate:false 手工件 —— 2026-09-29)
    # BET-Y2Q4-T10-349: 支持 list[dict] 多时刻 (如每小时 :05/:35)。
    # 单 dict 声明保持单 dict 渲染 —— 与本机存量 (老生成器产物) 及 launchd
    # 等价形态一致; 统一改 array 会让 plistlib 语义对比对存量 plist 报假 drift
    # (dict != [dict], 尽管 launchd 运行时两者等价)。
    cal = svc.get("calendar") or {}
    start_calendar_xml = ""
    if trigger == "calendar" and cal:
        def _iv_pairs(iv: dict) -> str:
            pairs = ""
            if iv.get("Hour") is not None:
                pairs += f"<key>Hour</key><integer>{int(iv['Hour'])}</integer>"
            if iv.get("Minute") is not None:
                pairs += f"<key>Minute</key><integer>{int(iv['Minute'])}</integer>"
            return pairs

        if isinstance(cal, list):
            items = "".join(f"        <dict>{_iv_pairs(iv)}</dict>\n" for iv in cal)
            start_calendar_xml = f"    <key>StartCalendarInterval</key>\n    <array>\n{items}    </array>\n"
        else:
            start_calendar_xml = f"    <key>StartCalendarInterval</key>\n    <dict>{_iv_pairs(cal)}</dict>\n"
    run_at_load_xml = "    <key>RunAtLoad</key>\n    <true/>\n" if svc.get("run_at_load") else ""
    out = svc.get("outputs", {})
    # 与 entrypoint 同样要过 _resolve_path —— 否则 "~/Library/Logs/x.log" 会被
    # 拼成 "<workspace>/~/Library/Logs/x.log"(带字面量 ~ 的死路径)。
    # 2026-08-08 修 entrypoint 时漏了这里, 同一个 bug 换了个字段。
    stdout_xml = (
        f"    <key>StandardOutPath</key>\n    <string>{_xml_escape(_resolve_path(out['stdout'], root))}</string>\n"
        if out.get("stdout")
        else ""
    )
    stderr_xml = (
        f"    <key>StandardErrorPath</key>\n    <string>{_xml_escape(_resolve_path(out['stderr'], root))}</string>\n"
        if out.get("stderr")
        else ""
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0">\n<dict>\n'
        f"    <key>Label</key>\n    <string>{_xml_escape(label)}</string>\n"
        "    <key>ProgramArguments</key>\n    <array>\n"
        f"{prog_xml}    </array>\n"
        + (f"    <key>WatchPaths</key>\n    <array>\n{watch_xml}    </array>\n" if watch else "")
        + wd_xml
        + env_xml
        + keepalive_xml
        + throttle_xml
        + run_at_load_xml
        + start_interval_xml
        + start_calendar_xml
        + stdout_xml
        + stderr_xml
        + "</dict>\n</plist>\n"
    )


NAMESPACE_KEY = "launchd_namespace"
HOST_KEY = "host"
EXEMPT_CLASSES = {"external", "unclassified", "owned"}


def local_hostname() -> str | None:
    """本机 LocalHostName (scutil)。任何失败返回 None —— 调用方按 fail-closed 处理,
    不得以「测不了」折算成绿 (反指标: 无读数 ≠ 匹配)。"""
    try:
        out = subprocess.run(
            ["scutil", "--get", "LocalHostName"],
            capture_output=True, text=True, timeout=5, check=False,
        )
        value = out.stdout.strip()
        return value if out.returncode == 0 and value else None
    except Exception:
        return None


def _registry_docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text(encoding="utf-8")) if d]


def load_namespace_policy(path: Path) -> dict:
    """读取 launchd 命名空间分区 (与 services 同文档, 不是独立文档)。

    分区必须是**注册表数据**而非代码常量: "哪些 label 归本仓管"是会随
    新服务增长的判断, 写在代码里就等于每次判断都要改生成器。

    放置位置是硬约束: `load_services()` 取 docs[-1]["services"], 若把本块
    做成第三个 YAML 文档, docs[-1] 就变成只有 namespace 的文档 → services
    解析为空列表 → --check 在零服务上"漂移 0"通过。门禁自己变成假绿。
    """
    for doc in reversed(_registry_docs(path)):
        if NAMESPACE_KEY in doc:
            policy = doc[NAMESPACE_KEY] or {}
            return {
                "workspace_prefixes": list(policy.get("workspace_prefixes") or []),
                "exempt_labels": list(policy.get("exempt_labels") or []),
                "dev_label_prefix": str(policy.get("dev_label_prefix") or ""),
            }
    return {}


def match_workspace_prefix(label: str, prefixes: list[str]) -> str | None:
    """点段边界匹配, 不是字符串前缀。

    `com.omo` 是 `com.omostation` 的字符串前缀, 但不是它的点段前缀 ——
    用 startswith 会把 23 条 com.omostation.* 划进 com.omo, 分区看着完整,
    实际把两个命名空间的归属混成一份。
    """
    for prefix in prefixes:
        if label == prefix or label.startswith(prefix + "."):
            return prefix
    return None


def classify_label(label: str, policy: dict) -> str:
    """workspace / external / unclassified / unmanaged_unknown。

    classification 拼错时落到 unmanaged_unknown(分区外), 而不是默认当成 external:
    后者会让一条本仓服务静默退出等式。E4 的非法分类断言在同一份数据上另行报出。
    """
    if match_workspace_prefix(label, policy.get("workspace_prefixes", [])):
        return "workspace"
    for item in policy.get("exempt_labels", []):
        if item.get("label") == label:
            classification = str(item.get("classification") or "")
            return classification if classification in EXEMPT_CLASSES else "unmanaged_unknown"
    return "unmanaged_unknown"


def enumerate_launchd_plists(launchd_dir: Path) -> list[dict]:
    """本机 LaunchAgents 现实。用 plutil 解析, 不用 plistlib。

    实测 56 条 plist 全部可被 plutil 解析, 但其中 2 条
    (com.omostation.expiry-radar / com.omostation.zhixing-host-drift) 的注释里
    含 `--`, plistlib/expat 因此拒绝 —— 而 launchd 照跑。用 plistlib 枚举本机现实
    会静默丢掉这两条正在跑的常驻 (bin/gac/meta-doctor.py:364 就是 try/except continue)。
    所以枚举走 plutil, plistlib 的拒绝单独作为 E3 的 lint 债报告。
    """
    rows: list[dict] = []
    for path in sorted(launchd_dir.glob("*.plist")):
        result = subprocess.run(
            ["/usr/bin/plutil", "-convert", "json", "-o", "-", str(path)],
            capture_output=True,
            text=True,
            check=False,
        )
        payload = {}
        if result.returncode == 0:
            try:
                payload = json.loads(result.stdout)
            except ValueError:
                payload = {}
        # plutil 对 JSON 数组同样返回 rc=0 (它是合法 JSON), 所以 payload 不保证是
        # dict。此前直接 `payload.get(...)` 会在非 dict 上抛 AttributeError,
        # 使 reality-check 崩溃退出而非产出 findings —— 门禁在真正需要它报警的
        # 那一刻反而失效(2026-10-06 实测: 注入 JSON 数组后 rc=0 + traceback)。
        # 这类文件正是被外部程序把"启动命令数组"写进 .plist 的产物, 必须照样
        # 被枚举出来交给 E4 判为 unparseable, 而不是让枚举器先崩。
        if not isinstance(payload, dict):
            payload = {}
        args = payload.get("ProgramArguments") or []
        if isinstance(args, str):
            args = [args]
        rows.append(
            {
                "file": path.name,
                "path": path,
                "label": str(payload.get("Label") or path.stem),
                # 非 dict payload (JSON 数组伪 plist) 已归一为 {}, bool({}) 为
                # False → 落进 E4 unparseable, 正是我们要的判定。
                "plutil_ok": result.returncode == 0 and bool(payload),
                "blob": json.dumps(payload, ensure_ascii=False),
                "program_arguments": [str(a) for a in args],
            }
        )
    return rows


def plist_strict_well_formed(path: Path) -> bool:
    try:
        plistlib.loads(path.read_bytes())
        return True
    except Exception:
        return False


def declared_labels(services: list[dict]) -> set[str]:
    return {str(svc["label"]) for svc in services if isinstance(svc.get("label"), str) and svc["label"].strip()}


def run_e1_drift() -> dict:
    """E1 = 现有 --check 逐字节原样调用 (不改环境、不改注册表解析)。

    不传 OMOSTATION_ROOT: --check 的根解析维持 canonical, 生成文本里的相对
    entrypoint 才会与已安装 plist 一致。若在 worktree 里改根, 16 条相对路径服务
    会全部报 drift —— 那是测量方法造假, 不是现实。
    """
    cmd = [sys.executable, str(Path(__file__).resolve()), "--check", "--json"]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    try:
        payload = json.loads(result.stdout)
    except ValueError:
        return {"status": "error", "drift_count": None, "detail": (result.stderr or result.stdout)[:200]}
    if payload.get("skipped"):
        return {"status": "skipped", "drift_count": None, "reason": payload.get("reason", "")}
    return {
        "status": "ok" if payload.get("ok") else "drift",
        "drift_count": int(payload.get("drift_count", 0)),
        "drifts": list(payload.get("drifts") or [])[:20],
    }


_BASE_STATES = ("equal", "behind", "diverged", "unknown")


def _git_field(root: Path, *args: str) -> str | None:
    """git 事实取值器: 任何失败(非仓库、ref 不存在、超时、空输出)一律 None, 不折算成别的值。

    None 与「取到了」在读数上必须可分 —— `unknown` 不是 `equal`。
    """
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def measured_base(registry_path: Path, root: Path | str | None) -> dict:
    """这份现实核对读数是在**哪棵树**上量出来的 —— 纯观测面, 不进 findings、不影响 ok。

    起因 (2026-10-20 实测): 同一台机同一小时内两次 `--reality-check --json` 读出
    `e2_undeclared` = 5 与 0。差的 5 条是已合入 `origin/main` 的 observe-only 登记,
    而第一次的测量根是本地 main (落后 29 个 commit) —— 机器侧零变化, 77 个 plist 前后一致。
    注册表侧读的是当前检出, 这本身是 ADR-0456 规定的读面; 缺陷在输出面: 22 个键里
    没有任何字段说明基座, 于是「注册表落后于本机现实(真债)」与「测量装置落后于远端(假债)」
    不可区分。B4b 分批切换唯一依赖的就是这张门, 所以它必须自报基座。

    git 事实跟着**注册表所在的检出**走, 不是跟着 `root` 走: 基座要说的是「这些数字来自哪棵树」,
    而注册表就是被量的那半侧。`root` 与注册表可以不同根 —— 在 worktree 里跑 CLI 时
    `workspace()` 解析到 canonical 检出, 拿它的 HEAD 去标注 worktree 的注册表就是假证词。
    证不出一棵树(registry 不在任何仓库里)就给 unknown, 不退回任何猜测的根。
    """
    root_path = Path(root) if root is not None else None
    toplevel = _git_field(registry_path.parent, "rev-parse", "--show-toplevel")
    git_root = Path(toplevel) if toplevel else None
    for candidate in (git_root, root_path):
        if candidate is not None:
            try:
                shown = str(registry_path.relative_to(candidate))
                break
            except ValueError:
                continue
    else:
        shown = str(registry_path)

    try:
        digest = hashlib.sha256(registry_path.read_bytes()).hexdigest()[:12]
    except OSError:
        digest = None

    head = _git_field(git_root, "rev-parse", "--short", "HEAD") if git_root else None
    origin_main = _git_field(git_root, "rev-parse", "--short", "origin/main") if git_root else None
    behind_raw = _git_field(git_root, "rev-list", "--count", "HEAD..origin/main") if git_root else None
    ahead_raw = _git_field(git_root, "rev-list", "--count", "origin/main..HEAD") if git_root else None
    behind = int(behind_raw) if behind_raw is not None and behind_raw.isdigit() else None
    ahead = int(ahead_raw) if ahead_raw is not None and ahead_raw.isdigit() else None

    if head is None or origin_main is None:
        state = "unknown"
    elif head == origin_main:
        state = "equal"
    elif behind and not ahead:
        state = "behind"
    else:
        state = "diverged"
    assert state in _BASE_STATES
    return {
        "registry_file": shown,
        "registry_sha256": digest,
        "head": head,
        "origin_main": origin_main,
        "base_state": state,
        "behind_count": behind,
    }


ENTRYPOINT_SCRIPT_SUFFIXES = (".sh", ".py")
KERNEL_PIN_STATES = ("ok", "pinned_other_root", "undetermined")


def _entrypoint_script(argv: list[str], root: Path) -> Path | None:
    """argv 中归属于 `root` 的那份入口脚本; 认不出就返回 None —— 不得算通过。"""
    for token in argv:
        candidate = Path(token)
        if not candidate.is_absolute() or not token.endswith(ENTRYPOINT_SCRIPT_SUFFIXES):
            continue
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if not resolved.is_file():
            continue
        try:
            resolved.relative_to(root)
        except ValueError:
            continue
        return resolved
    return None


def kernel_root_pins(services: list[dict], rows: list[dict], roots: dict[str, Path | None]) -> list[dict]:
    """E6 —— 入口脚本**内容**里钉住的根, 是否等于注册表声明的 `runtime_root`。

    E1 比较的是 plist 文本与注册表渲染结果, 也就是 argv; argv 指到安装位的 wrapper
    即算合规。真正决定码面的是 wrapper 里的 `--project` / 字面量路径, 它在 argv 之外,
    所以 E1=0 对「入口改道了、内核还钉着检出」结构性失明 —— 2026-10-23 实测常驻族
    6 条 `runtime_root: install` 服务, 两份 lib/resident-role-tick.sh 逐字节相同且都
    `exec uv run --project <检出>/projects/omo`。
    """
    by_label = {row["label"]: row for row in rows}
    out: list[dict] = []
    for svc in services:
        if not isinstance(svc, dict) or svc.get("scheduler") != "launchd":
            continue
        declared = svc.get("runtime_root")
        if declared not in RUNTIME_ROOTS:
            continue
        label = str(svc.get("label"))
        row = {"label": label, "declared_root": declared, "script": None,
               "state": "undetermined", "pinned_root": None, "pin_count": 0}
        root = roots.get(declared)
        other_name = "checkout" if declared == "install" else "install"
        other = roots.get(other_name)
        entry_row = by_label.get(label)
        if root is not None and other is not None and entry_row is not None:
            script = _entrypoint_script(list(entry_row.get("program_arguments") or []), Path(root))
            if script is not None:
                row["script"] = str(script)
                try:
                    body = script.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    body = None
                if body is not None:
                    needle = str(other)
                    row["pin_count"] = body.count(needle)
                    if row["pin_count"]:
                        row["state"] = "pinned_other_root"
                        row["pinned_root"] = other_name
                    else:
                        row["state"] = "ok"
        out.append(row)
    return out


def state_root_pins(services: list[dict], rows: list[dict], roots: dict[str, Path | None]) -> list[dict]:
    """E7 —— plist 自己声明的**写根** (EnvironmentVariables.OMOSTATION_STATE_ROOT), 落在哪个根。

    E1 与 E6 都是码面轴: 一个比 argv, 一个比入口脚本内容。`runtime_root` 的语义覆盖
    entrypoint / watch_paths / outputs, env 面不在其中 —— 所以「E1 保持 0」对「码已改道、
    写未改道」结构性失明。2026-10-26 本机实测: 8 条执行根在安装位的 plist, 其
    OMOSTATION_STATE_ROOT 全部仍钉检出 (com.l4.resident.execute.plist 为代表), 而 ADR-0456
    B4b 的每批验收「指向 Workspace 的 plist 43 → 0」至今靠人手工数。
    """
    profile_base = Path(roots.get("profile_base") or (Path.home() / ".local" / "state" / "omostation"))
    by_label = {row["label"]: row for row in rows}
    out: list[dict] = []
    for svc in services:
        if not isinstance(svc, dict) or svc.get("scheduler") != "launchd":
            continue
        declared = svc.get("runtime_root")
        if declared not in RUNTIME_ROOTS:
            continue
        label = str(svc.get("label"))
        row = {"label": label, "declared_runtime_root": declared,
               "declared_state_root": None, "state": "undetermined"}
        entry_row = by_label.get(label)
        if entry_row is None:
            # 未安装 ≠ plist 里没有写根键。两者在输出里必须不同形，否则「这条服务没装」会被
            # 读成「装了但没分区」，而 E5 已经在报未安装，折叠会让两轴互相掩盖。
            out.append(row)
            continue
        try:
            payload = json.loads(entry_row["blob"])
        except ValueError:
            payload = {}
        env: dict | None = None
        if isinstance(payload, dict):
            candidate = payload.get("EnvironmentVariables")
            if isinstance(candidate, dict):
                env = candidate
        raw = (env or {}).get(STATE_ROOT_ENV)
        if raw is None:
            # 键缺席与键存在但为空是两回事: 前者由 code_root() 兜底 (未声明 profile 的
            # 合法历史形状), 后者不是今日任何一条的形态, 不做折叠。
            row["state"] = "undeclared"
        else:
            resolved = str(Path(str(raw)).expanduser())
            row["declared_state_root"] = resolved
            checkout = roots.get("checkout")
            install = roots.get("install")
            if profile_base in Path(resolved).parents:
                row["state"] = "profile"
            elif checkout is not None and Path(resolved) == Path(checkout):
                row["state"] = "checkout"
            elif install is not None and Path(resolved) == Path(install):
                row["state"] = "install"
            else:
                row["state"] = "other"
        out.append(row)
    return out


def reality_check(
    registry_path: Path,
    launchd_dir: Path,
    e1: dict | None = None,
    workspace_root: Path | str | None = None,
    base: dict | None = None,
    kernel_roots: dict[str, Path | None] | None = None,
) -> dict:
    """注册表 vs 本机 launchd 现实的双向门禁 (只读)。"""
    services = load_services(registry_path)
    policy = load_namespace_policy(registry_path)
    rows = enumerate_launchd_plists(launchd_dir) if launchd_dir.is_dir() else []
    declared = declared_labels(services)
    e1 = e1 if e1 is not None else run_e1_drift()
    root_str = str(workspace_root or workspace())
    # 纯观测面: 下面所有判据都不读它, 它只随返回值一起出去 (spec §2 约束 1)。
    base = base if base is not None else measured_base(registry_path, workspace_root or workspace())

    buckets: dict[str, list[str]] = {"workspace": [], "external": [], "unclassified": [], "owned": [], "unmanaged_unknown": []}
    for row in rows:
        buckets[classify_label(row["label"], policy)].append(row["label"])
    scoped = [row for row in rows if root_str in row["blob"]]

    e2_gap = sorted(set(buckets["workspace"]) - declared)
    # T392: exempt 语义覆盖格式债 —— 「本仓不管」的条目, 其非标 plist 格式
    # (launchd 容错加载的裸 JSON 数组等) 也不归本仓报 (E3 严格解析 / E4 unparseable
    # 双面适用)。未豁免的格式问题仍然红。
    _exempt_label_set = {str(i.get("label") or "") for i in policy.get("exempt_labels", [])}
    e3_debt = sorted(
        row["label"]
        for row in rows
        if not plist_strict_well_formed(row["path"]) and row["label"] not in _exempt_label_set
    )

    findings: list[str] = []
    # E4-host 轴 (BET-Y2Q4-T10-392): 单机契约显式化 —— 声明钉死在哪台机,
    # 被拿到别的机器使用当场红; scutil 不可判定时 fail-closed (测不了 ≠ 绿)。
    docs_list = _registry_docs(registry_path)
    docs_body = docs_list[-1] if docs_list else {}
    declared_host = str(docs_body.get(HOST_KEY) or "").strip()
    local_host = local_hostname()
    if not declared_host:
        findings.append("E4 host 键缺失 —— 单机契约未显式化 (注册表正文顶层须有 host: <LocalHostName>)")
    elif local_host is None:
        findings.append("E4 host 轴无法判定 —— scutil 读 LocalHostName 失败 (fail-closed, 不以测不了记绿)")
    elif declared_host != local_host:
        findings.append(f"E4 host 不匹配 —— 声明 {declared_host} ≠ 本机 {local_host} (声明被拿到别的机器使用?)")
    unparseable = sorted(row["file"] for row in rows if not row["plutil_ok"])
    unparseable_blocking = [f for f in unparseable if Path(f).stem not in _exempt_label_set]
    unparseable_exempted = len(unparseable) - len(unparseable_blocking)
    if unparseable_blocking:
        findings.append(f"E4 plutil 无法解析的 plist (连 Label 都取不到): {unparseable_blocking}")
    prefixes = list(policy.get("workspace_prefixes") or [])
    if not prefixes:
        findings.append(f"E4 {NAMESPACE_KEY}.workspace_prefixes 缺失 → 分区不可证, 门禁 fail-closed")
    if len(prefixes) != len(set(prefixes)):
        findings.append("E4 workspace_prefixes 有重复项")
    exempt_items = [str(i.get("label") or "") for i in policy.get("exempt_labels", [])]
    if len(exempt_items) != len(set(exempt_items)):
        findings.append("E4 exempt_labels 有重复项")
    shadowed = [i for i in exempt_items if match_workspace_prefix(i, prefixes)]
    if shadowed:
        findings.append(f"E4 exempt 项被 workspace 前缀遮蔽 (死数据): {shadowed}")
    if buckets["unmanaged_unknown"]:
        findings.append(
            f"E4 未分区 label {len(buckets['unmanaged_unknown'])} 条: {sorted(buckets['unmanaged_unknown'])}"
        )
    bad_class = [str(i.get("label")) for i in policy.get("exempt_labels", []) if i.get("classification") not in EXEMPT_CLASSES]
    if bad_class:
        findings.append(f"E4 exempt classification 非法: {bad_class}")
    installed = {row["label"] for row in rows}
    if len(installed) != len(rows):
        findings.append("E4 同一 Label 出现在多个 plist 文件 (Label 与文件名不一致)")
    mismatched = sorted(row["file"] for row in rows if row["label"] != Path(row["file"]).stem)
    if mismatched:
        findings.append(f"E4 Label 与文件名不一致 (launchd 按内容注册, 工具按文件名核对): {mismatched}")
    if sum(len(v) for v in buckets.values()) != len(rows):
        findings.append(f"E4 分区不闭合: 分类 {sum(len(v) for v in buckets.values())} != 本机 {len(rows)}")
    dangling_exempt = sorted({i for i in exempt_items} - installed)
    if dangling_exempt:
        findings.append(f"E4 exempt 项已不在本机 (登记陈旧, 需删): {dangling_exempt}")
    # E5 = E2 的反方向。E2 只查「装了但没声明」(孤儿); 若不同时查「声明了但没装」,
    # 则一次批量误删可以完全静默 —— 2026-09-30 曾按 `generate: false` 误删 27 个
    # enabled 服务, E2 一声未响(它只看多出来的, 不看少掉的)。
    # 判据: `enabled` 决定「该不该在跑」, `generate` 只决定「谁写这个 plist」。
    #   enabled=true   -> 必须已装(无论 generate true/false: 后者是 observe-only,
    #                      ADR-0456 B3 登记它们正是为了「已装 label == 注册表」可证)
    #   enabled=false  -> 不得已装(保留条目是历史归档, 见 disabled_reason)
    enabled_labels = {
        str(svc.get("label"))
        for svc in services
        if isinstance(svc, dict)
        and svc.get("scheduler") == "launchd"
        and svc.get("label")
        and svc.get("enabled", True)
    }
    disabled_labels = {
        str(svc.get("label"))
        for svc in services
        if isinstance(svc, dict)
        and svc.get("scheduler") == "launchd"
        and svc.get("label")
        and not svc.get("enabled", True)
    }
    e5_missing = sorted(enabled_labels - installed)
    e5_residual = sorted(disabled_labels & installed)
    if e5_missing:
        findings.append(
            f"E5 注册表声明 enabled=true 但本机未安装 {len(e5_missing)} 条 "
            f"(服务在声明在跑却没装): {e5_missing}"
        )
    if e5_residual:
        findings.append(
            f"E5 注册表声明 enabled=false 但本机仍装着 {len(e5_residual)} 条 "
            f"(已禁用服务残留, 应移入 archived/ 或删除): {e5_residual}"
        )
    if e2_gap:
        findings.append(f"E2 本机已装但注册表未声明 {len(e2_gap)} 条: {e2_gap}")
    if e1["status"] == "drift":
        findings.append(f"E1 plist 与注册表漂移 {e1['drift_count']} 条: {e1.get('drifts', [])}")
    if e1["status"] == "error":
        findings.append(f"E1 --check 无法解析: {e1.get('detail', '')}")

    # E6 = 入口改道之后, 码面有没有跟着走。缺省只观测: 今日 6 条常驻服务全部命中,
    # 直接计入 findings 会让门禁翻红却不指向任何修复 (红≠修)。条目声明
    # require_kernel_root_match: true 才升级 —— 「把内核也改道」与「声明它已改道」
    # 因而不是两次动作, 而是同一次注册表编辑里的两行, 可逐批、可回退。
    roots = kernel_roots or {
        "checkout": Path(workspace_root or workspace()),
        "install": install_root(),
    }
    e6_rows = kernel_root_pins(services, rows, roots)
    strict_labels = {
        str(svc.get("label"))
        for svc in services
        if isinstance(svc, dict) and svc.get("require_kernel_root_match") is True
    }
    e6_blocking = [r for r in e6_rows if r["state"] != "ok" and r["label"] in strict_labels]
    e6_hits = [r for r in e6_rows if r["state"] != "ok"]
    if e6_blocking:
        findings.append(
            "E6 声明 require_kernel_root_match 但入口脚本内核未落到声明根 "
            f"{len(e6_blocking)} 条: {[(r['label'], r['state'], r['pinned_root']) for r in e6_blocking]}"
        )

    # E7 = 入口与内核都改道之后，**写**有没有跟着走。缺省同样只观测 —— 今日 8 条
    # runtime_root: install 的服务其 OMOSTATION_STATE_ROOT 全部仍钉检出，计入即翻红
    # 而改 plist 属 principal 的逐批授权面（红≠修，与 E6 同判据）。
    e7_rows = state_root_pins(services, rows, roots)
    e7_strict = {
        str(svc.get("label"))
        for svc in services
        if isinstance(svc, dict) and svc.get("require_state_root_partitioned") is True
    }
    e7_non_ok = [
        r for r in e7_rows
        if r["state"] not in STATE_ROOT_OK_STATES.get(r["declared_runtime_root"], frozenset())
    ]
    e7_blocking = [r for r in e7_non_ok if r["label"] in e7_strict]
    if e7_blocking:
        findings.append(
            "E7 声明 require_state_root_partitioned 但写根未落到 profile 状态根 "
            f"{len(e7_blocking)} 条: {[(r['label'], r['state'], r['declared_state_root']) for r in e7_blocking]}"
        )

    return {
        "ok": not findings,
        "findings": findings,
        "e1_status": e1["status"],
        "e1_drift": e1["drift_count"] if e1["drift_count"] is not None else -1,
        "e2_undeclared": len(e2_gap),
        "e2_undeclared_labels": e2_gap,
        "e3_lint_debt": len(e3_debt),
        "e3_malformed_labels": e3_debt,
        "e4_unparseable_exempted": unparseable_exempted,
        "e4_prefix_ok": not any(f.startswith("E4") for f in findings),
        "e5_enabled_missing": len(e5_missing),
        "e5_enabled_missing_labels": e5_missing,
        "e5_disabled_residual": len(e5_residual),
        "e5_disabled_residual_labels": e5_residual,
        "installed_total": len(rows),
        "workspace_scoped": len(scoped),
        "workspace_scoped_labels": sorted(row["label"] for row in scoped),
        "owned_installed": len(buckets["workspace"]),
        "owned_declared": len(buckets["workspace"]) - len(e2_gap),
        "unclassified": len(buckets["unclassified"]),
        "external": len(buckets["external"]),
        "registry_declared_total": len(declared),
        "dev_label_prefix": policy.get("dev_label_prefix", ""),
        "e6_kernel_pin": e6_rows,
        "e6_non_ok": len(e6_hits),
        "e6_non_ok_labels": sorted(r["label"] for r in e6_hits),
        "e6_blocking": len(e6_blocking),
        "e7_state_root": e7_rows,
        "e7_non_ok": len(e7_non_ok),
        "e7_non_ok_labels": sorted(r["label"] for r in e7_non_ok),
        "e7_checkout": sum(1 for r in e7_rows if r["state"] == "checkout"),
        "e7_profile": sum(1 for r in e7_rows if r["state"] == "profile"),
        "e7_undeclared": sum(1 for r in e7_rows if r["state"] == "undeclared"),
        "e7_states": {
            s: sum(1 for r in e7_rows if r["state"] == s)
            for s in sorted({str(r["state"]) for r in e7_rows})
        },
        "e7_blocking": len(e7_blocking),
        "measured_base": base,
    }


def reality_check_main(local_root: Path, registry: Path | None, as_json: bool) -> int:
    report = reality_check(
        registry or (local_root / ".omo" / "_truth" / "registry" / "services.yaml"),
        _launchd_dir(),
    )
    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(
            f"E1 drift={report['e1_drift']} ({report['e1_status']})  "
            f"E2 undeclared={report['e2_undeclared']}  E3 lint_debt={report['e3_lint_debt']}  "
            f"E4 prefix_ok={report['e4_prefix_ok']}"
        )
        print(
            f"本机 {report['installed_total']} = workspace {report['owned_installed']} + "
            f"unclassified {report['unclassified']} + external {report['external']}  |  "
            f"Workspace 作用域 {report['workspace_scoped']}"
        )
        b = report["measured_base"]
        print(
            f"入口内核根 E6: 声明 runtime_root {len(report['e6_kernel_pin'])} 条, "
            f"未落到声明根 {report['e6_non_ok']} 条 {report['e6_non_ok_labels']} "
            f"(其中 require_kernel_root_match 阻塞 {report['e6_blocking']} 条)"
        )
        print(
            f"写根 E7: 声明 runtime_root {len(report['e7_state_root'])} 条, "
            f"写根未分区 {report['e7_non_ok']} 条 "
            f"(全分类 {report['e7_states']}; "
            f"其中 require_state_root_partitioned 阻塞 {report['e7_blocking']} 条)"
        )
        b = report["measured_base"]
        print(
            f"测量基座: {b['base_state']}  HEAD={b['head']}  origin/main={b['origin_main']}"
            f"{'  behind=' + str(b['behind_count']) if b['behind_count'] else ''}  "
            f"registry={b['registry_file']}@{b['registry_sha256']}"
        )
        for f in report["findings"]:
            print(f"❌ {f}")
        if report["ok"]:
            print("✅ 注册表与本机 launchd 现实闭合")
    return 0 if report["ok"] else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--json", action="store_true", help="JSON 输出 (--check/--validate)")
    parser.add_argument("--validate", action="store_true", help="验注册自洽 (CI, 不依赖本机 plist)")
    parser.add_argument(
        "--reality-check",
        action="store_true",
        help="双向门禁 E1-E4 (注册表 vs 本机 ~/Library/LaunchAgents; 只读, 不写盘)",
    )
    parser.add_argument(
        "--registry",
        default="",
        help="--reality-check 用: 指定 services.yaml (默认取当前检出的那份)",
    )
    parser.add_argument(
        "--only",
        action="append",
        default=[],
        metavar="LABEL",
        help="--write 用: 只处理这些 launchd label (可重复)。默认全量, 缩小爆炸半径时才指定",
    )
    args = parser.parse_args()
    local_root = Path(__file__).resolve().parents[2]
    if args.reality_check:
        return reality_check_main(local_root, Path(args.registry) if args.registry else None, args.json)
    registry_path = (
        local_root / ".omo" / "_truth" / "registry" / "services.yaml"
        if args.validate
        else services_yaml_path()
    )
    # T265 判据①复发防呆 (2026-12-03, T390 复盘): --check/--write 读 canonical 注册表,
    # 不读本检出 —— 在 worktree 里跑会拿"别人的注册表"出读数而不自知 (T390 曾因此假绿 0 drift)。
    # stderr 不碰 --json 的 stdout 协议; --reality-check/--validate 走 local_root 不受影响。
    if not args.reality_check and not args.validate and local_root != workspace():
        print(
            f"⚠️  本检出 {local_root} 非规范检出 —— --check/--write 比对的是 {registry_path}"
            " (canonical_root), 不是本目录的注册表; 要测本检出请用 --reality-check / --validate"
            " (pitfalls T265 判据①)",
            file=sys.stderr,
        )
    if not registry_path.exists():
        print(f"❌ 注册不存在: {registry_path}", file=sys.stderr)
        return 1
    services = load_services(registry_path)
    if args.validate:
        # 验注册自洽 (CI 可验, 不依赖本机 plist). 治 service-config-drift gate 在 CI 无本机 plist 的设计问题.
        violations: list[str] = []
        for svc in services:
            if not svc.get("enabled", True):
                continue
            violations.extend(validate_service_declaration(svc))
            if svc.get("scheduler") == "launchd" and not svc.get("generate", True):
                continue
            try:
                resolve_interpreter(svc.get("program", {}).get("interpreter", ""))
            except ValueError as e:
                violations.append(f"{svc.get('id', '?')}: {e}")
            # GHA 调度验 schedule_ref 存在 (治 P4 元递归全覆盖 — 引导扇区 GHA 声明可证, CI 可验仓库内)
            if svc.get("scheduler") == "gha":
                sched_ref = svc.get("schedule_ref")
                if not sched_ref:
                    violations.append(f"{svc.get('id', '?')}: gha 调度缺 schedule_ref")
                elif not (local_root / sched_ref).is_file():
                    violations.append(f"{svc.get('id', '?')}: schedule_ref 不存在 {sched_ref}")
        report = {
            "ok": not violations,
            "violation_count": len(violations),
            "violations": violations,
        }
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 1
    launchd_dir = _launchd_dir()
    launchd_observer_available = launchd_dir.is_dir()
    # --only 拼错的 label 会被循环条件静默吞掉，--write 照样"成功"退出 0 ——
    # 改道时这正是最坏形状：以为改了 6 条，实际一条没动。当场拒绝。
    if args.only:
        generator_owned = {
            svc.get("label")
            for svc in services
            if svc.get("scheduler") == "launchd" and svc.get("enabled", True) and svc.get("generate", True)
        }
        unknown = sorted(set(args.only) - generator_owned)
        if unknown:
            for label in unknown:
                print(f"❌ --only {label}: 不是生成器自有 launchd 服务 — 拒绝执行", file=sys.stderr)
            return 1
    drifts: list[str] = []
    drift_details: list[dict] = []
    bad_services: list[str] = []
    # 实际比对了几个服务 —— 「零比对」与「比对完没差异」必须可读数区分,
    # 否则 generate:false 全面化之后 (--check 会跳过它们) 门禁报的是
    # 「0 drift / ok」而比较对象个数是 0, 读起来像「查过了」。
    compared = 0
    for svc in services:
        if not svc.get("enabled", True) or svc.get("scheduler") != "launchd":
            continue
        # generate: false —— 注册表只"记录"这个服务的生命周期(供 wsvc 观测),
        # plist 的源头在别处(如 ~/omlx-orchestration/launchd/)。不声明这一点,
        # 生成器会拿注册表里的简化描述去覆盖手写 plist —— 2026-08-08 就是这样
        # 把 omlx 网关等 7 个 plist 写成了死路径。
        if not svc.get("generate", True):
            continue
        if args.only and svc.get("label") not in args.only:
            continue
        declaration_errors = validate_service_declaration(svc)
        if declaration_errors:
            for error in declaration_errors:
                print(f"❌ {error}", file=sys.stderr)
            bad_services.extend(declaration_errors)
            continue
        if args.check and not launchd_observer_available:
            continue
        try:
            plist = gen_launchd_plist(svc)
        except ValueError as exc:
            print(f"❌ {svc.get('label', svc.get('id', '?'))}: {exc}", file=sys.stderr)
            bad_services.append(str(exc))
            continue
        target = launchd_dir / f"{svc['label']}.plist"

        # 生成期最后一道: 程序路径不存在就不写。写进去的是"看着已登记、
        # 实际起不来"的 plist, 比不写更糟 —— 出事时没人会去核对路径。
        missing = [a for a in _plist_program_args(plist) if a.startswith("/") and not Path(a).exists()]
        if missing:
            print(
                f"❌ {svc['label']}: 程序路径不存在 {missing} — 拒绝写入",
                file=sys.stderr,
            )
            bad_services.append(f"{svc['label']}: {missing}")
            continue

        if args.write:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                plist, encoding="utf-8"
            )  # audit-exempt: non-atomic-write (plist 写 ~/Library/LaunchAgents, 非 .omo state plane)
            print(f"✅ 生成 {target}")
        elif args.check:
            compared += 1
            existing = target.read_text(encoding="utf-8") if target.exists() else ""
            # BET-Y2Q4-T10-349: 语义等价判定 —— 注释/排版差异不算 drift,
            # 实质字段差异 (解释器/参数/路径/调度) 仍如实报。
            if not _plist_equivalent(existing, plist):
                drifts.append(f"{svc['label']}: plist 与 services.yaml 不一致 (drift)")
                drift_details.append(
                    {
                        "label": svc["label"],
                        "fields": (
                            ["<plist 不存在>"] if not target.exists() else _plist_field_diffs(existing, plist)
                        ),
                        "plist_path": str(target),
                        "plist_mtime": _iso_mtime(target),
                    }
                )
        else:
            print(f"--- {svc['label']} ---")
            print(plist)
    if args.check:
        if not launchd_observer_available:
            # 债条目 OMO-DEBT-GATE-SERVICE-CONFIG-DRIFT-HOST-STATE-INPUT-NO-PROVENANCE
            # 「缺席即绿」：没有本机 plist 可比时自报没测成, 而不是 ok:true 冒充通过。
            report = {
                "ok": not bad_services,
                "measured": False,
                "skipped": True,
                "reason": "launchd_observer_unavailable",
                "compared": 0,
                "validation_errors": bad_services,
            }
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                print("⏭ launchd observer unavailable; plist byte comparison skipped")
            return 0 if report["ok"] else 1
        if args.json:
            report = {
                # ok 必须与人读出口同口径: 声明错误(bad_services)也是失败,
                # 否则 `--check --json` 会把人读路径 rc=1 的问题报成 ok:true。
                "ok": not (drifts or bad_services),
                "drift_count": len(drifts),
                "drifts": drifts,
                "drift_details": drift_details,
                "compared": compared,
                "validation_errors": bad_services,
            }
            if compared == 0 and not bad_services:
                # 零比对不是通过 —— 自报「没测成」, 由门禁归入 not_measured。
                # 有 validation_errors 时不说「没测成」: 那是真失败, 不是没测。
                report["measured"] = False
                report["skipped"] = True
                report["reason"] = "no_generator_owned_launchd_services"
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0 if report["ok"] else 1
        if drifts:
            print(f"❌ {len(drifts)} drift:")
            for message, detail in zip(drifts, drift_details):
                print(f"  - {message}")
                print(f"      字段差异 {detail['fields']}")
                print(f"      被比文件 {detail['plist_path']} (mtime={detail['plist_mtime']})")
            return 1
        launchd_count = sum(1 for s in services if s.get("scheduler") == "launchd")
        if compared == 0:
            print(
                f"⏭ 零比对: 注册表层没有 generate:true 的启用 launchd 服务"
                f" ({launchd_count} 条 launchd 记录全部由注册表外的源头维护) —— 这不是通过"
            )
        else:
            print(f"✅ 0 drift ({compared} compared / {launchd_count} launchd services)")
    if bad_services:
        print(
            f"\n❌ {len(bad_services)} 个服务未生成(路径/interpreter 有问题):",
            file=sys.stderr,
        )
        for b in bad_services:
            print(f"  - {b}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
