#!/usr/bin/env python3
"""Tool Usage Audit — scan bin/ssot/ for dormant/orphaned tools.

Path B (减法收敛): identifies zero-call scripts without deleting them.
Checks: Makefile references, CI workflow references, cross-script imports.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


def _load_reference_corpus(root: Path) -> tuple[str, list[str], dict[str, set[str]]]:
    """Load each reference surface once for the whole audit.

    The audit evaluates many tool names against the same files.  Keeping the
    corpus in memory preserves the original substring semantics while
    avoiding an O(tools * files) reread of the workspace on every name.
    """
    makefile = root / "Makefile"
    makefile_text = makefile.read_text() if makefile.exists() else ""

    ci_texts: list[str] = []
    ci_dir = root / ".github" / "workflows"
    if ci_dir.is_dir():
        for wf in ci_dir.glob("*.yml"):
            try:
                ci_texts.append(wf.read_text())
            except Exception:
                continue

    script_names: dict[str, set[str]] = {}
    ssot_dir = root / "bin" / "ssot"
    if ssot_dir.is_dir():
        tool_names = [p.stem for p in sorted(ssot_dir.glob("*.py"))]
        names_file: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                prefix="tool-usage-audit-",
                suffix=".patterns",
                delete=False,
            ) as pattern_file:
                names_file = Path(pattern_file.name)
                pattern_file.write(
                    "\n".join(tool_names) + "\n"
                )
            paths = [str(path) for path in (root / "bin", root / "projects") if path.is_dir()]
            rg = shutil.which("rg")
            if rg is None:
                return makefile_text, ci_texts, _python_reference_scan(root, tool_names)
            result = subprocess.run(
                [
                    rg,
                    "--json",
                    "--fixed-strings",
                    "--file",
                    str(names_file),
                    "--glob",
                    "*.py",
                    "--no-ignore",
                    "--hidden",
                    *paths,
                ],
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            )
            if result.returncode not in (0, 1):
                raise RuntimeError(f"rg reference scan failed with rc={result.returncode}")
            for line in result.stdout.splitlines():
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if record.get("type") == "error":
                    raise RuntimeError("rg reference scan returned an error record")
                if record.get("type") != "match":
                    continue
                data = record.get("data") or {}
                path_text = ((data.get("path") or {}).get("text") or "")
                stem = Path(path_text).stem
                for match in data.get("submatches") or []:
                    name = ((match.get("match") or {}).get("text") or "")
                    if name:
                        script_names.setdefault(stem, set()).add(name)
        except FileNotFoundError:
            return makefile_text, ci_texts, _python_reference_scan(root, tool_names)
        finally:
            if names_file is not None:
                try:
                    names_file.unlink()
                except OSError:
                    pass

    return makefile_text, ci_texts, script_names


def _python_reference_scan(root: Path, tool_names: list[str], *, budget_seconds: float = 30.0) -> dict[str, set[str]]:
    """Correctness-preserving fallback with a hard wall-clock budget."""
    started = time.monotonic()
    script_names: dict[str, set[str]] = {}
    for script_dir in [root / "bin", root / "projects"]:
        if not script_dir.is_dir():
            continue
        for py_file in script_dir.rglob("*.py"):
            if time.monotonic() - started >= budget_seconds:
                raise TimeoutError(f"python reference scan exceeded {budget_seconds:.0f}s")
            try:
                text = py_file.read_text()
            except Exception:
                continue
            matches = {name for name in tool_names if name in text}
            if matches:
                script_names.setdefault(py_file.stem, set()).update(matches)
    return script_names


def _scan_references(
    name: str,
    makefile_text: str,
    ci_texts: list[str],
    script_names: dict[str, set[str]],
) -> dict[str, bool]:
    """Check if tool name appears in the preloaded reference corpus."""
    in_makefile = name in makefile_text
    in_ci = any(name in text for text in ci_texts)
    in_scripts = any(name in names for stem, names in script_names.items() if stem != name)

    return {"makefile": in_makefile, "ci": in_ci, "scripts": in_scripts}


def audit_tools(root: Path) -> dict[str, Any]:
    """Audit all bin/ssot/ tools."""
    ssot_dir = root / "bin" / "ssot"
    if not ssot_dir.is_dir():
        return {"error": "bin/ssot/ not found"}

    tools: list[dict[str, Any]] = []
    active_count = 0
    dormant_count = 0
    makefile_text, ci_texts, script_texts = _load_reference_corpus(root)

    for py_file in sorted(ssot_dir.glob("*.py")):
        name = py_file.stem
        line_count = sum(1 for _ in open(py_file))
        refs = _scan_references(name, makefile_text, ci_texts, script_texts)
        is_active = any(refs.values())
        status = "active" if is_active else "dormant"

        if is_active:
            active_count += 1
        else:
            dormant_count += 1

        tools.append(
            {
                "name": name,
                "lines": line_count,
                "status": status,
                "refs": refs,
            }
        )

    return {
        "schema": "tool-usage-audit/v1",
        "total_tools": len(tools),
        "active": active_count,
        "dormant": dormant_count,
        "dormant_tools": [t["name"] for t in tools if t["status"] == "dormant"],
        "tools": tools,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    try:
        result = audit_tools(args.root)
    except Exception as exc:
        result = {
            "schema": "tool-usage-audit/v1",
            "status": "error",
            "error": f"{type(exc).__name__}: {exc}",
        }
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            print(f"Tool Usage Audit failed: {result['error']}")
        return 2

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(
            f"Tool Usage Audit: {result['total_tools']} tools ({result['active']} active, {result['dormant']} dormant)"
        )
        print()
        print("Dormant tools (no Makefile/CI/script references):")
        for name in result.get("dormant_tools", []):
            print(f"  ⚠️  {name}")
        if not result.get("dormant_tools"):
            print("  (none — all tools have references)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
