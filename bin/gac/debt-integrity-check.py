#!/usr/bin/env python3
"""GaC #37 — Debt Items Integrity Check.

Bidirectional integrity between debt.yaml's seed_items and the items dir:

  forward  seed_items → disk     (a registered item must exist)
  reverse  items dir → seed_items (an existing item must be registered)

The reverse direction is load-bearing: an item file that is never seeded is
invisible to `load_debt_ledger` — it drops out of the dashboard, the metrics,
the review queue and the action packet silently. 2026-11-09 实测: 21 files
were orphaned this way, including 7 `identified` (high/medium) and 1
`in_progress` — i.e. live debt with overdue reviews and zero visibility.

Exit 1 if either direction fails.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import yaml

WORKSPACE = Path(__file__).resolve().parents[2]

try:
    _LIB = Path(__file__).resolve().parents[1] / "lib"
    if str(_LIB) not in sys.path:
        sys.path.insert(0, str(_LIB))
    from repo_root import state_root  # noqa: E402
except Exception:  # pragma: no cover
    state_root = None

# debt registry (seed_items) 是已提交真源 (code_root)。
# `.omo/debt/**` 是运行态 (state_root, 由 omo-debt CLI 写; write-owner 保护) ——
# 运行态根在**调用时**解析, 不做成模块级常量 (import 时冻结, 见 ADR-0456 B1)。
DEBT_REGISTRY = WORKSPACE / ".omo" / "_truth" / "registry" / "debt.yaml"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Observe registered debt item integrity")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv if argv is not None else [])
    explicit = bool(os.environ.get("OMOSTATION_STATE_ROOT") or os.environ.get("OMOSTATION_HOME"))
    report: dict[str, object] = {
        "ok": True, "measured": True, "registered_count": 0,
        "missing": [], "orphans": [], "findings": [],
    }

    def finish(rc: int, messages: list[str]) -> int:
        report["ok"] = rc == 0
        if args.json:
            print(json.dumps(report, ensure_ascii=False))
        else:
            for message in messages:
                print(message)
        return rc

    if state_root is None and explicit:
        report["findings"] = ["state_root_resolver_unavailable"]
        return finish(1, ["[DEBT-INTEGRITY] ❌ Configured state root resolver unavailable"])
    try:
        live = (state_root() if state_root is not None else WORKSPACE).resolve()
    except (OSError, RuntimeError, ValueError):
        report["findings"] = ["state_root_unavailable"]
        return finish(1, ["[DEBT-INTEGRITY] ❌ Configured state root unavailable"])

    if not DEBT_REGISTRY.is_file():
        report["findings"] = ["registry_missing"]
        return finish(1, [f"[DEBT-INTEGRITY] ⚠️  Debt registry not found at {DEBT_REGISTRY}"])
    try:
        registry = yaml.safe_load(DEBT_REGISTRY.read_text())
    except (OSError, ValueError, yaml.YAMLError):
        report["findings"] = ["registry_unreadable"]
        return finish(1, ["[DEBT-INTEGRITY] ❌ Debt registry unreadable"])
    seed_items = registry.get("seed_items", []) if isinstance(registry, dict) else []
    if not isinstance(seed_items, list) or not seed_items:
        report["findings"] = ["empty_seed_items"]
        return finish(1, ["[DEBT-INTEGRITY] ❌ No seed_items in debt registry — debt system is empty"])
    report["registered_count"] = len(seed_items)
    if not all(isinstance(ref, str) and ref for ref in seed_items):
        report["findings"] = ["invalid_seed_items"]
        return finish(1, ["[DEBT-INTEGRITY] ❌ Invalid seed_items in debt registry"])

    # Only the undeclared legacy code-root fallback can be structurally unmeasured.
    # An explicitly configured root with missing entries is a measured failure,
    # even when the declared root happens to be the same checkout.
    try:
        items_dir = (live / str(registry.get("items_dir") or ".omo/debt/items")).resolve()
    except (OSError, RuntimeError, ValueError):
        report["findings"] = ["invalid_items_dir"]
        return finish(1, ["[DEBT-INTEGRITY] ❌ Item directory unavailable"])
    if items_dir == live or not items_dir.is_relative_to(live):
        report["findings"] = ["invalid_items_dir"]
        return finish(1, ["[DEBT-INTEGRITY] ❌ Item directory outside configured debt state root"])
    if not explicit and live == WORKSPACE.resolve() and not items_dir.is_dir():
        report["measured"] = False
        report["reason"] = "missing_input"
        return finish(0, ["[DEBT-INTEGRITY] SKIP — 无外部 state_root, debt items (运行态) 不在代码仓。"])

    missing = []
    for ref in seed_items:
        try:
            item_path = (live / ref).resolve()
            if Path(ref).is_absolute() or not item_path.is_relative_to(items_dir) or not item_path.is_file():
                missing.append(ref)
        except (OSError, RuntimeError, ValueError):
            missing.append(ref)
    # Reverse direction: every YAML queue entry must be registered.
    # The relative identity is retained even if a symlink target is invalid.
    orphans = []
    if items_dir.is_dir():
        seeded = set(seed_items)
        try:
            orphans = sorted(p.relative_to(live).as_posix() for p in items_dir.iterdir()
                             if p.suffix == ".yaml" and p.relative_to(live).as_posix() not in seeded)
        except OSError:
            report["findings"] = ["items_directory_unreadable"]
            return finish(1, ["[DEBT-INTEGRITY] ❌ Debt item directory unreadable"])
    report["missing"] = missing
    report["orphans"] = orphans
    messages = []
    if missing:
        messages.append("[DEBT-INTEGRITY] ❌ Missing debt item files (registered but absent):")
        messages.extend(f"  - {ref}" for ref in missing)
    if orphans:
        messages.append("[DEBT-INTEGRITY] ❌ Orphan debt item files (present but not registered "
                        "in seed_items — invisible to the ledger):")
        messages.extend(f"  - {ref}" for ref in orphans)
    if missing or orphans:
        report["findings"] = (["registered_but_absent"] if missing else []) + (["not_registered"] if orphans else [])
        return finish(1, messages)
    return finish(0, [f"[DEBT-INTEGRITY] ✅ All {len(seed_items)} seed items exist on disk and "
                      "every items/*.yaml is registered"])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
