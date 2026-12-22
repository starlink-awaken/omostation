from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path


def _load_module():
    path = Path(__file__).parents[1] / "bin" / "ssot" / "tool-usage-audit.py"
    spec = importlib.util.spec_from_file_location("tool_usage_audit_candidate", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_reference_scan_preserves_same_stem_exclusion(tmp_path: Path) -> None:
    root = tmp_path
    (root / "bin" / "ssot").mkdir(parents=True)
    (root / "bin" / "other").mkdir(parents=True)
    (root / "projects").mkdir()
    (root / "bin" / "ssot" / "alpha.py").write_text("# alpha self-reference\n")
    (root / "bin" / "ssot" / "beta.py").write_text("# beta self-reference\n")
    (root / "bin" / "other" / "consumer.py").write_text("alpha and beta\n")

    result = _load_module().audit_tools(root)
    by_name = {item["name"]: item for item in result["tools"]}
    assert by_name["alpha"]["refs"]["scripts"] is True
    assert by_name["beta"]["refs"]["scripts"] is True


def test_fast_scan_matches_legacy_fixture(tmp_path: Path) -> None:
    root = tmp_path
    (root / "bin" / "ssot").mkdir(parents=True)
    (root / "projects").mkdir()
    (root / "Makefile").write_text("all: alpha\n")
    (root / "bin" / "ssot" / "alpha.py").write_text("print('gamma')\n")
    (root / "bin" / "ssot" / "gamma.py").write_text("# no references\n")
    (root / "projects" / "consumer.py").write_text("gamma\n")

    result = _load_module().audit_tools(root)
    by_name = {item["name"]: item for item in result["tools"]}
    assert by_name["alpha"]["refs"] == {"makefile": True, "ci": False, "scripts": False}
    assert by_name["gamma"]["refs"] == {"makefile": False, "ci": False, "scripts": True}


def test_rg_error_fails_closed(monkeypatch, tmp_path: Path) -> None:
    module = _load_module()
    (tmp_path / "bin" / "ssot").mkdir(parents=True)
    (tmp_path / "bin" / "ssot" / "alpha.py").write_text("alpha\n")

    monkeypatch.setattr(module.shutil, "which", lambda _: "/usr/bin/rg")
    monkeypatch.setattr(
        module.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 2, "", "invalid pattern"),
    )
    try:
        module.audit_tools(tmp_path)
    except RuntimeError as exc:
        assert "rc=2" in str(exc)
    else:
        raise AssertionError("rg errors must fail closed")


def test_python_fallback_has_wall_clock_budget(tmp_path: Path) -> None:
    module = _load_module()
    (tmp_path / "bin" / "ssot").mkdir(parents=True)
    (tmp_path / "bin" / "ssot" / "alpha.py").write_text("alpha\n")
    try:
        module._python_reference_scan(tmp_path, ["alpha"], budget_seconds=0)
    except TimeoutError:
        pass
    else:
        raise AssertionError("fallback scan must enforce its budget")
