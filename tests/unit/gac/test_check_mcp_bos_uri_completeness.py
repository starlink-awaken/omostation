"""`check-mcp-bos-uri-completeness` 的域清单提取口径 (hermetic)。

缺陷 (2026-12-13 实测): `_load_bos_domains_from_standard()` 只认 `` `bos://X/` ``
形态, 而标准文档 `.omo/standards/bos-uri-domain-standard.md` **自己的域表**用的是
`` | `X` | <数量> | <说明> | `` (不带 bos:// 前缀) —— 12 个域整张表提取不到。

后果: `check_bos_uri_standard()` (gac-gate.yml, **gate=true 阻塞**) 会把只在域表里
声明的域报成「未登记」⇒ exit 3。实测本机报出 agent-cell / bcos / documents /
harness / perception / resident / system 等 10 条假阳性 (多数在 bos-services 等
来源里也有, 所以 CI 一直没红 —— 属潜伏假阳性源)。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "bin" / "gac" / "check-mcp-bos-uri-completeness.py"


def _load():
    spec = importlib.util.spec_from_file_location("bos_uri_completeness", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["bos_uri_completeness"] = module
    spec.loader.exec_module(module)
    return module


MODULE = _load()


def _synthetic_standard(tmp_path: Path, body: str) -> Path:
    doc = tmp_path / "bos-uri-domain-standard.md"
    doc.write_text(body, encoding="utf-8")
    return doc


def test_domain_table_form_is_extracted(tmp_path, monkeypatch) -> None:
    """`| `X` | <数量> |` 形态必须进清单 —— 这是标准文档自己的域表。"""
    doc = _synthetic_standard(
        tmp_path,
        "| Domain | Count | 说明 |\n|---|---|---|\n"
        "| `alpha` | 3 | 甲 |\n"
        "| `beta-domain` | 1 | 乙 |\n",
    )
    monkeypatch.setattr(MODULE, "BOS_STANDARD", doc)
    domains = MODULE._load_bos_domains_from_standard()
    assert {"alpha", "beta-domain"} <= domains


def test_non_domain_tables_are_not_absorbed(tmp_path, monkeypatch) -> None:
    """反面: 第 2 列不是数字的表不得被当成域表 (否则任意括号词都变合法域)。"""
    doc = _synthetic_standard(
        tmp_path,
        "| `name` | `desc` |\n|---|---|\n| `gamma` | 不是数字 |\n",
    )
    monkeypatch.setattr(MODULE, "BOS_STANDARD", doc)
    assert "gamma" not in MODULE._load_bos_domains_from_standard()


def test_real_standard_table_domains_are_present() -> None:
    """真实标准文档的域表 12 个域都要提取到 (本机复算, 不依赖子模块)。"""
    domains = MODULE._load_bos_domains_from_standard()
    for d in ("agent-cell", "bcos", "documents", "harness", "perception", "resident", "system"):
        assert d in domains, (d, sorted(domains))


def test_uri_in_table_only_domain_is_not_flagged(tmp_path, monkeypatch) -> None:
    """端到端: 某域**只**在域表里声明时, 引用它的 bos:// URI 不得被报「未登记」。"""
    doc = _synthetic_standard(tmp_path, "| `zeta` | 2 | 说明 |\n")
    (tmp_path / "a.yaml").write_text("uri: bos://zeta/x/y\n", encoding="utf-8")
    monkeypatch.setattr(MODULE, "BOS_STANDARD", doc)
    monkeypatch.setattr(MODULE, "BOS_SERVICES", tmp_path / "absent.yaml")
    monkeypatch.setattr(MODULE, "BOS_ROUTES_DIR", tmp_path / "absent-routes")
    monkeypatch.setattr(MODULE, "BOS_DOMAINS_DIR", tmp_path / "absent-domains")
    domains = MODULE._load_bos_domains_from_standard()
    monkeypatch.setattr(MODULE, "VALID_DOMAINS", domains)
    issues, seen = MODULE.check_bos_uri_standard(tmp_path)
    assert "zeta" in seen
    assert issues == [], issues
