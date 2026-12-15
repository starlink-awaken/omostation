"""`write-owner-audit` 的检测器自证 (§7②：任何检测器都要拿合成违规样本自证)。

背景 (2026-12-08)：本会话 6 次**手工**新增 `.omo/debt/items/*.yaml` 并 push 成功，
而 `.omo/_delivery/omo-debt-writes.jsonl` 里这 6 个 id 一条 broker 回执都没有；
拿那些 commit 的 range **现在**跑这道审计**全部 FAIL**（详见 pitfalls
「写面门禁的 historical 有效性只能推送时留证」）。根因未定位，所以这里先做能做的：
**证明这道检测器本身会命中**，避免它哪天真坏了而无人察觉。

判据用**真实的** `.omo/_truth/registry/write-owners.yaml`（不是玩具 fixture）：
合成一个 `.omo/debt/items/*.yaml`，断言它被 `no-direct-write` 规则点名。
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "bin" / "ssot" / "write-owner-audit.py"
OWNERS = ROOT / ".omo" / "_truth" / "registry" / "write-owners.yaml"


def _load():
    spec = importlib.util.spec_from_file_location("write_owner_audit_selfproof", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def mod():
    return _load()


def _owners() -> list[dict]:
    import yaml

    data = yaml.safe_load(OWNERS.read_text(encoding="utf-8"))
    owners = data.get("write_owners") or data.get("owners")
    assert owners, f"{OWNERS} 里解析不到 write_owners"
    return owners


# ── ① 合成违规必须命中（检测器不是空转） ─────────────────────────────


def test_synthetic_debt_item_is_flagged(mod) -> None:
    """`.omo/debt/items/<新文件>` 对非 agent 提交者必须被点名。"""
    violations = mod.audit_staged(
        [".omo/debt/items/SYNTHETIC-SELF-PROOF.yaml"],
        _owners(),
        "starlink-awaken",
        apply_env_exemption=False,
    )
    assert violations, "检测器对合成债条目零命中 —— 它是空转的"
    assert any("SYNTHETIC-SELF-PROOF.yaml" in v for v in violations), violations


def test_debt_dir_is_also_declared_in_fields_plane() -> None:
    """`.omo/debt/` 同时出现在**另一本账** `fields` 里 —— 它不是死声明。

    `fields` 是「路径 → 属主字段」, 由 `bin/gac/omo-state-write-guard.py` 消费
    （检测受保护路径的未暂存删除）。#6008 首版注释把该条目写成「不被消费的死声明」,
    是错的 —— 本断言把两本账分清, 防止再犯。
    """
    import yaml

    data = yaml.safe_load(OWNERS.read_text(encoding="utf-8"))
    assert ".omo/debt/" in (data.get("fields") or {}), (
        "`.omo/debt/` 的 fields 声明不见了 —— 它会变成真正的死声明"
    )


def test_debt_dir_rule_actually_matches(mod) -> None:
    """真正生效的属主声明要成立: 顶层列表里有 `.omo/debt/**` 且 owner 是 script:*。

    注意 `write-owners.yaml` 里另有一个 `.omo/debt/` 条目, 但它在**另一个顶层键
    `fields`** 下（路径 → 属主字段, 由 `bin/gac/omo-state-write-guard.py` 消费,
    用来检测受保护路径的未暂存删除）—— 不在 `write_owners` 列表里, 所以
    `load_owners()`（只读 `write_owners`）看不见它, 本断言只认列表。
    （更正：#6008 的首版注释曾把它写成「死声明」, 那是错的 —— `fields` 是另一本账。）
    """
    owners = _owners()
    debt_rules = [r for r in owners if ".omo/debt/" in str(r.get("path", ""))]
    assert debt_rules, "write-owners.yaml 顶层列表里没有 .omo/debt 规则 —— 自证失去前提"
    assert any(str(r.get("owner", "")).startswith("script:") for r in debt_rules), (
        "`.omo/debt/**` 的 owner 不再是 script:* —— 手工写入会重新变得合法"
    )


# ── ② 反面：非属主路径不得误伤 ───────────────────────────────────────


@pytest.mark.parametrize(
    "path",
    [
        "docs/pitfalls.md",
        "bin/gac/gac-local-gate.py",
        ".omo/_truth/registry/debt.yaml",   # 目录本身不是 items 下的条目
    ],
)
def test_unowned_paths_are_not_flagged(mod, path: str) -> None:
    violations = mod.audit_staged([path], _owners(), "starlink-awaken", apply_env_exemption=False)
    assert not any(path in v for v in violations), f"{path} 被误报: {violations}"


# ── ③ 两种豁免语义（这是本检测器最容易搞混的地方）──────────────────


def test_env_exemption_is_off_in_delivery_face(mod, monkeypatch) -> None:
    """`apply_env_exemption=False`（交付面）下, 即使 CI env 在也不豁免。"""
    monkeypatch.setenv("CI", "true")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    violations = mod.audit_staged(
        [".omo/debt/items/SYNTHETIC-SELF-PROOF.yaml"],
        _owners(),
        "starlink-awaken",
        apply_env_exemption=False,
    )
    assert violations, "交付面口径被 env 豁免了 —— 交付出来的 diff 会永不生效"


def test_env_exemption_is_on_in_staged_face(mod, monkeypatch) -> None:
    """`apply_env_exemption=True`（暂存面）下, CI env 才豁免。"""
    monkeypatch.setenv("CI", "true")
    violations = mod.audit_staged(
        [".omo/debt/items/SYNTHETIC-SELF-PROOF.yaml"],
        _owners(),
        "starlink-awaken",
        apply_env_exemption=True,
    )
    assert not violations, "暂存面口径没有按预期豁免 CI"


# ── ④ broker 回执的候选根：写入面与审计面必须是同一批根 ─────────────────
#
# 2026-12-16 实测: 在 worktree 里 `omo_debt_cli close` 销两条债, 推送被本审计拦死
# —— CLI 侧 `resolve_receipt_log_path` 用的是**它自己 import 到的** `repo_root`
# (本机解析到安装根 `~/.local/opt/omostation`), 回执落在那里; 而本审计的三个候选
# (state/code/canonical) 都不含安装根 ⇒ 回执永远看不见 ⇒ **在 worktree 里销账推不上去**。


def _repo_root_module():
    lib = str(ROOT / "bin" / "lib")
    if lib not in sys.path:
        sys.path.insert(0, lib)
    import repo_root

    return repo_root


def test_receipt_candidates_include_this_checkout(mod) -> None:
    """broker 用 `--omo-dir <本检出>/.omo` 跑时, 回执落在本检出 —— 必须能看见。"""
    cands = mod._candidate_receipt_logs()
    assert (ROOT / ".omo" / "_delivery" / "omo-debt-writes.jsonl") in cands


def test_receipt_candidates_include_install_root(mod, monkeypatch) -> None:
    """`omo_debt_cli` 常从安装根跑, 它 import 到的 `repo_root` 也解析到那里。"""
    repo_root = _repo_root_module()
    fake = Path("/tmp/fake-install-root")
    monkeypatch.setattr(repo_root, "install_root", lambda: fake)
    cands = mod._candidate_receipt_logs()
    assert (fake / ".omo" / "_delivery" / "omo-debt-writes.jsonl") in cands


def test_absent_install_root_is_tolerated(mod, monkeypatch) -> None:
    """未落位安装位的机器 (CI、别人的机器) 上 `install_root()` 返回 None —— 不能抛。"""
    repo_root = _repo_root_module()
    monkeypatch.setattr(repo_root, "install_root", lambda: None)
    assert mod._candidate_receipt_logs() is not None


def test_receipt_in_install_root_actually_proves_the_write(mod, monkeypatch, tmp_path) -> None:
    """**端到端**: 回执落在安装根时, `resolve_local_proof` 必须真的认。

    这是本次修复要解决的那件事本身 (2026-12-16 在 worktree 里销债被推不上去):
    CLI 侧 `resolve_receipt_log_path` 用的是它 import 到的 `repo_root.state_root()`,
    本机解析到安装根 ⇒ 回执在那里; 审计原先看不见。
    """
    import json

    items = sorted((ROOT / ".omo" / "debt" / "items").glob("*.yaml"))
    assert items, "真实仓里没有债条目 —— 本用例失去被检对象"
    rel = items[0].relative_to(ROOT).as_posix()
    blob = mod._git_file_sha256(rel, "HEAD")
    assert blob, rel

    fake = tmp_path / "fake-install-root"
    log = fake / ".omo" / "_delivery" / "omo-debt-writes.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text(
        json.dumps({"path": rel, "sha256": blob, "command": "close"}) + "\n",
        encoding="utf-8",
    )
    repo_root = _repo_root_module()
    monkeypatch.setattr(repo_root, "install_root", lambda: fake)

    proof = mod.resolve_local_proof(rel)
    assert proof and proof["kind"] == "broker_receipt", proof
    assert proof["sha256"] == blob
