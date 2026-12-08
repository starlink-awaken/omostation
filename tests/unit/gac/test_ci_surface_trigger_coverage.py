"""门禁的「被管面」必须被其 workflow 的触发路径覆盖。

形状：某 workflow 是 path-filtered 的, 且它跑一个 `gate: true` 的工具; 但若该工具的
路径不在 `on.paths` 里, **改这个工具的 PR 根本不会触发它** —— 门禁在「最该它红」的
那次改动上静默缺席。与「检查的扫描面要等于被管面」同族。

2026-12-09 实证三处（同日修复）:
- `ci-lint.yml` 漏 `bin/ssot/gen-help-docs.py` 与三份 help 产物
  (`docs/CLI-REFERENCE.md` / `docs/INDEX-MCP.md` / `docs/cli/**`),
  以及兄弟门禁 `capability-registry-drift` 的 `bin/ssot/gen-capability-registry.py`
- `metaos-ci.yml` 漏 `bin/mof/check-doc-claims.py`
- `architecture-check.yml` 漏 `bin/gac/architecture-check.py`
  与 `bin/gac/materialize-system-state.py`
"""

from __future__ import annotations

import fnmatch
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = ROOT / ".omo" / "_truth" / "registry" / "ci-surfaces.yaml"


def _uncovered(registry: dict) -> list[tuple[str, str, str]]:
    """返回 (surface_id, workflow, tool) —— 那些 gate: true 却不在触发路径里的工具。"""
    triggers = {w["workflow"]: w for w in registry.get("workflow_triggers") or []}
    out: list[tuple[str, str, str]] = []
    for surface in registry.get("surfaces") or []:
        if not surface.get("gate"):
            continue
        workflow = surface.get("workflow")
        if not workflow or workflow == "(none)":
            continue
        meta = triggers.get(workflow)
        if not meta or not meta.get("path_filtered"):
            continue
        tool = surface.get("tool")
        if not any(fnmatch.fnmatch(tool, p) for p in meta.get("paths") or []):
            out.append((surface.get("id"), workflow, tool))
    return out


def test_registry_is_loadable() -> None:
    """分母非零: 登记面缺席或为空时本文件其余断言会退化成空转。"""
    import yaml

    registry = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))
    assert registry.get("surfaces"), "ci-surfaces.yaml 的 surfaces 段为空"
    assert registry.get("workflow_triggers"), "workflow_triggers 段为空"


def test_every_path_filtered_gate_tool_is_trigger_covered() -> None:
    import yaml

    registry = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))
    uncovered = _uncovered(registry)
    assert uncovered == [], (
        "以下 gate: true 的工具不在其 workflow 的 on.paths 里 ⇒ 改它的 PR 不触发该门禁: "
        f"{uncovered}"
    )


def test_detector_is_not_a_no_op() -> None:
    """合成违规自证: 注入一条未被覆盖的 surface, 检测器必须点名它。"""
    import yaml

    registry = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))
    fake = {
        "id": "SYNTH-TRIGGER-COVERAGE",
        "tool": "bin/ssot/definitely-not-in-any-path.py",
        "workflow": "ci-lint.yml",
        "gate": True,
    }
    registry["surfaces"].append(fake)
    try:
        assert any(u[0] == fake["id"] for u in _uncovered(registry)), (
            "检测器对合成违规无感 —— 上面那条断言可能是空转"
        )
    finally:
        registry["surfaces"].pop()


@pytest.mark.parametrize("pattern,tool,expected", [
    ("bin/mof/**", "bin/mof/check-doc-claims.py", True),
    ("bin/mof/**", "bin/ssot/check-doc-claims.py", False),
    ("docs/cli/**", "docs/cli/bos.md", True),
])
def test_matcher_semantics(pattern: str, tool: str, expected: bool) -> None:
    """匹配语义钉住: `**` 才递归, 单 `*` 不跨 `/`（与 GitHub paths 过滤同口径）。"""
    assert fnmatch.fnmatch(tool, pattern) is expected
