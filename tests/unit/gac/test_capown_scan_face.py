"""`check-capability-ownership` 的扫描面不得包含**子模块**的实现。

债 `CAPABILITY-OWNERSHIP-SCAN-FACE-MISMATCH`：该门禁名义是阻断档，却把
`projects/*/src/**/tools_*.py` 全扫 —— 其中 `projects/<sub>/` 是**子仓**，
它们的能力由子仓自己的治理与门禁管。父仓把它们报成「孤儿能力」，实测在检出
agora 的树上多报 **18 条**（agora 的 `src/agora/server/tools_*.py`），
把阻断档门禁的输出淹成不可读，而它们并不是父仓的债。

同族：#6228 的 doc-index 索引面（跟踪产物不能依赖可选检出状态）。
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
MOD_PATH = ROOT / "bin" / "gac" / "check-capability-ownership.py"

_spec = importlib.util.spec_from_file_location("capown_scan_face", MOD_PATH)
assert _spec and _spec.loader
capown = importlib.util.module_from_spec(_spec)
sys.modules["capown_scan_face"] = capown
_spec.loader.exec_module(capown)


@pytest.fixture()
def workspace(tmp_path: Path, monkeypatch) -> Path:
    """一棵最小仓：一个子模块 + 一个父仓自有目录 + bin。"""
    (tmp_path / ".gitmodules").write_text(
        '[submodule "agora"]\n\tpath = projects/agora\n', encoding="utf-8"
    )
    for rel in (
        "projects/agora/src/agora/server/tools_x.py",
        "projects/domain-cartridges/src/tools_y.py",
        "bin/tools_z.py",
    ):
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("", encoding="utf-8")
    monkeypatch.setattr(capown, "ROOT", tmp_path)
    return tmp_path


def test_submodule_impls_are_not_scanned(workspace: Path) -> None:
    found = capown._scan_project_impls()
    assert not any(p.startswith("projects/agora/") for p in found), sorted(found)
    assert "projects/domain-cartridges/src/tools_y.py" in found
    assert "bin/tools_z.py" in found


def test_nested_submodule_path_is_matched(workspace: Path) -> None:
    """子模块路径可以是嵌套的 (`projects/knowledge/kairon`) —— 只比一级名会漏。"""
    (workspace / ".gitmodules").write_text(
        '[submodule "kairon"]\n\tpath = projects/knowledge/kairon\n', encoding="utf-8"
    )
    f = workspace / "projects" / "knowledge" / "kairon" / "src" / "tools_k.py"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("", encoding="utf-8")
    found = capown._scan_project_impls()
    assert not any(p.startswith("projects/knowledge/kairon/") for p in found), sorted(found)
    # 同级非子模块目录仍要扫
    assert "projects/domain-cartridges/src/tools_y.py" in found


def test_no_gitmodules_means_no_exclusion(workspace: Path) -> None:
    """反面: 没有 `.gitmodules` 时不能把 `projects/**` 整片排掉 (父仓自有目录要留)。"""
    (workspace / ".gitmodules").unlink()
    found = capown._scan_project_impls()
    assert "projects/agora/src/agora/server/tools_x.py" in found
    assert "projects/domain-cartridges/src/tools_y.py" in found


def test_bos_services_are_not_owner_required(workspace: Path, monkeypatch, capsys) -> None:
    """BOS 服务不参与 OWNER-REQUIRED —— 2026-12-16 裁定, 本用例钉住它。

    债 `CAPABILITY-OWNERSHIP-BOS-COLLECTOR-READS-WRONG-KEY`: 旧采集器读
    `data.get("domains")`, 而 `bos-services.yaml` 顶层键是 `services` (list, 323 条)
    ⇒ 采集器恒返回 0, 这条断言**从未生效**(假绿)。而 323 条全无 owner 类字段、
    也无 `implements` ⇒ 修好采集器只会把 0 条假绿换成 323 条真红(且无字段可填)。
    故整支移除 (见 `main()` 内注释); 本用例确保 `bos://` 永不因缺 owner 被报。
    """
    bos = workspace / "projects" / "agora" / "etc" / "bos-services.yaml"
    bos.parent.mkdir(parents=True, exist_ok=True)
    bos.write_text(
        "services:\n"
        "  - uri: bos://governance/hitl/execute/x\n"
        "    domain: governance\n"
        "    action: hitl/execute/x\n"
        "    status: active\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(sys, "argv", ["prog", "--json", "--scope", "owner"])
    rc = capown.main()
    findings = json.loads(capsys.readouterr().out)["findings"]
    assert not [f for f in findings if f["capability"].startswith("bos://")], findings
    assert rc == 0
