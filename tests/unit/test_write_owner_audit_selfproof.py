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


def test_debt_dir_rule_actually_matches(mod) -> None:
    """真正生效的属主声明要成立: 顶层列表里有 `.omo/debt/**` 且 owner 是 script:*。

    注意 `write-owners.yaml` 里另有一个**嵌套**块 `.omo/debt/: {_dir: omo-debt,
    _rule: no-direct-write}` —— 它**不被 `load_owners()` 消费**（后者只读顶层
    `write_owners` 列表）。生效的是列表条目, 所以本断言只认列表。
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
