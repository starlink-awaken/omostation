#!/usr/bin/env python3
"""omostation user-home bootstrap CLI (decoupling Phase 0)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import omostation_home  # noqa: E402
import omostation_migrate  # noqa: E402
import omostation_projects  # noqa: E402
import omostation_audit  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="omostation")
    sub = ap.add_subparsers(dest="command", required=True)
    for name in ("init", "doctor", "paths"):
        p = sub.add_parser(name)
        p.add_argument("--home", help="override OMOSTATION_HOME for this call")
        p.add_argument("--json", action="store_true", help="emit JSON")
    pa = sub.add_parser("audit")
    pa.add_argument("--code-root", default=str(Path(__file__).resolve().parents[2]))
    pa.add_argument("--json", action="store_true", help="emit JSON")
    pm = sub.add_parser("migrate")
    pm.add_argument("--from", dest="source", required=True)
    pm.add_argument("--to", dest="target_home", default=None)
    pm.add_argument("--apply", action="store_true")
    pm.add_argument("--include-docs", action="store_true")
    pm.add_argument("--docs-target", default=None)
    pm.add_argument("--hash", action="store_true")
    pm.add_argument("--verify", action="store_true")
    pm.add_argument("--cutover", action="store_true")
    pm.add_argument("--legacy-symlink", action="store_true")
    pm.add_argument("--json", action="store_true")
    pp = sub.add_parser("projects")
    pp.add_argument("--home", help="override OMOSTATION_HOME for this call")
    pp.add_argument("--json", action="store_true", help="emit JSON")
    pps = pp.add_subparsers(dest="projects_command", required=True)
    pl = pps.add_parser("list")
    pl.add_argument("--json", action="store_true")
    pc = pps.add_parser("check")
    pc.add_argument("--json", action="store_true")
    ps = pps.add_parser("scan")
    ps.add_argument("--code-root", default=str(Path(__file__).resolve().parents[2]))
    ps.add_argument("--json", action="store_true")
    pr = pps.add_parser("register")
    pr.add_argument("--json", action="store_true")
    pr.add_argument("--id", required=True)
    pr.add_argument("--path", required=True)
    pr.add_argument("--root-env", default=None)
    pr.add_argument("--kind", default="project")
    pr.add_argument("--status", default="admitted")
    pr.add_argument("--apply", action="store_true")
    pe = sub.add_parser("env")
    pe.add_argument("--home", help="override OMOSTATION_HOME for this call")
    pe.add_argument("--json", action="store_true", help="emit JSON")
    pe.add_argument("--shell", action="store_true", help="emit shell export lines")
    args = ap.parse_args(argv)
    home = getattr(args, "home", None)
    if args.command == "init":
        result = omostation_home.init_home(home=home)
        rc = 0
    elif args.command == "doctor":
        result = omostation_home.doctor(home=home, code_root=Path(__file__).resolve().parents[2])
        rc = 0 if result.get("ok") else 1
    elif args.command == "env":
        exports = omostation_home.env_exports(home=home)
        result = {"ok": True, "exports": exports}
        rc = 0
    elif args.command == "audit":
        try:
            result = {"ok": True, "operation": "audit", **omostation_audit.audit_code_root(args.code_root)}
            rc = 0
        except Exception as exc:
            result = {"ok": False, "operation": "audit", "error": str(exc)}
            rc = 2
    elif args.command == "migrate":
        target = args.target_home or str(omostation_home.home_root())
        try:
            plan = omostation_migrate.build_plan(args.source, target, include_docs=args.include_docs,
                                                 docs_target=args.docs_target, hash_files=args.hash or args.verify)
            if args.cutover:
                cut = omostation_migrate.cutover(plan, legacy_symlink=getattr(args, "legacy_symlink", False))
                result = {"ok": cut.get("ok"), "operation": "migrate.cutover", "cutover": cut,
                          "plan": {k: v for k, v in plan.items() if k != "files"}}
                rc = 0 if cut.get("ok") else 1
            elif args.verify:
                verified = omostation_migrate.verify_plan(plan)
                result = {"ok": verified["ok"], "operation": "migrate.verify", "verified": verified,
                          "plan": {k: v for k, v in plan.items() if k != "files"}}
                rc = 0 if verified["ok"] else 1
            elif args.apply:
                applied = omostation_migrate.apply_plan(plan)
                result = {"ok": applied["ok"], "operation": "migrate", "applied": applied,
                          "plan": {k: v for k, v in plan.items() if k != "files"}}
                rc = 0 if applied["ok"] else 1
            else:
                result = {"ok": True, "operation": "migrate", "dry_run": True,
                          "plan": {k: v for k, v in plan.items() if k != "files"},
                          "files_sample": plan["files"][:20]}
                rc = 0
        except Exception as exc:
            result = {"ok": False, "operation": "migrate", "error": str(exc)}
            rc = 2
    elif args.command == "projects":
        try:
            if args.projects_command == "list":
                result = {"ok": True, "operation": "projects.list",
                          **omostation_projects.list_projects(home=home)}
                rc = 0
            elif args.projects_command == "check":
                result = {"operation": "projects.check",
                          **omostation_projects.check_projects(home=home)}
                rc = 0 if result.get("ok") else 1
            elif args.projects_command == "scan":
                result = {"operation": "projects.scan",
                          **omostation_projects.scan_legacy_projects(args.code_root, home=home)}
                rc = 0
            else:
                result = {"operation": "projects.register",
                          **omostation_projects.register_project(
                              args.id, args.path, root_env=args.root_env,
                              kind=args.kind, status=args.status, apply=args.apply, home=home)}
                rc = 0 if result.get("ok") else 1
        except Exception as exc:
            result = {"ok": False, "operation": "projects", "error": str(exc)}
            rc = 2
    else:
        result = {"ok": True, "paths": omostation_home.paths(home=home)}
        rc = 0
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        if args.command == "paths":
            for k, v in result["paths"].items():
                print(f"{k}: {v}")
        elif args.command == "env":
            if getattr(args, "shell", False):
                for k, v in result["exports"].items():
                    print(f'export {k}="{v}"')
            else:
                print(json.dumps(result["exports"], ensure_ascii=False, indent=2))
        elif args.command == "audit":
            if result.get("ok"):
                print(f"code_root: {result['code_root']} submodules={result['gitmodules_entries']}")
                for item in result["items"]:
                    print(f"  {item['name']}: exists={item['exists']} files={item['files']} bytes={item['bytes']}")
            else:
                print(result.get("error"))
        elif args.command == "migrate":
            if result.get("ok"):
                pl = result.get("plan", {})
                print(f"source={pl.get('source')} target_home={pl.get('target_home')} dry_run={result.get('dry_run')}")
                for item in pl.get("items", []):
                    print(f"  {item['name']}: {item['file_count']} files -> {item['target']}")
                print(f"  conflicts={pl.get('conflicts_count')} projects={len(pl.get('projects_detected', []))}")
            else:
                print(result.get("error") or result.get("applied", {}).get("errors"))
        elif args.command == "init":
            print(f"home: {result['home_root']} (created {len(result['created'])} paths)")
        elif args.command == "projects":
            if not result.get("ok"):
                print(result.get("error"))
            elif args.projects_command == "list":
                for item in result.get("roots", []):
                    print(f"{item.get('id')}: {item.get('resolved_path')} exists={item.get('exists')}")
            elif args.projects_command == "check":
                print(f"ok={result.get('ok')} count={result.get('count')} issues={len(result.get('issues', []))}")
                for issue in result.get("issues", []):
                    print(f"  {issue.get('code')}: {issue.get('detail')}")
            elif args.projects_command == "scan":
                print(f"projects={result.get('count')} registered={result.get('registered_count')}")
                for item in result.get("projects", []):
                    print(f"  {item['id']}: git={item['is_git']} registered={item['registered']} {item['path']}")
            else:
                print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            for check in result["checks"]:
                print(("OK " if check["ok"] else "FAIL ") + check["name"])
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
