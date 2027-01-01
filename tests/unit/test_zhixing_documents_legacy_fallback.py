"""2027-01-01: 文档库域化重组后的只读旧库回退。

镜像库 (`@管理域/.../织星主权智能操作系统文档库`) 的 registry 仍引用 8 篇只存在于
旧扁平副本 (`@学习进化/_archive/基建架构-织星系统文档库/`) 的文档。回退根只在主根
缺文件时按 basename 命中:
- 条目未声明 content_sha256(或哈希一致) ⇒ 从旧库读取, 状态 OBSERVED;
- 条目声明了 content_sha256 而旧库文件哈希不一致 ⇒ 不冒充已登记版本, 保持主根
  解析 (missing 软缺口), 并在记录里带 legacy_copy 漂移证据。
"""
from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ASSET = ROOT / "bin/panorama/assets/host/strategy_sources.py.asset"


def _load():
    if "probe_utils" not in sys.modules:
        stub = types.ModuleType("probe_utils")
        stub.redact_secrets = lambda text: text
        sys.modules["probe_utils"] = stub
    loader = importlib.machinery.SourceFileLoader("strategy_sources_legacy", str(ASSET))
    spec = importlib.util.spec_from_loader("strategy_sources_legacy", loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules["strategy_sources_legacy"] = module
    loader.exec_module(module)
    return module


def _registry(entries: list[dict]) -> str:
    lines = ["documents:"]
    for entry in entries:
        lines.append(f"  - document_id: {entry['document_id']}")
        lines.append(f"    path: {entry['path']}")
        lines.append(f"    title: {entry.get('title', entry['document_id'])}")
        if entry.get("content_sha256"):
            lines.append(f"    content_sha256: {entry['content_sha256']}")
    return "\n".join(lines) + "\n"


def _make_library(root: Path, entries: list[dict]) -> Path:
    (root / ".library").mkdir(parents=True)
    (root / ".library" / "registry.yaml").write_text(_registry(entries), encoding="utf-8")
    return root


def test_missing_document_falls_back_to_legacy_flat_copy(monkeypatch, tmp_path):
    module = _load()
    legacy = tmp_path / "legacy"
    legacy.mkdir()
    (legacy / "执行总控甘特图-v1.yaml").write_text("schema: gantt\n", encoding="utf-8")
    monkeypatch.setenv("ZHIXING_LEGACY_LIBRARY_ROOT", str(legacy))
    library = _make_library(tmp_path / "mirror", [{
        "document_id": "ZX-DOC-GANTT-PLAN-001",
        "path": "../20-路线与阶段/执行总控甘特图-v1.yaml",
    }])
    result = module.collect_registered_documents(library)
    assert result["state"] == "OBSERVED"
    assert result["errors"] == []
    doc = result["documents"][0]
    assert doc["source_status"] == "OBSERVED"
    assert doc["path"] == str(legacy / "执行总控甘特图-v1.yaml")
    assert doc["observation_scope"] == "content_hash_and_heading_index"


def test_primary_copy_wins_over_legacy(monkeypatch, tmp_path):
    module = _load()
    legacy = tmp_path / "legacy"
    legacy.mkdir()
    (legacy / "执行总控甘特图-v1.yaml").write_text("legacy: true\n", encoding="utf-8")
    monkeypatch.setenv("ZHIXING_LEGACY_LIBRARY_ROOT", str(legacy))
    library = _make_library(tmp_path / "mirror", [{
        "document_id": "ZX-DOC-GANTT-PLAN-001",
        "path": "../20-路线与阶段/执行总控甘特图-v1.yaml",
    }])
    primary = library / "20-路线与阶段" / "执行总控甘特图-v1.yaml"
    primary.parent.mkdir(parents=True)
    primary.write_text("primary: true\n", encoding="utf-8")
    result = module.collect_registered_documents(library)
    assert result["state"] == "OBSERVED"
    assert result["documents"][0]["path"] == str(primary)
    assert "legacy_copy" not in result["documents"][0]


def test_declared_digest_drift_is_not_blessed(monkeypatch, tmp_path):
    module = _load()
    legacy = tmp_path / "legacy"
    legacy.mkdir()
    content = b"changed: after-registry\n"
    (legacy / "候选BET台账-v2.1.yaml").write_bytes(content)
    monkeypatch.setenv("ZHIXING_LEGACY_LIBRARY_ROOT", str(legacy))
    declared = "a1b2c3d4" * 8
    assert declared != hashlib.sha256(content).hexdigest()
    library = _make_library(tmp_path / "mirror", [{
        "document_id": "ZX-DOC-CANDIDATE-BETS-V21-20260926",
        "path": "../../2026-09-26-织星v2.1-执行总控审阅包/候选BET台账-v2.1.yaml",
        "content_sha256": declared,
    }])
    result = module.collect_registered_documents(library)
    assert result["state"] == "PARTIAL"
    doc = result["documents"][0]
    assert doc["source_status"] == "UNAVAILABLE"
    assert doc["source_reason"] == "missing"
    evidence = doc.get("legacy_copy") or {}
    assert evidence.get("reason") == "content_drift_not_accepted"
    assert evidence.get("declared_sha256") == declared
    assert evidence.get("sha256") == hashlib.sha256(content).hexdigest()
    assert {"source": "documents_root:2026-09-26-织星v2.1-执行总控审阅包/候选BET台账-v2.1.yaml",
            "code": "missing"} in result["errors"]


def test_no_legacy_root_keeps_missing_behavior(monkeypatch, tmp_path):
    module = _load()
    monkeypatch.setenv("ZHIXING_LEGACY_LIBRARY_ROOT", str(tmp_path / "absent"))
    library = _make_library(tmp_path / "mirror", [{
        "document_id": "ZX-DOC-GANTT-PLAN-001",
        "path": "../20-路线与阶段/执行总控甘特图-v1.yaml",
    }])
    result = module.collect_registered_documents(library)
    assert result["state"] == "PARTIAL"
    doc = result["documents"][0]
    assert doc["source_status"] == "UNAVAILABLE"
    assert "legacy_copy" not in doc
