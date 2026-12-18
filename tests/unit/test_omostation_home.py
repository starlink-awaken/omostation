from __future__ import annotations

import importlib.util
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "bin" / "lib" / "omostation_home.py"
spec = importlib.util.spec_from_file_location("omostation_home", SPEC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def test_paths_default_to_user_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("OMOSTATION_HOME", raising=False)
    monkeypatch.delenv("OMOSTATION_WORKSPACE_ROOT", raising=False)
    monkeypatch.delenv("OMOSTATION_STATE_ROOT", raising=False)
    monkeypatch.delenv("OMOSTATION_RUNTIME_ROOT", raising=False)
    monkeypatch.delenv("L4_DOCUMENTS_ROOT", raising=False)
    p = mod.paths()
    assert p["home_root"] == str(tmp_path / ".omostation")
    assert p["workspace_root"] == str(tmp_path / ".omostation")
    assert p["runtime_root"] == str(tmp_path / ".omostation" / "runtime")
    assert p["docs_root"] == str(tmp_path / "Documents")


def test_init_creates_user_layout_idempotently(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("OMOSTATION_HOME", raising=False)
    monkeypatch.delenv("OMOSTATION_STATE_ROOT", raising=False)
    first = mod.init_home()
    assert first["ok"] and first["created"]
    home = tmp_path / ".omostation"
    for rel in (".omo/tasks/planned", ".omo/workers/runs", "runtime/omo", "config"):
        assert (home / rel).is_dir()
    second = mod.init_home()
    assert second["created"] == []
    assert "config/omostation.yaml" in [str(Path(x).relative_to(home)) for x in second["existing"]]


def test_init_respects_explicit_home_and_no_overwrite(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    target = tmp_path / "custom-home"
    out = mod.init_home(home=str(target))
    assert out["home_root"] == str(target.resolve())
    cfg = target / "config" / "omostation.yaml"
    cfg.write_text("sentinel\n", encoding="utf-8")
    mod.init_home(home=str(target))
    assert cfg.read_text() == "sentinel\n"


def test_docs_and_runtime_env_overrides(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("OMOSTATION_HOME", str(tmp_path / "oh"))
    monkeypatch.setenv("L4_DOCUMENTS_ROOT", str(tmp_path / "docs-ext"))
    monkeypatch.setenv("OMOSTATION_RUNTIME_ROOT", str(tmp_path / "runtime-ext"))
    p = mod.paths()
    assert p["home_root"] == str((tmp_path / "oh").resolve())
    assert p["docs_root"] == str((tmp_path / "docs-ext").resolve())
    assert p["runtime_root"] == str((tmp_path / "runtime-ext").resolve())


def test_doctor_is_read_only(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("OMOSTATION_HOME", raising=False)
    bad = mod.doctor()
    assert bad["ok"] is False
    assert not (tmp_path / ".omostation").exists()
    mod.init_home()
    good = mod.doctor()
    assert good["ok"] is True


def test_repo_root_uses_omostation_home_env(tmp_path, monkeypatch):
    import sys
    sys.path.insert(0, str(ROOT / "bin" / "lib"))
    import repo_root
    monkeypatch.setenv("OMOSTATION_HOME", str(tmp_path / "oh"))
    monkeypatch.delenv("OMOSTATION_STATE_ROOT", raising=False)
    assert repo_root.state_root() == (tmp_path / "oh").resolve()
    assert repo_root.event_ledger_path() == (tmp_path / "oh").resolve() / "runtime" / "omo" / "event-ledger.sqlite3"


def test_repo_root_uses_initialized_user_home_marker(tmp_path, monkeypatch):
    import sys
    sys.path.insert(0, str(ROOT / "bin" / "lib"))
    import repo_root
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("OMOSTATION_HOME", raising=False)
    monkeypatch.delenv("OMOSTATION_STATE_ROOT", raising=False)
    (tmp_path / ".omostation" / ".omo").mkdir(parents=True)
    assert repo_root.state_root() == tmp_path / ".omostation"


def test_migrate_dry_run_and_apply_copy_only(tmp_path, monkeypatch):
    import sys
    sys.path.insert(0, str(ROOT / "bin" / "lib"))
    import omostation_migrate
    src = tmp_path / "legacy"
    (src / ".omo/tasks/planned").mkdir(parents=True)
    (src / ".omo/tasks/planned/T1.yaml").write_text("id: T1\n")
    (src / "runtime/omo").mkdir(parents=True)
    (src / "runtime/omo/event-ledger.sqlite3").write_bytes(b"ledger")
    (src / "projects/p1").mkdir(parents=True)
    (src / "projects/p1/readme.md").write_text("proj")
    target = tmp_path / "home"
    plan = omostation_migrate.build_plan(src, target)
    assert plan["dry_run"] is True
    assert plan["conflicts_count"] == 0
    assert any(i["name"] == ".omo" and i["file_count"] == 1 for i in plan["items"])
    assert "p1" in plan["projects_detected"]
    assert not target.exists()
    applied = omostation_migrate.apply_plan(plan)
    assert applied["ok"] and applied["copied"] == 2
    assert (target / ".omo/tasks/planned/T1.yaml").read_text() == "id: T1\n"
    assert (target / "runtime/omo/event-ledger.sqlite3").read_bytes() == b"ledger"
    assert (src / ".omo/tasks/planned/T1.yaml").exists()
    assert applied["manifest"] and Path(applied["manifest"]).is_file()
    # second apply must skip existing without overwrite
    (src / ".omo/tasks/planned/T1.yaml").write_text("id: T1-new\n")
    again = omostation_migrate.apply_plan(plan)
    assert again["ok"] and again["skipped"] >= 1
    assert (target / ".omo/tasks/planned/T1.yaml").read_text() == "id: T1\n"


def test_projects_registry_register_dry_run_apply_and_list(tmp_path, monkeypatch):
    import sys
    sys.path.insert(0, str(ROOT / "bin" / "lib"))
    import omostation_projects
    home = tmp_path / "oh"
    proj = tmp_path / "proj-a"
    proj.mkdir()
    dry = omostation_projects.register_project("proj-a", str(proj), apply=False, home=str(home))
    assert dry["ok"] and dry["dry_run"] is True
    reg = home / ".omo/_truth/registry/external-write-roots.yaml"
    assert not reg.exists()
    applied = omostation_projects.register_project("proj-a", str(proj), root_env="PROJ_A_ROOT",
                                                    apply=True, home=str(home))
    assert applied["ok"] and applied["dry_run"] is False
    assert reg.is_file()
    listed = omostation_projects.list_projects(home=str(home))
    assert len(listed["roots"]) == 1
    item = omostation_projects.resolve_project("proj-a", home=str(home))
    assert item["exists"] is True
    try:
        omostation_projects.register_project("proj-a", str(proj), apply=True, home=str(home))
    except ValueError as exc:
        assert "already registered" in str(exc)
    else:
        raise AssertionError("duplicate id must fail")


def test_migrate_docs_goes_to_external_docs_target(tmp_path):
    import sys
    sys.path.insert(0, str(ROOT / "bin" / "lib"))
    import omostation_migrate
    src = tmp_path / "legacy"
    (src / "docs").mkdir(parents=True)
    (src / "docs/readme.md").write_text("doc")
    home = tmp_path / "home"
    docs_target = tmp_path / "Documents" / "omostation"
    plan = omostation_migrate.build_plan(src, home, include_docs=True, docs_target=docs_target)
    doc_items = [i for i in plan["items"] if i["name"] == "docs"]
    assert doc_items and doc_items[0]["target"] == str(docs_target)
    applied = omostation_migrate.apply_plan(plan)
    assert applied["ok"] and (docs_target / "readme.md").read_text() == "doc"


def test_repo_root_user_plane_wrappers(tmp_path, monkeypatch):
    import sys
    sys.path.insert(0, str(ROOT / "bin" / "lib"))
    import repo_root
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("OMOSTATION_HOME", raising=False)
    monkeypatch.delenv("OMOSTATION_STATE_ROOT", raising=False)
    monkeypatch.delenv("L4_DOCUMENTS_ROOT", raising=False)
    (tmp_path / ".omostation" / ".omo").mkdir(parents=True)
    assert repo_root.workspace_root() == tmp_path / ".omostation"
    assert repo_root.runtime_root() == tmp_path / ".omostation" / "runtime"
    assert repo_root.docs_root() == tmp_path / "Documents"
    monkeypatch.setenv("L4_DOCUMENTS_ROOT", str(tmp_path / "docs-ext"))
    assert repo_root.docs_root() == (tmp_path / "docs-ext").resolve()
    assert repo_root.projects_registry_path() == (
        tmp_path / ".omostation" / ".omo" / "_truth" / "registry" / "external-write-roots.yaml"
    )


def test_doctor_warns_when_code_root_still_has_runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("OMOSTATION_HOME", raising=False)
    monkeypatch.delenv("OMOSTATION_STATE_ROOT", raising=False)
    mod.init_home()
    code_root = tmp_path / "code-repo"
    (code_root / ".omo").mkdir(parents=True)
    (code_root / "runtime").mkdir(parents=True)
    out = mod.doctor(code_root=code_root)
    codes = {w["code"] for w in out.get("warnings", [])}
    assert "CODE_ROOT_HAS_OMO" in codes
    assert "CODE_ROOT_HAS_RUNTIME" in codes
    assert out["ok"] is True  # warnings do not fail required home checks


def test_projects_check_detects_missing_and_duplicates(tmp_path):
    import sys
    sys.path.insert(0, str(ROOT / "bin" / "lib"))
    import omostation_projects
    home = tmp_path / "oh"
    p1 = tmp_path / "p1"
    p1.mkdir()
    omostation_projects.register_project("a", str(p1), apply=True, home=str(home))
    reg = home / ".omo/_truth/registry/external-write-roots.yaml"
    data = __import__("yaml").safe_load(reg.read_text())
    data["roots"].append({"id": "a", "path": str(tmp_path / "missing"), "kind": "project", "status": "admitted"})
    reg.write_text(__import__("yaml").safe_dump(data, sort_keys=False))
    out = omostation_projects.check_projects(home=str(home))
    assert out["ok"] is False
    codes = {i["code"] for i in out["issues"]}
    assert "DUPLICATE_ID" in codes
    assert "PATH_MISSING" in codes


def test_migrate_verify_detects_ok_and_tamper(tmp_path):
    import sys
    sys.path.insert(0, str(ROOT / "bin" / "lib"))
    import omostation_migrate
    src = tmp_path / "legacy"
    (src / ".omo/tasks/planned").mkdir(parents=True)
    (src / ".omo/tasks/planned/T1.yaml").write_text("id: T1\n")
    home = tmp_path / "home"
    plan = omostation_migrate.build_plan(src, home)
    applied = omostation_migrate.apply_plan(plan)
    assert applied["ok"]
    plan_hash = omostation_migrate.build_plan(src, home, hash_files=True)
    ok = omostation_migrate.verify_plan(plan_hash)
    assert ok["ok"] is True and ok["checked"] == 1
    (home / ".omo/tasks/planned/T1.yaml").write_text("tampered\n")
    bad = omostation_migrate.verify_plan(plan_hash)
    assert bad["ok"] is False and bad["mismatched_count"] == 1


def test_legacy_workspace_detection_and_doctor_warning(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("OMOSTATION_HOME", raising=False)
    monkeypatch.delenv("OMOSTATION_STATE_ROOT", raising=False)
    monkeypatch.delenv("OMOSTATION_LEGACY_WORKSPACE_ROOT", raising=False)
    assert mod.legacy_workspace_root() is None
    (tmp_path / "Workspace" / ".omo").mkdir(parents=True)
    assert mod.legacy_workspace_root() == tmp_path / "Workspace"
    mod.init_home()
    out = mod.doctor()
    assert any(w["code"] == "LEGACY_WORKSPACE_PRESENT" for w in out["warnings"])


def test_audit_code_root_read_only(tmp_path):
    import sys
    sys.path.insert(0, str(ROOT / "bin" / "lib"))
    import omostation_audit
    root = tmp_path / "repo"
    (root / ".omo/tasks/planned").mkdir(parents=True)
    (root / ".omo/tasks/planned/x.yaml").write_text("x")
    (root / "docs").mkdir()
    (root / "docs/a.md").write_text("doc")
    (root / ".gitmodules").write_text("[submodule \"x\"]\n  path = projects/omo\n  url = x\n")
    out = omostation_audit.audit_code_root(root)
    by = {i["name"]: i for i in out["items"]}
    assert by[".omo"]["files"] == 1 and by[".omo"]["exists"] is True
    assert by["docs"]["files"] == 1
    assert out["gitmodules_entries"] == 1
    assert out["ok"] is False
    assert out["recommendations"]


def test_migrate_apply_does_not_block_source_registry_with_init_template(tmp_path):
    import sys
    sys.path.insert(0, str(ROOT / "bin" / "lib"))
    import omostation_migrate
    src = tmp_path / "legacy"
    (src / ".omo/_truth/registry").mkdir(parents=True)
    reg = src / ".omo/_truth/registry/external-write-roots.yaml"
    reg.write_text("schema: external-write-root-registry/v1\nroots:\n  - id: p\n    path: /tmp\n")
    home = tmp_path / "home"
    plan = omostation_migrate.build_plan(src, home)
    applied = omostation_migrate.apply_plan(plan)
    assert applied["ok"] and applied["copied"] == 1
    target = home / ".omo/_truth/registry/external-write-roots.yaml"
    assert target.read_text() == reg.read_text()
    verified = omostation_migrate.verify_plan(omostation_migrate.build_plan(src, home, hash_files=True))
    assert verified["ok"] is True


def test_migrate_cutover_moves_source_after_verify(tmp_path):
    import sys
    sys.path.insert(0, str(ROOT / "bin" / "lib"))
    import omostation_migrate
    src = tmp_path / "legacy"
    (src / ".omo/tasks/planned").mkdir(parents=True)
    (src / ".omo/tasks/planned/T1.yaml").write_text("id: T1\n")
    (src / "runtime/omo").mkdir(parents=True)
    (src / "runtime/omo/event-ledger.sqlite3").write_bytes(b"ledger")
    home = tmp_path / "home"
    plan = omostation_migrate.build_plan(src, home)
    out = omostation_migrate.cutover(plan)
    assert out["ok"] is True
    assert (home / ".omo/tasks/planned/T1.yaml").read_text() == "id: T1\n"
    assert (home / "runtime/omo/event-ledger.sqlite3").read_bytes() == b"ledger"
    assert not (src / ".omo").exists()
    assert not (src / "runtime").exists()
    assert (Path(out["backup_dir"]) / ".omo/tasks/planned/T1.yaml").exists()
    assert Path(out["manifest"]).is_file()


def test_env_exports_match_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("OMOSTATION_HOME", raising=False)
    monkeypatch.delenv("OMOSTATION_STATE_ROOT", raising=False)
    exports = mod.env_exports()
    assert exports["OMOSTATION_HOME"] == str(tmp_path / ".omostation")
    assert exports["OMOSTATION_RUNTIME_ROOT"] == str(tmp_path / ".omostation" / "runtime")
    assert exports["L4_DOCUMENTS_ROOT"] == str(tmp_path / "Documents")


def test_migrate_cutover_can_leave_legacy_symlink(tmp_path):
    import sys
    sys.path.insert(0, str(ROOT / "bin" / "lib"))
    import omostation_migrate
    src = tmp_path / "legacy"
    (src / ".omo/tasks/planned").mkdir(parents=True)
    (src / ".omo/tasks/planned/T1.yaml").write_text("id: T1\n")
    home = tmp_path / "home"
    plan = omostation_migrate.build_plan(src, home)
    out = omostation_migrate.cutover(plan, legacy_symlink=True)
    assert out["ok"]
    assert (src / ".omo").is_symlink()
    assert (src / ".omo/tasks/planned/T1.yaml").read_text() == "id: T1\n"


def test_doctor_accepts_matching_legacy_symlink(tmp_path, monkeypatch):
    import os
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("OMOSTATION_HOME", raising=False)
    monkeypatch.delenv("OMOSTATION_STATE_ROOT", raising=False)
    mod.init_home()
    repo = tmp_path / "repo"
    repo.mkdir()
    os.symlink(tmp_path / ".omostation" / ".omo", repo / ".omo")
    out = mod.doctor(code_root=repo)
    assert not any(w["code"].startswith("CODE_ROOT_HAS") for w in out["warnings"])


def test_projects_scan_legacy_projects(tmp_path, monkeypatch):
    import sys
    sys.path.insert(0, str(ROOT / "bin" / "lib"))
    import omostation_projects
    root = tmp_path / "repo"
    (root / "projects/p1/.git").mkdir(parents=True)
    (root / "projects/p2").mkdir(parents=True)
    out = omostation_projects.scan_legacy_projects(root, home=str(tmp_path / "home"))
    assert out["count"] == 2
    assert {x["id"] for x in out["projects"]} == {"p1", "p2"}
    assert all(x["kind"] == "project" for x in out["projects"])
