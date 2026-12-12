"""cockpit-ui lint 预算门禁的判据与接线。

`cockpit-ui-ci.yml` 的 Lint 步曾写 `bun run lint || true` —— 步骤永不失败,
存量 97 条 error 长期不可见。本门走「预算」口径: 新增即红。

这里只测**判据**（compare/build_baseline）与**接线**（workflow 真的调它、登记面
真的登记它), 不跑真 eslint —— 真跑要 bun 与 node_modules, 属 CI 的职务。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "bin" / "gac" / "check-eslint-budget.py"
BASELINE = ROOT / "bin" / "gac" / "check-eslint-budget.cockpit-ui.json"
WORKFLOW = ROOT / ".github" / "workflows" / "cockpit-ui-ci.yml"


def _load():
    spec = importlib.util.spec_from_file_location("eslint_budget", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = _load()


def _msgs(spec: dict[tuple[str, str], int], severity: int = 2) -> list[dict]:
    """spec: (文件, 规则) -> 条数。"""
    return [
        {"file": f, "rule": r, "severity": severity}
        for (f, r), n in spec.items()
        for _ in range(n)
    ]


def test_self_test_passes() -> None:
    """检测器自证要真跑通 —— 否则「绿」可能只是没接上。"""
    assert MODULE.self_test() == 0


def test_compare_accepts_existing_debt() -> None:
    """存量内不报：门禁拦的是「新增」, 不是「存在」。"""
    baseline = {"total_errors": 2, "total_warnings": 0, "counts": {"a.tsx": {"r1": 2}}}
    assert MODULE.compare(_msgs({("a.tsx", "r1"): 2}), baseline) == []


def test_compare_fires_on_increase_new_file_and_new_rule() -> None:
    """三种新增形态都要报：同文件超量 / 新文件 / 新规则。"""
    baseline = {"total_errors": 1, "total_warnings": 0, "counts": {"a.tsx": {"r1": 1}}}
    cases = [
        _msgs({("a.tsx", "r1"): 2}),
        _msgs({("b.tsx", "r1"): 1}),
        _msgs({("a.tsx", "r2"): 1}),
    ]
    for messages in cases:
        assert MODULE.compare(messages, baseline), messages


def test_compare_total_cap_is_independent_of_distribution() -> None:
    """总量上限独立于分布：每条都不超基线, 但总数超了, 仍要报。"""
    baseline = {"total_errors": 2, "total_warnings": 0, "counts": {"a.tsx": {"r1": 1}, "b.tsx": {"r1": 1}}}
    messages = _msgs({("a.tsx", "r1"): 1, ("b.tsx", "r1"): 1, ("c.tsx", "r2"): 1})
    findings = MODULE.compare(messages, baseline)
    assert any("总数" in f for f in findings), findings


def test_warnings_never_block() -> None:
    """warning 只报告不阻断 —— 否则存量 2 条 warning 会让门禁恒红。"""
    baseline = {"total_errors": 0, "total_warnings": 5, "counts": {}}
    assert MODULE.compare(_msgs({("a.tsx", "r1"): 1}, severity=1), baseline) == []


def test_baseline_file_shape_and_roundtrip() -> None:
    """仓内基线必须自洽：total_errors == counts 里 error 计数之和。"""
    data = json.loads(BASELINE.read_text(encoding="utf-8"))
    assert data["total_errors"] > 0, "基线不该是空的（否则等于没有存量债务口径）"
    total = sum(sum(v.values()) for v in data["counts"].values())
    assert total == data["total_errors"] + data["total_warnings"], (total, data)
    # 相对路径, 不是绝对路径 —— 绝对路径会让换台机器就假红
    assert all(not f.startswith("/") for f in data["counts"]), list(data["counts"])[:3]
    # build_baseline 要能复原同形状（用同一份消息走一遍）
    messages = [
        {"file": f, "rule": r, "severity": 2}
        for f, rules in data["counts"].items()
        for r, n in rules.items()
        for _ in range(n)
    ]
    rebuilt = MODULE.build_baseline(messages)
    assert rebuilt["counts"] == data["counts"]


def test_workflow_invokes_the_gate() -> None:
    """接线：workflow 必须真的调这个工具, 且不再带 `|| true`。"""
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "check-eslint-budget.py" in text, text
    assert "bun run lint || true" not in text, "旧写法必须被替换掉"


def test_registered_in_ci_surfaces_and_script_registry() -> None:
    """登记面两处都要在册, 否则 check-ci-surfaces / script-registry 会红。"""
    import yaml

    surfaces = yaml.safe_load((ROOT / ".omo" / "_truth" / "registry" / "ci-surfaces.yaml").read_text())["surfaces"]
    entry = next((s for s in surfaces if s.get("tool") == "bin/gac/check-eslint-budget.py"), None)
    assert entry is not None, "ci-surfaces 未登记"
    assert entry["workflow"] == "cockpit-ui-ci.yml", entry
    assert entry["status"] == "active", entry

    reg = yaml.safe_load(
        (ROOT / "bin" / "_registry" / "scripts" / "governance" / "check-eslint-budget.yaml").read_text()
    )
    assert reg["id"] == "bin/gac/check-eslint-budget.py", reg
    assert reg["description"], "script-registry 条目必须带 description"


def test_rel_to_root_normalizes_symlinked_root(tmp_path) -> None:
    """符号链接形态的 root 也要归一 —— 否则基线键全变, 逐文件比对全说「允许 0」。

    实证 (2026-12-13): `--root /tmp/cui` (macOS 上即 /private/tmp/cui) 生成的基线
    键是 `../../private/tmp/cui/src/...`, 32 条全部失配。
    """
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    assert MODULE._rel_to_root(str(real / "a.tsx"), link) == "a.tsx"
    assert MODULE._rel_to_root(str(link / "a.tsx"), real) == "a.tsx"
    assert ".." not in MODULE._rel_to_root(str(real / "d" / "b.tsx"), link)


def test_baseline_paths_never_escape_root() -> None:
    """基线键必须是 root 内的相对路径 —— 含 `..` 即归一失效。"""
    data = json.loads(BASELINE.read_text(encoding="utf-8"))
    bad = [k for k in data["counts"] if k.startswith("/") or ".." in k]
    assert bad == [], bad
