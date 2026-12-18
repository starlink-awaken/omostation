"""规范检出定位 — 写机器级配置的工具必须用它, 不要 __file__ 反推。

2026-08-08 两起事故的共同根因: 工具用 `Path(__file__).resolve().parents[N]`
推导仓库根, 于是在哪个 worktree 里跑就把路径写成那个 worktree 的。worktree
是临时的, 而 ~/Library/LaunchAgents、~/.config 这些是机器级、长期存在的 ——
把临时路径写进去, 等 worktree 被清理, 配置就成了死路径, 而且**当场看不出来**。

判据很简单:
  只读仓内文件            → code_root() (__file__ 反推), 跟随当前检出才对
  写仓外(机器级)路径      → 必须 canonical_root(), 锚定规范检出
  写运行态(ledger/state)  → state_root(), 由 profile 声明, 未声明时等于 code_root()
  定位运行时安装位        → install_root(), 未落位返回 None; 它只回答"在哪", 不改任何解析结果
  定位外部依赖代码根      → external_root("<registry id>"): 登记表 root_env 指名的 env →
                            登记表 path (~ 展开) → None;
                            单源 .omo/_truth/registry/external-write-roots.yaml (ADR-0456 决策 5),
                            同样是定位器 —— 不建目录、不搬东西、不拿 pinned_sha 判版本
  读运行态投影(health/brief/governance-data…) →
    projection_read(code_root, name, state_root=state_root()),
                            映射单源自 .omo/_truth/registry/runtime-projections.yaml,
                            不要写死 legacy 路径 —— ADR-0129 Phase 2 之后 legacy 那份
                            在 fresh checkout 里根本不存在, 在生产机上又是冻结的。
  写运行态投影(同上一份登记表的 canonical) →
    projection_write_path(code_root, name, state_root=state_root()),
                            写侧只写 canonical(挂 state 写面); 缺副本时从 legacy 种子一次。
  问"在跑的到底是哪棵树的码" → assert_import_root(<pkg>.__file__) / import_root_report();
                            venv 的 site-packages/*.pth 会把导入根钉死在某个检出上,
                            它不跟 cwd 走 —— ADR-0456 :246。

第四条 placement 判据 (BET-Y2Q4-T10-209, 交付运行态):
  机器级、长于单检出的交付运行态 (delivery runs/locks/events, 即
  `.omo/_delivery/agent-workflows/` 下的 runs/ locks/ events.jsonl)
    → 已声明 env (OMOSTATION_STATE_ROOT) 用之, 否则 canonical_root();
  linked worktree 内以 symlink 呈现 —— worktree remove 只 unlink 该链接, 不跟随
  删除目标内容 (canonical 侧保留);
  禁止 `rm -rf <link>/` —— 尾斜杠会让 rm 跟随 symlink 删除目标目录的内容。

ADR-0456: 开发与运行时同在一套检出, 所以开发动作直接打击在跑的系统。解法不是搬家,
是先把"根"参数化 —— code_root 跟随检出(保证开发环境随时可跑), state_root 由
$OMOSTATION_STATE_ROOT 声明(保证运行态可独立落位)。本轮只提供机制与取值口径,
把 profile 值真正写进安装位是 B4。

B4a (2026-09-27) 落了安装位本体 (~/.local/opt/omostation —— 独立 clone, 不是 worktree) 并
加上 install_root() 定位器; canonical_root() 的解析结果**刻意未动**。43 个 launchd plist 仍
指向 ~/Workspace 且正在跑, 把解析器改道等于让所有写机器级配置的工具在同一次 commit 后静默
换目标 —— 那是 B4b 的切换, 不属于这一轮。
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path, PurePosixPath

MARKER = Path("docs") / "project-registry.yaml"

STATE_ROOT_ENV = "OMOSTATION_STATE_ROOT"
HOME_ROOT_ENV = "OMOSTATION_HOME"
DOCS_ROOT_ENV = "L4_DOCUMENTS_ROOT"
LEDGER_DB_ENV = "OMO_EVENT_LEDGER_DB"
LEDGER_RELATIVE = Path("runtime") / "omo" / "event-ledger.sqlite3"
# KOS 知识库根 —— 摄入产物 (运行态, gitignored), 与 ledger 同类。
# 契约: KOS_HOME 环境变量优先, 否则 <code_root>/data/kos。
# 2026-10-25: 此前仓内 4 处各写各的 (Workspace/kos 旧布局 / ~/.kos /
# ~/.kos_home / 包安装目录), KOS 包自身的 fallback 三者互不相同, 于是
# CLI 写一处、仓内检查器读另一处 —— 即
# docs/reports/kos-governance-ingestion-2026-09-27.md 记的「KOS 双库现实」。
KOS_HOME_ENV = "KOS_HOME"
KOS_RELATIVE = Path("data") / "kos"
KOS_INDEX_FILENAME = "kos-index.sqlite"

INSTALL_ROOT_ENV = "OMOSTATION_INSTALL_ROOT"
INSTALL_ROOT_RELATIVE = Path(".local") / "opt" / "omostation"

IMPORT_PROBE_ENV = "OMOSTATION_IMPORT_PROBE_MODULE"

PROJECTIONS_REGISTRY_RELATIVE = Path(".omo") / "_truth" / "registry" / "runtime-projections.yaml"

# Used when the registry itself is not in this checkout (fresh clone of a tool
# that ships without .omo). Same values runtime-projections.yaml declares today.
_PROJECTION_FALLBACK_RELS: dict[str, tuple[str, str]] = {
    "health": (".omo/state/runtime/health.yaml", ".omo/state/health.yaml"),
    "system_health": (".omo/state/runtime/system_health.yaml", ".omo/state/system_health.yaml"),
    "governance_data": (".omo/state/runtime/governance-data.json", ".omo/_control/governance-data.json"),
    "brief": (".omo/state/runtime/brief.md", "BRIEF.md"),
}


def code_root() -> Path:
    """当前检出根 (bin/lib/repo_root.py 往上两层)。读仓内文件用它。"""
    return Path(__file__).resolve().parents[2]


def canonical_root() -> Path:
    """规范检出根目录。优先 OMOSTATION_ROOT, 其次 ~/Workspace。"""
    env = os.environ.get("OMOSTATION_ROOT")
    if env and (Path(env) / MARKER).is_file():
        return Path(env)
    home_ws = Path.home() / "Workspace"
    if (home_ws / MARKER).is_file():
        return home_ws
    raise RuntimeError(
        "定位不到规范检出 (~/Workspace 或 $OMOSTATION_ROOT)。"
        "写机器级配置的工具不能退回 __file__ 反推 —— 那会把 worktree 路径写死进配置。"
    )


def state_root() -> Path:
    """运行态写入根。

    优先级：OMOSTATION_STATE_ROOT → OMOSTATION_HOME（机器/用户显式声明）→ 已初始化的 ~/.omostation/.omo → 旧默认 code_root()。
    未初始化用户根且未声明 env 时保留 ADR-0456 历史行为，兼容旧检出。
    """
    env = os.environ.get(STATE_ROOT_ENV)
    if env:
        return Path(env).expanduser().absolute()
    home_env = os.environ.get(HOME_ROOT_ENV)
    if home_env:
        return Path(home_env).expanduser().absolute()
    user_home = Path.home() / ".omostation"
    if (user_home / ".omo").is_dir():
        return user_home
    return code_root()


def workspace_root() -> Path:
    """用户工作区根（默认已初始化的 ~/.omostation；兼容旧 code_root 回退）。"""
    return state_root()


def runtime_root() -> Path:
    """机器运行态根：<workspace>/runtime（ledger 位于 runtime/omo 下）。"""
    return state_root() / "runtime"


def docs_root() -> Path:
    """用户文档根：L4_DOCUMENTS_ROOT 或 ~/Documents。"""
    raw = os.environ.get(DOCS_ROOT_ENV)
    return Path(raw).expanduser().absolute() if raw else Path.home() / "Documents"


def projects_registry_path() -> Path:
    """外部项目登记表：<workspace>/.omo/_truth/registry/external-write-roots.yaml。"""
    return state_root() / ".omo" / "_truth" / "registry" / "external-write-roots.yaml"


def event_ledger_path() -> Path:
    """事件 ledger 路径。OMO_EVENT_LEDGER_DB 优先 (canonical 环境变量名)。"""
    env = os.environ.get(LEDGER_DB_ENV)
    if env:
        return Path(env).expanduser()
    return state_root() / LEDGER_RELATIVE


def kos_home() -> Path:
    """KOS 知识库根 (摄入产物所在目录)。

    KOS_HOME 优先; 未声明则落在 <code_root>/data/kos —— 与
    services.yaml 里 kos.web 服务的声明、以及仓内三个读侧 (mcp-server-kos /
    test-mcp-kos / generate-brief) 的硬编码逐字节一致。

    为什么不用 KOS 包自己的 fallback: 那是三处互不相同的默认值
    (~/.kos / ~/.kos_home / 包安装目录), 见 _default_workspace_config.py /
    ontology/store.py / mcp/server.py。跟随 env 才能让 KOS CLI 与仓内工具读写同源。
    """
    env = os.environ.get(KOS_HOME_ENV)
    if env:
        return Path(env).expanduser().absolute()
    return code_root() / KOS_RELATIVE


def kos_index_path() -> Path:
    """KOS 检索索引 (sqlite) 路径。"""
    return kos_home() / KOS_INDEX_FILENAME


def is_worktree(path: Path | str) -> bool:
    """该路径是否位于某个临时 worktree(而非规范检出)。"""
    p = Path(path).resolve()
    try:
        return p != canonical_root().resolve() and not str(p).startswith(str(canonical_root().resolve()))
    except RuntimeError:
        return False


def install_root() -> Path | None:
    """运行时代码安装位; 未落位返回 None。

    失败模式必须是 None 而不是异常: 这是定位器, 调用方在"尚未安装"这台机器上
    (CI、别人的机器)也要能正常跑完。
    """
    env = os.environ.get(INSTALL_ROOT_ENV)
    candidate = Path(env).expanduser() if env else Path.home() / INSTALL_ROOT_RELATIVE
    return candidate if (candidate / MARKER).is_file() else None


EXTERNAL_ROOTS_REGISTRY_RELATIVE = (
    Path(".omo") / "_truth" / "registry" / "external-write-roots.yaml"
)


def _external_root_decls(
    registry_root: Path | None = None,
) -> dict[str, dict[str, str]]:
    """外部写根登记表: id → {path, root_env} 原始串 (path 可能含 `~`), 缺键即空串。

    不 import yaml —— 与 `_projection_registry` 同一个理由: meta-doctor 与 cron 用裸
    python3 跑, 依赖一旦变成 pyyaml 就会在那里 ImportError。本函数只需要标量层的
    `id`/`path`/`root_env`, 所以嵌套段 (`patterns:`、`health:`) 的子键一律不看 —— 尤其
    `health.path` 与根 `path` 同名, 按缩进区分, 收进来就会把 `/health` 当目录根。

    env 覆盖名写在登记表里而不是代码里, 是为了只有一份来源: 代码侧手抄一张 id→env
    名单, 就等着登记表改名而名单不跟着改 (AGENTS.md §7「契约名单单一来源」条)。
    """
    path = (registry_root or code_root()) / EXTERNAL_ROOTS_REGISTRY_RELATIVE
    if not path.is_file():
        return {}

    table: dict[str, dict[str, str]] = {}
    in_block = False
    current: str | None = None
    item_indent: int | None = None
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].rstrip()
        text = line.strip()
        if not text:
            continue
        indent = len(line) - len(line.lstrip())
        if indent == 0 and not text.startswith("- "):
            in_block = text.partition(":")[0] == "roots"
            current = None
            item_indent = None
            continue
        if not in_block:
            continue
        if text.startswith("- "):
            item_indent = indent
            key, sep, value = text[2:].partition(":")
            if key.strip() == "id" and sep:
                current = value.strip().strip('"').strip("'")
                table[current] = {"path": "", "root_env": ""}
            else:
                current = None
            continue
        if current is not None and item_indent is not None and indent == item_indent + 2:
            key, sep, value = text.partition(":")
            name = key.strip()
            if sep and name in ("path", "root_env"):
                table[current][name] = value.strip().strip('"').strip("'")
    return table


def external_root(root_id: str, *, registry_root: Path | None = None) -> Path | None:
    """外部依赖代码根的落位定位器; 未落位返回 None (ADR-0456 决策 5)。

    解析序: 登记表 `root_env` 指名的 env → 登记表声明的 `path` (~ 展开) → 目录不存在
    返回 None。与 `install_root()` 同族: 只回答"在哪", 既不搬东西也不建目录。
    未登记的 root_id 抛 KeyError —— 调用方写错 id 是编码缺陷, 静默给 None 会把拼写
    错误伪装成"这台机器没装"; 登记了却没 path 抛 ValueError —— 登记表自己坏了必须响。
    """
    table = _external_root_decls(registry_root)
    if root_id not in table:
        raise KeyError(f"external root not declared: {root_id}")
    decl = table[root_id]
    if not decl["path"]:
        raise ValueError(f"external root declared without path: {root_id}")
    override = os.environ.get(decl["root_env"]) if decl["root_env"] else None
    candidate = Path(override or decl["path"]).expanduser()
    return candidate if candidate.is_dir() else None


class ImportRootMismatch(ValueError):
    """被检模块的导入根不在期望检出根之下 (ADR-0456 :246 的那次事故形状)。"""


def _resolve_or_none(path: Path) -> Path | None:
    try:
        return path.resolve()
    except OSError:
        return None


def import_root_report(
    module_file: str | Path | None = None,
    *,
    root: str | Path | None = None,
) -> dict[str, object]:
    """非抛出判定: 这份模块文件落在哪个检出根下 (C2, 供诊断面)。

    `under=None` 表示**无从判定** (空 / 相对 / 解析失败), 不得折叠成 True —— 与
    AGENTS.md §7⑨「坏了与空同形」同族。`module_file=None` 探的是 repo_root 自己
    所在的检出 (即 `code_root()`), 按构造恒等, 它的作用是给调用方一个可比的对。
    """
    base_raw = code_root() if root is None else Path(str(root))
    if module_file is None:
        target_raw: Path | None = Path(__file__)
    elif str(module_file).strip():
        target_raw = Path(str(module_file))
    else:
        target_raw = None
    if target_raw is None:
        return {"expected_root": str(base_raw), "module_file": None, "under": None, "ok": False}
    base = _resolve_or_none(base_raw) if base_raw.is_absolute() else None
    if base is None or not target_raw.is_absolute():
        return {"expected_root": str(base_raw), "module_file": str(target_raw), "under": None, "ok": False}
    target = _resolve_or_none(target_raw)
    if target is None:
        return {"expected_root": str(base), "module_file": str(target_raw), "under": None, "ok": False}
    # 边界用 relative_to 而不是 parents 交集: /tmp/ir-root 与 /private/tmp/ir-root 两条
    # resolve 链的父段集合有交集 ({/private, /private/tmp}), 用父段判交会「不在根下」当「在根下」。
    try:
        target.relative_to(base)
    except ValueError:
        under = False
    else:
        under = True
    return {"expected_root": str(base), "module_file": str(target), "under": under, "ok": under}


def assert_import_root(module_file: str | Path | None, *, root: str | Path | None = None) -> Path:
    """ADR-0456 :246 那条缓解的判据本体: 模块不在期望检出根下就抛, 别让它悄悄跑。

    返回解析后的 root (调用方要的是"确认过的那棵树")。空 / None / 相对路径输入同样抛 ——
    「读不出来」必须和「读出来没问题」可分。
    """
    base_raw = code_root() if root is None else Path(str(root))
    base = _resolve_or_none(base_raw)
    if base is None or not base_raw.is_absolute():
        raise ImportRootMismatch(f"期望检出根必须是可解析的绝对路径, 收到 {base_raw}")
    if module_file is None or not str(module_file).strip():
        raise ImportRootMismatch(f"无从判定: module_file 为空 (期望检出根 {base})")
    target_raw = Path(str(module_file))
    if not target_raw.is_absolute():
        raise ImportRootMismatch(f"无从判定: module_file 是相对路径 {target_raw} (期望检出根 {base})")
    report = import_root_report(target_raw, root=base)
    if report["under"] is not True:
        raise ImportRootMismatch(
            f"导入根不一致: module_file={report['module_file']} 不在 root={base} 之下。"
            " 在跑的是哪份码由 venv 的 site-packages/*.pth 与 PYTHONPATH 决定, 不跟 cwd 走"
            " —— 先打 `python -c 'import <pkg>; print(<pkg>.__file__)'` 再看那条 .pth。"
        )
    return base


def _probe_module_file(value: str) -> str | None:
    """探针值 → 可判定的模块文件路径。**不执行任何模块本体**。

    三条通道: ① 直接给文件路径; ② 点号名只看已经 import 的 (`sys.modules`, 无副作用);
    ③ 单层名用 `find_spec` —— 它只走 finder, 不 import 该模块, 所以能回答"哪个副本会赢"
    而不把被测包执行进诊断进程。带点的名字若尚未 import 则不探 (find_spec 会 import 父包)。
    """
    if not value.strip():
        return None
    candidate = Path(value).expanduser()
    if candidate.is_file():
        return str(candidate)
    if "." in value:
        origin = getattr(sys.modules.get(value), "__file__", None)
        return str(origin) if origin else None
    try:
        spec = importlib.util.find_spec(value)
    except (ImportError, ValueError, AttributeError):
        return None
    return str(spec.origin) if spec is not None and spec.origin else None


def _import_root_observation(probe: str | None) -> dict[str, object]:
    """roots_report 的 import_root 字段 (C3)。未设探针 ⇒ `probed: False`, 不得报 `ok: True`。"""
    if not probe:
        return {"probed": False, "expected_root": None, "module_file": None, "under": None, "ok": False}
    target = _probe_module_file(probe)
    if target is None:
        return {"probed": True, "expected_root": str(code_root()), "module_file": None, "under": None, "ok": False}
    report = import_root_report(target)
    return {"probed": True, **report}


def _projection_registry(registry_root: Path | None = None) -> dict[str, tuple[str, str]]:
    """投影登记表: name → (canonical_rel, legacy_rel)。

    只读 canonical / legacy 两个键, 且不 import yaml —— meta-doctor 与 cron 用裸
    python3 跑, 依赖一旦变成 pyyaml 就会在那里 ImportError。登记表格式由
    tests/unit/test_projection_reader_resolution.py 拿 yaml.safe_load_all 逐名对拍钉住。
    """
    path = (registry_root or code_root()) / PROJECTIONS_REGISTRY_RELATIVE
    if not path.is_file():
        return dict(_PROJECTION_FALLBACK_RELS)

    table: dict[str, tuple[str, str]] = {}
    name: str | None = None
    in_block = False
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        key, sep, value = line.strip().partition(":")
        if not sep:
            continue
        value = value.strip().strip('"').strip("'")
        if indent == 0:
            in_block, name = (key == "projections"), None
            continue
        if not in_block:
            continue
        if indent == 2:
            name = key
            table[name] = ("", "")
        elif indent == 4 and name and key in ("canonical", "legacy"):
            canonical, legacy = table[name]
            table[name] = (value, legacy) if key == "canonical" else (canonical, value)
    return {k: v for k, v in table.items() if all(v)}


def projection_rels(name: str, *, registry_root: Path | None = None) -> tuple[str, str]:
    """已登记投影的 (canonical, legacy) 相对路径。

    返回相对路径而不是绝对路径: 每个读取方把自己那一侧的根 (--workspace /
    state_root / code_root) 锚上去, 于是映射只有一处真源, 解析仍跟着 profile 走。
    未登记的名字抛 KeyError —— 与 omo_paths.projection_path 同口径, 静默回退会把
    读错文件伪装成读到了。
    """
    rels = _projection_registry(registry_root).get(name)
    if rels is None:
        raise KeyError(f"Unknown runtime projection: {name}")
    return rels


def projection_name_for(relative: str | Path, *, registry_root: Path | None = None) -> str | None:
    """该相对路径若是某个投影的 legacy 位, 返回投影名; 否则 None。"""
    target = PurePosixPath(str(relative))
    for name, (_canonical, legacy) in _projection_registry(registry_root).items():
        if PurePosixPath(legacy) == target:
            return name
    return None


def projection_read(
    root: Path | str,
    name: str,
    *,
    registry_root: Path | None = None,
    state_root: Path | str | None = None,
) -> tuple[Path, str]:
    """读取侧解析: (该读哪个文件, 它是 canonical 还是 legacy)。

    canonical 挂 state_root (省略时与 root 相同), legacy 挂当前 checkout root。
    canonical 存在就读 canonical; 否则退回 legacy —— 那可能是旧检出自带的、
    也可能是根本没生成过的。**文件不存在不是错误**, 所以这里不判存在性,
    调用方拿 Path 自己判 absent, 从而把"没生成"和"跑过但老化"分开计。
    """
    base = Path(root)
    canonical_rel, legacy_rel = projection_rels(name, registry_root=registry_root)
    canonical = Path(state_root) / canonical_rel if state_root is not None else base / canonical_rel
    if canonical.is_file():
        return canonical, "canonical"
    return base / legacy_rel, "legacy"


def projection_write_path(
    root: Path | str,
    name: str,
    *,
    registry_root: Path | None = None,
    state_root: Path | str | None = None,
    seed: bool = True,
) -> Path:
    """写侧解析: 该写哪个文件 —— canonical, 挂 state 写面 (ADR-0456)。

    与 `projection_read` 成对: 读侧 canonical 优先、legacy 兜底; 写侧只写 canonical,
    并在 canonical 缺席、或 legacy 比它更新时**补齐** —— 否则「新 canonical 从零起、
    legacy 被读侧永久让位」会把历史断成两截。

    补齐的语义是**追加缺行, 不是覆盖** (2026-12-03 实证): 本机 `anomaly_events` 的
    canonical 是 legacy 的严格前缀 (11 vs 25 行, 共同前缀 11) —— 只复制会在 canonical
    已有新行时把它们冲掉, 只在校验「缺席」又会把 legacy 的 14 行新数据永远挡在读者
    之外。故按行内容去重后按 legacy 顺序追加, 保持 canonical 已有行不动。

    这是**写者**侧的解析器, 不是定位器: 它允许 materialize(建父目录 + 补齐), 因为
    "写之前先保证落点存在" 是写者的本分。纯定位请用 `projection_rels`。

    `state_root=None` 时 canonical 挂 root(检出), 与 `projection_read` 同口径, 不读
    环境变量; 要 profile 感知必须显式传 `state_root=state_root()`。
    """
    base = Path(root)
    canonical_rel, legacy_rel = projection_rels(name, registry_root=registry_root)
    canonical = Path(state_root) / canonical_rel if state_root is not None else base / canonical_rel
    if not seed:
        return canonical
    legacy = base / legacy_rel
    if not legacy.is_file():
        return canonical
    if not canonical.is_file():
        canonical.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(legacy, canonical)
        return canonical
    if legacy.stat().st_mtime <= canonical.stat().st_mtime:
        return canonical
    have = set(canonical.read_text(encoding="utf-8").splitlines())
    missing = [
        line
        for line in legacy.read_text(encoding="utf-8").splitlines()
        if line not in have
    ]
    if missing:
        canonical.parent.mkdir(parents=True, exist_ok=True)
        with canonical.open("a", encoding="utf-8") as handle:
            for line in missing:
                handle.write(line + "\n")
    return canonical


def state_file_read(relative: str | Path, *, root: Path | str | None = None) -> Path:
    """同一个相对路径在两根都有份时的读取侧解析: state 根优先, 检出兜底。

    与 projection_read() 的区别是这里没有 canonical/legacy 两个名字 —— 它是同一个文件的
    "最后提交快照 + 运行态镜像" (.omo/state/system.yaml 这一类)。

    **只有 profile 显式声明了 `OMOSTATION_STATE_ROOT` 才去探 state 根**：未声明时
    state_root() == code_root()，历史行为就是 `root / relative`，直接返回它才与历史
    布局逐字节相同。这一条不是简化，是隔离测试的前提 —— 传给 `root=` 的 tmp 检出跟
    state_root()（真实检出）是两个不同目录，无条件优先 state 根会把 fixture 的读取
    劫持到宿主仓库那份文件上。
    """
    base = Path(root) if root is not None else code_root()
    if not os.environ.get(STATE_ROOT_ENV):
        return base / relative
    candidate = state_root() / relative
    return candidate if candidate.is_file() else base / relative


def state_dir_write(relative: str | Path) -> Path:
    """生成态**目录**的写侧解析: 一律挂 state 根 (未声明 profile 时 state_root()==code_root())。

    存在的理由是把「写面在调用时刻取根」这件事变成有名字的接缝 —— 写者一旦把路径写成
    模块级常量, 它就冻结在导入时刻的 env 上, 且没有任何测试会红 (ADR-0456 B5)。
    与 state_file_read() 的"缺副本不写"不同: 这里 mkdir 一份目录副本不会造出半份镜像。
    """
    return state_root() / Path(relative)


def state_dir_read(relative: str | Path, *, root: Path | str | None = None) -> Path:
    """生成态**目录**的读取侧解析: state 根该目录存在则优先, 否则退回当前检出。

    state_file_read() 的同族, 区别是这类面的文件名带日期 (brief-YYYYMMDD.json), 无法按
    单文件比对是否存在, 只能按**目录**定优先级。未声明 profile 时直接返回检出侧, 于是与
    历史布局逐字节相同 —— 同 state_file_read(): 这是隔离测试的前提, 不是简化。
    """
    base = Path(root) if root is not None else code_root()
    if not os.environ.get(STATE_ROOT_ENV):
        return base / Path(relative)
    candidate = state_root() / Path(relative)
    return candidate if candidate.is_dir() else base / Path(relative)


def roots_report() -> dict[str, object]:
    """回答"我现在在哪个根" —— CLI 与测试共用这一份, 不在两处各算各的。"""
    cwd = Path.cwd()
    located = install_root()
    try:
        canonical: Path | None = canonical_root()
    except RuntimeError:
        canonical = None
    return {
        "code_root": str(code_root()),
        "canonical_root": str(canonical) if canonical else None,
        "state_root": str(state_root()),
        "state_root_declared": bool(os.environ.get(STATE_ROOT_ENV)),
        "event_ledger_path": str(event_ledger_path()),
        "event_ledger_override": bool(os.environ.get(LEDGER_DB_ENV)),
        "install_root": str(located) if located else None,
        "cwd_is_install_root": bool(located and cwd.resolve() == located.resolve()),
        "cwd_is_canonical_root": bool(canonical and cwd.resolve() == canonical.resolve()),
        "import_root": _import_root_observation(os.environ.get(IMPORT_PROBE_ENV)),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="报告本检出的各层根 (ADR-0456)。只读, 不写任何配置。"
    )
    parser.add_argument("--json", action="store_true", help="输出 JSON 而非 key<TAB>value 行")
    args = parser.parse_args(argv)
    report = roots_report()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        for key, value in report.items():
            print(f"{key}\t{'-' if value is None else value}")
    return 0


__all__ = (
    "IMPORT_PROBE_ENV",
    "ImportRootMismatch",
    "INSTALL_ROOT_ENV",
    "INSTALL_ROOT_RELATIVE",
    "LEDGER_DB_ENV",
    "LEDGER_RELATIVE",
    "MARKER",
    "PROJECTIONS_REGISTRY_RELATIVE",
    "STATE_ROOT_ENV",
    "assert_import_root",
    "canonical_root",
    "code_root",
    "event_ledger_path",
    "external_root",
    "import_root_report",
    "install_root",
    "is_worktree",
    "projection_name_for",
    "projection_read",
    "projection_rels",
    "projection_write_path",
    "roots_report",
    "state_file_read",
    "state_root",
)


if __name__ == "__main__":
    raise SystemExit(main())
