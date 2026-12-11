"""`.omo/_truth/registry/*.yaml` 里声明的仓内路径必须真的存在。

同 `docs/pitfalls.md`「命令/委派声明的目标不存在」在**注册表面**的实例（2026-12-11
逐registry 对拍发现 6 条）：

- `governance-checks.yaml` 5 条 `CR-AGE-*.yml` 的 `source_ref: bin/gac/check-age-*.py`
  指向**从未存在过**的脚本（`git log --all` 零命中）—— 但那条规则自带
  `lifecycle: declared` 与 T10-06「幻影待决」注释，属**已记录的幻影**；
- `agent-workflows.yaml` 的 `state-stale-consume` 指向 `bin/gac/state-stale-consume.py`
  —— #1209（`4f6376ecb`）已把它移进 `bin/_archive/`，声明未同步；
- `services.yaml` 的 `gac.daemon_watchdog` —— 该条自带 `enabled: false` + `disabled_reason`。

判据因此是**标记驱动**的：条目自带 `status: retired` / `enabled: false` /
`lifecycle: declared` 时豁免（死引用有据可查），否则必须存在。另留一份显式
兜底清单（`ALLOWED_DEAD`），每条写明理由 —— 与 `BASELINE_WRITESPANE_PAIRS`
同一纪律：清单被测试钉住，加一条要写理由。

只认**仓内相对**路径：`~/…`（家目录服务）与 `projects/<sub>/…`（子模块）不判。
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
REG_DIR = ROOT / ".omo" / "_truth" / "registry"

# 含路径的键。`command` 可能是 list（agent-workflows 的 argv），逐个元素看。
PATH_KEYS = {"entrypoint", "command", "source_ref", "tool", "script", "file", "paths"}
# 仓内相对路径（不跟 `~`、不跟子模块）。左边界排除 `projects/x/bin/…` 的尾巴。
# 不限扩展名 —— `scripts/omo` 这类无后缀入口也是入口；判据用 `is_file()`，
# 所以指向目录的引用不会被误判。
REF_RE = re.compile(r"(?<![\w.~/-])((?:bin|scripts|tools|lib)/[A-Za-z0-9_./-]+)")
# 豁免标记：条目自带其中之一 = 死引用已被记录。
EXEMPT_KEYS = {"status", "enabled", "lifecycle", "state"}

ALLOWED_DEAD: dict[str, str] = {}


def _collect(node, out: list[tuple[str, dict]], ctx: dict | None = None) -> None:
    """收集 (路径token, 所在/最近祖先条目 mapping)。

    条目取**最近的**带 `id`/`name`/`enabled`/`status`/`lifecycle` 的祖先 ——
    例如 `services.yaml` 的 `program.entrypoint` 埋在嵌套 mapping 里，
    而 `enabled: false` 在外层服务条目上。
    """
    if isinstance(node, dict):
        here = {k: node[k] for k in PATH_KEYS if k in node}
        owner = node if any(k in node for k in ("id", "name", *EXEMPT_KEYS)) else ctx
        if here and owner is not None:
            vals: list[str] = []
            for v in here.values():
                if isinstance(v, str):
                    vals.append(v)
                elif isinstance(v, list):
                    vals += [x for x in v if isinstance(x, str)]
            for v in vals:
                for tok in REF_RE.findall(v):
                    out.append((tok, owner))
        for v in node.values():
            _collect(v, out, owner)
    elif isinstance(node, list):
        for x in node:
            _collect(x, out, ctx)


def _is_exempt(entry: dict) -> str:
    """返回豁免理由（空串 = 不豁免）。"""
    if str(entry.get("status", "")).lower() in {"retired", "deprecated", "archived"}:
        return f"status={entry['status']}"
    if entry.get("enabled") is False:
        return "enabled=false"
    if str(entry.get("lifecycle", "")).lower() == "declared":
        return "lifecycle=declared（已记录的幻影，见条目注释）"
    if str(entry.get("state", "")).lower() in {"retired", "deprecated"}:
        return f"state={entry['state']}"
    return ""


def _dead_refs(reg_dir: Path = REG_DIR) -> list[str]:
    dead: list[str] = []
    for f in sorted(reg_dir.glob("*.yaml")):
        for doc in [d for d in yaml.safe_load_all(f.read_text(encoding="utf-8")) if d]:
            found: list[tuple[str, dict]] = []
            _collect(doc, found)
            for tok, entry in found:
                if (ROOT / tok).exists() or tok in ALLOWED_DEAD:
                    continue
                if _is_exempt(entry):
                    continue
                dead.append(f"{f.name}: {tok}（条目 {entry.get('id') or entry.get('name') or '?'}）")
    return sorted(set(dead))


def test_registry_path_refs_exist() -> None:
    assert REG_DIR.is_dir(), f"缺 {REG_DIR}"
    dead = _dead_refs()
    assert dead == [], "注册表声明了不存在的仓内路径:\n  " + "\n  ".join(dead)


def test_exempt_markers_are_the_only_escape_hatch() -> None:
    """合成违规自证：同一条死引用，无标记 ⇒ 红；带 status: retired ⇒ 不红。"""
    assert ALLOWED_DEAD == {}, "兜底清单应为空 —— 有条目请改标 status/lifecycle 而不是加名单"
    d = Path(__file__).resolve().parent / "fixtures" / "_nonexistent_reg"
    d.mkdir(parents=True, exist_ok=True)
    try:
        (d / "r.yaml").write_text(
            "items:\n"
            "  - id: plain\n    command: python3 bin/gac/definitely-missing-xyz.py\n"
            "  - id: retired\n    status: retired\n    command: python3 bin/gac/definitely-missing-xyz.py\n",
            encoding="utf-8",
        )
        dead = _dead_refs(d)
        assert len(dead) == 1, f"带 retired 标记的应豁免，只该剩 1 条: {dead}"
        assert "plain" in dead[0]
    finally:
        for p in d.iterdir():
            p.unlink()
        d.rmdir()
