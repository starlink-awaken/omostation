"""`layer-dependency-check` 不得把「未跟踪的嵌套克隆」当成父项目的源码。

缺陷 (债 LAYER-CHECK-SCANS-STRAY-NESTED-CLONES): `check_project` 用
`project_path.rglob("*.py")` 扫**目录下一切 .py**, 于是 `projects/` 下任何一棵
未跟踪的完整克隆 (含 `.git`) 都被当成父项目的源码; `_resolve_file_project`
只认契约里声明过的项目名, 克隆名不在其中 ⇒ 文件被兜底归属给父项目, 而例外清单
按**路径**匹配 ⇒ 绕开例外的同名文件被误报。

实证: `projects/knowledge/kairon-security` (kairon 的一份未跟踪克隆) 让
`make check` 在 canonical 检出上恒红 (knowledge L2 → agora I0), 而同一份代码
在契约钉的 `projects/knowledge/kairon` 路径上并不红。

修法: 剪掉位于嵌套 git 仓库里的文件。已声明的嵌套项目本来就被
`_resolve_file_project` 归到别的项目名然后跳过, 所以剪掉它们**不减少覆盖面**。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "bin" / "layer-dependency-check.py"

CONTRACT = """
layers:
  L2:
    name: "引擎层"
    projects: ["knowledge", "kairon"]
  L0:
    name: "协议层"
    projects: ["ecos"]
  I0:
    name: "织层"
    projects: ["agora"]
    special: true
dependency_rules:
  allowed_directions:
    - {from: [L2], to: [L1, L0]}
    - {from: [L1], to: [L0]}
exceptions: []
"""


def _load():
    spec = importlib.util.spec_from_file_location("layer_dependency_check", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["layer_dependency_check"] = module
    spec.loader.exec_module(module)
    return module


MODULE = _load()


def _tree(tmp_path: Path, *, nested_git: bool = True, git_as_file: bool = False, root_git: bool = False):
    """projects/knowledge 下: 一棵嵌套克隆 + 一份父项目自己的源码, 都 import agora。"""
    knowledge = tmp_path / "projects" / "knowledge"
    clone = knowledge / "kairon-security" / "packages" / "forge" / "src"
    clone.mkdir(parents=True)
    if nested_git:
        dotgit = knowledge / "kairon-security" / ".git"
        if git_as_file:
            dotgit.write_text("gitdir: /somewhere/else\n", encoding="utf-8")
        else:
            dotgit.mkdir()
    if root_git:
        (knowledge / ".git").mkdir()
    (clone / "market.py").write_text("import agora\n", encoding="utf-8")
    own = knowledge / "own"
    own.mkdir()
    (own / "bad.py").write_text("import agora\n", encoding="utf-8")
    contract = tmp_path / "contract.yaml"
    contract.write_text(CONTRACT, encoding="utf-8")
    return knowledge, contract


def _violations(knowledge: Path, contract: Path) -> list:
    checker = MODULE.LayerDependencyChecker(contract)
    return checker.check_project(knowledge)


def test_nested_clone_is_pruned_but_own_source_is_still_checked(tmp_path) -> None:
    """剪掉嵌套克隆, 但父项目自己的源码照检 —— 剪枝不是 blanket skip。"""
    knowledge, contract = _tree(tmp_path)
    files = sorted(v.file_path.name for v in _violations(knowledge, contract))
    assert files == ["bad.py"], files


def test_without_nested_git_both_files_are_reported(tmp_path) -> None:
    """牙齿: 没有 `.git` 时克隆与自有源码都要报 —— 证明是剪枝在起作用。"""
    knowledge, contract = _tree(tmp_path, nested_git=False)
    files = sorted(v.file_path.name for v in _violations(knowledge, contract))
    assert files == ["bad.py", "market.py"], files


def test_dot_git_file_form_is_pruned(tmp_path) -> None:
    """worktree / 子模块形态的 `.git` 是**文件**而不是目录, 同样要认。"""
    knowledge, contract = _tree(tmp_path, git_as_file=True)
    files = sorted(v.file_path.name for v in _violations(knowledge, contract))
    assert files == ["bad.py"], files


def test_project_root_own_git_does_not_prune_its_source(tmp_path) -> None:
    """`project_path` 自身带 `.git` (子模块检出) 不算嵌套 —— 它的源码必须照检。"""
    knowledge, contract = _tree(tmp_path, root_git=True)
    files = sorted(v.file_path.name for v in _violations(knowledge, contract))
    assert "bad.py" in files, files


def test_pruner_self_proof(tmp_path) -> None:
    """合成违规自证: 剪枝判据本身要点得出「嵌套 git 仓库」与「父项目源码」两侧。"""
    checker = MODULE.LayerDependencyChecker.__new__(MODULE.LayerDependencyChecker)
    base = tmp_path / "knowledge"
    (base / "clone" / ".git").mkdir(parents=True)
    (base / "src").mkdir(parents=True)
    assert checker._inside_nested_git_repo(base / "clone" / "a.py", base) is True
    assert checker._inside_nested_git_repo(base / "src" / "a.py", base) is False
