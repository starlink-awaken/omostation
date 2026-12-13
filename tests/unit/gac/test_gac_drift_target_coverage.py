"""gac-drift `target` 存在性检查的覆盖面与正反面契约 (2026-12-08).

历史形状：`check_target_exists` 用**白名单前缀**决定哪些 target 该查 ——
`path_part.startswith((".", "/", "projects"))`。于是 `bin/` `docs/` `tests/`
`runtime/` 顶段的 target **永远不会被检查**。实测 90 条规则里 10 条落在盲区，
其中 `CR-COMMIT-LLM-ASSIST -> bin/gac/commit-assist.py` 指向的文件早已不存在
（执行体在 `bin/commit-assist.py`），而 drift 检测长期报 0 —— 判据看不见它。

改成**排除法**（`_is_pathlike_target`）后，唯一命中就是那条真失效的。
本文件把三件事钉住：

  ① 正面：真失效的 `bin/` target 必须被报出来（回归保护，不是空绿）；
  ② 反面：描述性裸文件名 / 运行态派生面 / 外部路径不得被误报
     —— 放宽覆盖面的最大风险就是假阳，这两条是假阳的防线；
  ③ 全量：当前 registry 的 target 面读数必须是 0 drift（锁平面）。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
GAC_DRIFT = ROOT / "bin" / "gac" / "gac-drift.py"


@pytest.fixture(scope="module")
def gd():
    """Late-bind import；gac-drift.py 顶层有 sys.path shim + import gac_severity。"""
    bin_gac = str(ROOT / "bin" / "gac")
    if bin_gac not in sys.path:
        sys.path.insert(0, bin_gac)
    spec = importlib.util.spec_from_file_location("gac_drift_target_coverage", GAC_DRIFT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _rule(target: str) -> dict:
    return {"id": "CR-TEST-SYNTHETIC", "target": target}


# ── ① 正面：真失效必须被报 ─────────────────────────────────────────────


def test_dead_bin_target_is_reported(gd) -> None:
    """回归本体：`bin/` 顶段的失效 target 必须产生 drift。

    这条在旧白名单下**静默通过**（`bin/` 不以 `.` `/` `projects` 开头）。
    """
    drifts = gd.check_target_exists(_rule("bin/gac/commit-assist.py"))
    assert drifts == ["CR-TEST-SYNTHETIC: target 文件不存在 bin/gac/commit-assist.py"]


def test_detector_is_not_a_no_op(gd) -> None:
    """自证：检测器对合成违规确实会红，不是恒返回空。"""
    findings = gd.check_target_exists(_rule("bin/gac/definitely-absent-script.py"))
    assert findings, "检测器对明显不存在的路径都没有输出 ⇒ 它是空转的"


# ── ② 反面：这些形状不得被误报 ─────────────────────────────────────────


@pytest.mark.parametrize(
    "target",
    [
        # 描述性 target：裸文件名（无 `/`），path 段恰好长得像文件
        "governance-checks.yaml::gac.rules vs executor 实际注册",
        "governance-checks.yaml",
        # 运行态派生面：fresh checkout 必然缺失，存在性取决于本机运行时
        "runtime/omo/_delivery/ingress/ingress-trail.jsonl",
        # 外部/家目录路径，本仓不存在对应文件
        "~/.local/share/zhixing-dashboard/current.json",
        # 生成态面：fresh checkout 按构造不存在 (.gitignore:316) —— 2026-12-08
        # 由新接入的 CI 阻断步当场抓到 (本机有、干净检出没有 ⇒ 判据对环境敏感)
        ".omo/state/system.yaml::health_score",
        # 通配与含空格括号：匹配多文件 / 非路径
        "projects/*/src/**",
        "bin/gac/gac-bootstrap.py (GaC 自身完整性自检)",
    ],
)
def test_non_path_targets_are_not_reported(gd, target: str) -> None:
    assert gd.check_target_exists(_rule(target)) == []


def test_existing_repo_relative_target_passes(gd) -> None:
    """正控制：真实存在的仓内路径不报。"""
    assert gd.check_target_exists(_rule("bin/gac/gac-drift.py")) == []


def test_unchecked_submodule_target_is_not_reported(gd, tmp_path, monkeypatch) -> None:
    """未检出的子模块 ⇒ 目标实现不在这棵树里, 属「输入没备齐」而非漂移。

    2026-12-14 实证: 一次要跑的 worktree 里 `projects/l4-kernel` 未 init
    (`git submodule status` 带 `-` 前缀), 5 条 target 全被报成 drift ——
    而它们在 CI (递归检出子模块) 下恒绿。判据复用 `bin/lib/input_absence.py`。
    """
    sub = tmp_path / "projects" / "l4-kernel"
    sub.mkdir(parents=True)  # 目录在, `.git` 不在 ⇒ 未检出
    (tmp_path / ".gitmodules").write_text(
        '[submodule "projects/l4-kernel"]\n\tpath = projects/l4-kernel\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(gd, "WORKSPACE", tmp_path)
    assert gd.check_target_exists(
        _rule("projects/l4-kernel/src/l4_kernel/registry.py")
    ) == []

    # 反证: 同一子模块**已检出** (`.git` 在位) 时, 真缺失的实现必须仍被点名,
    # 否则这道豁免会顺手吞掉子模块内的真实漂移。
    (sub / ".git").mkdir()
    assert gd.check_target_exists(
        _rule("projects/l4-kernel/src/l4_kernel/registry.py")
    ) == ["CR-TEST-SYNTHETIC: target 文件不存在 projects/l4-kernel/src/l4_kernel/registry.py"]

    # 反证二: `projects/<name>` **不是**声明的子模块时不得豁免 ——
    # 那是真失效的 target (宽口径 input_absent 会在这里静默放过, 2026-12-14 实测)。
    assert gd.check_target_exists(
        _rule("projects/does-not-exist-xyz/audit.json")
    ) == ["CR-TEST-SYNTHETIC: target 文件不存在 projects/does-not-exist-xyz/audit.json"]


# ── ③ 生成态面：豁免必须是结构性的，不靠文件在不在 ──────────────────────


def test_runtime_plane_exemption_is_structural(gd, tmp_path, monkeypatch) -> None:
    """把 WORKSPACE 指到空目录 —— 判据不得因「本机恰好有那个文件」而变绿。

    2026-12-08 实证：`.omo/state/system.yaml` 本机存在、干净检出不存在，
    于是「豁免存在」与「文件存在」在本地**同形**，连变异测试都测不出来
    （把豁免删掉本地照样全绿）；是 CI 阻断步在干净检出上当场抓到
    （本地 0 drift / CI 报 1 条 `CR-X4-HEALT-SSOT`）。
    """
    monkeypatch.setattr(gd, "WORKSPACE", tmp_path)
    assert gd.check_target_exists(_rule(".omo/state/system.yaml")) == []
    assert gd.check_target_exists(_rule(".omo/state/system.yaml::health_score")) == []
    # 同一个空 WORKSPACE 下，非生成态的缺失路径必须仍被点名（否则豁免过宽）
    assert gd.check_target_exists(_rule("bin/definitely-absent.py")) == [
        "CR-TEST-SYNTHETIC: target 文件不存在 bin/definitely-absent.py"
    ]


# ── ④ 全量：锁住当前 registry 的 target 面 ─────────────────────────────


def test_registry_target_plane_is_clean(gd) -> None:
    """当前 governance-checks.yaml 的 target 面读数必须是 0 drift。

    这条不是「永远为真」——新增规则写了失效 target 就会红，正是本检查存在的意义。
    """
    rules = gd.load_gac_rules(gd.REGISTRY)
    assert len(rules) == 90, "规则数是这份账的基线，变了要同步"
    findings = [d for r in rules for d in gd.check_target_exists(r)]
    assert findings == []
