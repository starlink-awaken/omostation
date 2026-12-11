"""`.githooks/` 里的文件名必须能被 git 解析 —— 否则 `core.hooksPath` 下它永远不跑。

背景（债 `HOOKS-TWO-UNREACHABLE-UNDER-HOOKSPATH`）：本仓 `core.hooksPath=.githooks`，
git 只找 `.githooks/<official-name>`。文件名不是 git hook 名的文件**静默不可达** ——
`prepare-commit-msg-commit-assist` 因此自 22c（2026-09-05）起从未执行，而
`bin/gac/hook-health-check.py` 只判「文件存不存在 / 复制了没 / hash 一致」，
对此显示 `✅ installed`。

判据的判法是**问 git 自己**：在空的 `core.hooksPath` 下 `git hook run <name>` ——
官方名报 `cannot find a hook named`（没有任何 hook 会被执行，目录是空的），
非官方名报 `unknown hook event`。

为什么不用 `$(git --exec-path)/../../share/git-core/templates/hooks/*.sample` 派生：
官方 hook 比 templates 里的样例**多**（`post-commit` / `post-checkout` / `post-merge`
等没有 `.sample`），按样例派生会把这些真官方名误判成不可达（2026-12-11 实测：
样例 14 个，而 git 承认 `post-commit` 等）。

变异对照：把一个非官方名放进 `.githooks/` ⇒ 检测器必须点名它；把探针换成恒 False
⇒ 官方名也会被误报，由 `test_probe_discriminates` 挡住。
"""

from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HOOKS_DIR = ROOT / ".githooks"

# 非 hook 资产：文件名不是 git hook 名是**事实**，但必须有出处。
# 加一条 = 同时写明它靠什么执行，否则这条表就是「真相消失的地方」。
NON_HOOK_ASSETS: dict[str, str] = {
    "pre-edit-architecture.sh": (
        "不是 git hook 名（git 无 pre-edit 钩子）；执行面是 "
        ".github/workflows/harness-ci.yml 的 「Pre-edit Architecture Check」步"
    ),
}


def _git_says_native(name: str) -> bool:
    """git 是否把 `name` 当官方 hook 名。空 hooksPath ⇒ 不会执行任何 hook。"""
    with tempfile.TemporaryDirectory() as empty:
        r = subprocess.run(
            ["git", "-c", f"core.hooksPath={empty}", "hook", "run", name],
            capture_output=True,
            text=True,
        )
    if "unknown hook event" in r.stderr:
        return False
    if "cannot find a hook named" in r.stderr:
        return True
    raise AssertionError(
        f"git hook run 对 {name!r} 的回答无法判定（仪器故障，不是「没有违规」）: "
        f"rc={r.returncode} stderr={r.stderr!r}"
    )


def _canonical_hook_files() -> list[str]:
    return sorted(
        f.name
        for f in HOOKS_DIR.iterdir()
        if f.is_file() and not f.name.endswith(".md") and not f.name.startswith(".") and f.name != "VERSION"
    )


def _unreachable(canonical: list[str]) -> list[str]:
    return [f for f in canonical if f not in NON_HOOK_ASSETS and not _git_says_native(f)]


def test_probe_discriminates_native_from_non_native() -> None:
    """仪器自证：探针必须对官方名与非官方名给出**不同**回答，否则判据空转。"""
    assert _git_says_native("prepare-commit-msg") is True
    assert _git_says_native("pre-commit") is True
    assert _git_says_native("definitely-not-a-git-hook-name") is False


def test_canonical_githooks_are_git_hook_names() -> None:
    canonical = _canonical_hook_files()
    assert canonical, f"{HOOKS_DIR} 下没有 hook 文件 —— 目录可能被移走，判据空转"
    unreachable = _unreachable(canonical)
    assert unreachable == [], (
        "以下 `.githooks/` 文件名不是 git hook 名 ⇒ core.hooksPath 下永远不执行: "
        f"{unreachable}（要么改名成正式名，要么登记进 NON_HOOK_ASSETS 并写明执行面）"
    )


def test_detector_is_not_a_no_op() -> None:
    """合成违规自证：注入一个假名字，检测器必须点名它。"""
    fake = "definitely-not-a-git-hook-name"
    assert _unreachable([fake]) == [fake], "检测器对合成违规无感"


def test_non_hook_assets_are_explicit_and_justified() -> None:
    """每条非 hook 资产都要有理由，且该文件真的在 `.githooks/` 里。"""
    canonical = set(_canonical_hook_files())
    for name, reason in NON_HOOK_ASSETS.items():
        assert reason.strip(), f"{name} 的非 hook 理由为空 —— 豁免要写明它豁免的是什么事实"
        assert name in canonical, f"{name} 登记在 NON_HOOK_ASSETS 里但不在 {HOOKS_DIR} —— 死登记"


_HOOK_PATH_RE = re.compile(r"(?:bin|scripts|tools|lib|\.githooks)/[A-Za-z0-9_./-]+\.(?:py|sh)")


def _missing_refs(directory: Path) -> list[str]:
    """`directory` 下可执行文件（排除 .md）的非注释行里引用了不存在的仓内路径。"""
    out: list[str] = []
    for f in sorted(directory.iterdir()):
        if not f.is_file() or f.name.endswith(".md"):
            continue
        for i, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            for ref in _HOOK_PATH_RE.findall(line):
                if not (ROOT / ref).exists():
                    out.append(f"{f.name}:{i} -> {ref}")
    return out


def test_hook_referenced_paths_exist() -> None:
    """`.githooks/` 的可执行 hook 引用的仓内脚本必须存在。

    2026-12-11 实证：`post-commit` 的 `bin/state-stale-emit.py` 是 `c7deb5102` 搬迁前的
    旧位置（现为 `bin/gac/state-stale-emit.py`），而调用外面包着 `[ -f … ]` 守卫 ——
    「文件不存在」被**静默吞掉**，于是该 hook 自称的 emit state_stale 从未执行。
    守卫让缺陷 fail-safe，但也让它不可见，所以判据要直接查引用本身。
    """
    missing = _missing_refs(HOOKS_DIR)
    assert missing == [], "`.githooks/` 引用了不存在的仓内路径: " + "; ".join(missing)


def test_missing_ref_detector_is_not_a_no_op(tmp_path: Path) -> None:
    """合成违规自证：注入一条死引用，检测器必须点名它。"""
    (tmp_path / "pre-x").write_text("#!/bin/bash\npython3 bin/gac/definitely-missing-xyz.py\n")
    assert _missing_refs(tmp_path) == ["pre-x:2 -> bin/gac/definitely-missing-xyz.py"]
