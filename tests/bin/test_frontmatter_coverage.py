#!/usr/bin/env python3
"""Unit tests for frontmatter-coverage.py (BET-Y2Q4-SH-2).

Tests cover:
  - detector: 7 paths × 6 fields matrix output
  - patcher: idempotent (already-full fm no-op), safe defaults
  - skip paths: archive / node_modules / _delivery
"""

from __future__ import annotations

import importlib.util
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class FrontmatterCoverageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        # create path groups
        for p in ("docs", ".agents", ".omo/_knowledge/retros", ".omo/_knowledge/reports",
                  ".omo/_knowledge/decisions", ".omo/standards"):
            (self.tmp / p).mkdir(parents=True, exist_ok=True)
        (self.tmp / "projects").mkdir()

    def test_parse_fm_valid(self):
        text = "---\nfoo: bar\nbaz: 1\n---\n# body\n"
        m = _load("frontmatter_coverage", ROOT / "bin/ssot/frontmatter-coverage.py")
        fm, s, e = m._parse_fm(text)
        self.assertIsNotNone(fm)
        self.assertEqual(fm.get("foo"), "bar")
        self.assertEqual(fm.get("baz"), 1)

    def test_parse_fm_missing(self):
        text = "# no fm\n"
        m = _load("frontmatter_coverage", ROOT / "bin/ssot/frontmatter-coverage.py")
        fm, s, e = m._parse_fm(text)
        self.assertIsNone(fm)

    def test_walk_skip_archive(self):
        # /archive/ should be skipped
        (self.tmp / "docs/archive").mkdir(parents=True)
        (self.tmp / "docs/archive/old.md").write_text("---\nfoo: bar\n---\n")
        (self.tmp / "docs/active.md").write_text("---\nfoo: bar\n---\n")
        m = _load("frontmatter_coverage", ROOT / "bin/ssot/frontmatter-coverage.py")
        m.WORKSPACE_ROOT = self.tmp
        files = list(m._walk_dirs(["docs"]))
        paths = [str(f) for f in files]
        self.assertTrue(any("active.md" in p for p in paths))
        self.assertFalse(any("/archive/" in p for p in paths))

    def test_walk_skip_delivery(self):
        (self.tmp / "docs/.omo/_delivery").mkdir(parents=True)
        (self.tmp / "docs/.omo/_delivery/x.md").write_text("---\nfoo: bar\n---\n")
        (self.tmp / "docs/x.md").write_text("---\nfoo: bar\n---\n")
        m = _load("frontmatter_coverage", ROOT / "bin/ssot/frontmatter-coverage.py")
        m.WORKSPACE_ROOT = self.tmp
        files = list(m._walk_dirs(["docs"]))
        paths = [str(f) for f in files]
        self.assertFalse(any("_delivery" in p for p in paths))

    def test_apply_patch_no_fm(self):
        text = "# body\n"
        m = _load("frontmatter_coverage", ROOT / "bin/ssot/frontmatter-coverage.py")
        m.WORKSPACE_ROOT = self.tmp
        new_text, added = m._apply_patch_one(self.tmp / "x.md", None, 0, 0, text)
        self.assertIn("---", new_text)
        for f in ["schema", "status", "lifecycle", "owner", "last-reviewed", "type"]:
            self.assertIn(f, new_text)

    def test_apply_patch_partial_fm(self):
        text = "---\nfoo: bar\n---\n# body\n"
        m = _load("frontmatter_coverage", ROOT / "bin/ssot/frontmatter-coverage.py")
        m.WORKSPACE_ROOT = self.tmp
        fm, s, e = m._parse_fm(text)
        new_text, added = m._apply_patch_one(self.tmp / "x.md", fm, s, e, text)
        self.assertIn("foo: bar", new_text)
        for f in ["schema", "status", "lifecycle", "owner", "last-reviewed", "type"]:
            self.assertIn(f, new_text)
        self.assertIn("# body", new_text)

    def test_apply_patch_already_full(self):
        text = (
            "---\nschema: x\nstatus: a\nlifecycle: h\nowner: o\n"
            "last-reviewed: 2026-01-01\ntype: t\nfoo: bar\n---\n# body\n"
        )
        m = _load("frontmatter_coverage", ROOT / "bin/ssot/frontmatter-coverage.py")
        m.WORKSPACE_ROOT = self.tmp
        fm, s, e = m._parse_fm(text)
        new_text, added = m._apply_patch_one(self.tmp / "x.md", fm, s, e, text)
        # all 6 fields already there; added should be empty
        self.assertEqual(added, [])
        # foo still preserved
        self.assertIn("foo: bar", new_text)
        # last-reviewed bumped to the current UTC date, yaml may quote
        today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        self.assertIn(today_utc, new_text)

    def test_coverage_one_basic(self):
        # write 3 files with various FM states
        (self.tmp / "docs/a.md").write_text("---\nfoo: bar\n---\n# a\n")
        (self.tmp / "docs/b.md").write_text("# b\n")  # no fm
        (self.tmp / "docs/c.md").write_text(
            "---\nschema: x\nstatus: a\nlifecycle: h\nowner: o\n"
            "last-reviewed: 2026-01-01\ntype: t\n---\n# c\n"
        )
        m = _load("frontmatter_coverage", ROOT / "bin/ssot/frontmatter-coverage.py")
        m.WORKSPACE_ROOT = self.tmp
        result = m._coverage_one("docs", m._walk_dirs(["docs"]))
        # 3 files total; 2 with fm; c has all fields → 2/2 for each field
        self.assertEqual(result["total_files"], 3)
        self.assertEqual(result["files_with_no_fm"], 1)
        self.assertEqual(result["matrix"]["schema"]["total"], 2)
        self.assertEqual(result["matrix"]["schema"]["present"], 1)

    def _coverage_module(self):
        m = _load("frontmatter_coverage_apply", ROOT / "bin/ssot/frontmatter-coverage.py")
        m.WORKSPACE_ROOT = self.tmp
        m.PATH_GROUPS = [("docs", ["docs"])]
        return m

    def _write_ledger(self, text: str):
        ledger = self.tmp / "docs/plans/3y-bet-ledger.yaml"
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_text(text, encoding="utf-8")
        return ledger

    def test_apply_refuses_accepted_spec_before_writing_mixed_batch(self):
        accepted = self.tmp / "docs/superpowers/specs/accepted.md"
        accepted.parent.mkdir(parents=True)
        accepted_bytes = b"---\ntitle: accepted\n---\n# Contract\n"
        accepted.write_bytes(accepted_bytes)
        unbound = self.tmp / "docs/unbound.md"
        unbound_bytes = b"---\ntitle: unbound\n---\n# Ordinary doc\n"
        unbound.write_bytes(unbound_bytes)
        self._write_ledger(
            "bets:\n- id: BET-TEST\n  accepted_specifications:\n"
            "  - spec_ref: repo://docs/superpowers/specs/accepted.md\n"
        )
        m = self._coverage_module()
        original_argv = sys.argv
        sys.argv = ["frontmatter-coverage.py", "--class", "docs", "--apply", "--json"]
        output = io.StringIO()
        try:
            with contextlib.redirect_stdout(output):
                code = m.main()
        finally:
            sys.argv = original_argv
        report = json.loads(output.getvalue())
        self.assertNotEqual(code, 0)
        self.assertTrue(report["apply_refused"])
        self.assertEqual(report["patched_files_count"], 0)
        self.assertEqual(report["protected_files"][0]["path"], "docs/superpowers/specs/accepted.md")
        self.assertEqual(accepted.read_bytes(), accepted_bytes)
        self.assertEqual(unbound.read_bytes(), unbound_bytes)

    def test_apply_fails_closed_on_malformed_ledger_without_writes(self):
        candidate = self.tmp / "docs/candidate.md"
        original = b"---\ntitle: candidate\n---\n# Body\n"
        candidate.write_bytes(original)
        self._write_ledger("bets: [unterminated\n")
        m = self._coverage_module()
        result = m.apply_patches(m.coverage_all())
        self.assertTrue(result["refused"])
        self.assertTrue(result["errors"])
        self.assertEqual(result["patched_files"], [])
        self.assertEqual(candidate.read_bytes(), original)

    def test_apply_fails_closed_when_ledger_is_missing(self):
        candidate = self.tmp / "docs/candidate.md"
        original = b"---\ntitle: candidate\n---\n# Body\n"
        candidate.write_bytes(original)
        m = self._coverage_module()
        result = m.apply_patches(m.coverage_all())
        self.assertTrue(result["refused"])
        self.assertTrue(result["errors"])
        self.assertEqual(result["patched_files"], [])
        self.assertEqual(candidate.read_bytes(), original)

    def test_apply_fails_closed_on_invalid_binding_without_writes(self):
        candidate = self.tmp / "docs/candidate.md"
        original = b"---\ntitle: candidate\n---\n# Body\n"
        candidate.write_bytes(original)
        self._write_ledger("bets:\n- id: BET-TEST\n  accepted_specifications: null\n")
        m = self._coverage_module()
        result = m.apply_patches(m.coverage_all())
        self.assertTrue(result["refused"])
        self.assertTrue(result["errors"])
        self.assertEqual(result["patched_files"], [])
        self.assertEqual(candidate.read_bytes(), original)

    def test_apply_fails_closed_on_unsafe_or_missing_spec_paths(self):
        outside = self.tmp / "outside-spec.md"
        outside.write_text("# Outside\n", encoding="utf-8")
        cases = {
            "traversal": "repo://../outside-spec.md",
            "absolute": f"repo://{outside}",
            "missing": "repo://docs/specs/missing.md",
            "symlink-outside": "repo://docs/specs/external.md",
        }
        for name, spec_ref in cases.items():
            with self.subTest(spec_ref=name):
                root = self.tmp / name
                (root / "docs").mkdir(parents=True)
                candidate = root / "docs/candidate.md"
                original = b"---\ntitle: candidate\n---\n# Body\n"
                candidate.write_bytes(original)
                if name == "symlink-outside":
                    specs = root / "docs/specs"
                    specs.mkdir()
                    (specs / "external.md").symlink_to(outside)
                ledger = root / "docs/plans/3y-bet-ledger.yaml"
                ledger.parent.mkdir(parents=True)
                ledger.write_text(
                    "bets:\n- id: BET-TEST\n  accepted_specifications:\n"
                    f"  - spec_ref: {spec_ref}\n",
                    encoding="utf-8",
                )
                m = _load(f"frontmatter_coverage_{name}", ROOT / "bin/ssot/frontmatter-coverage.py")
                m.WORKSPACE_ROOT = root
                m.PATH_GROUPS = [("docs", ["docs"])]
                result = m.apply_patches(m.coverage_all())
                self.assertTrue(result["refused"])
                self.assertTrue(result["errors"])
                self.assertEqual(result["patched_files"], [])
                self.assertEqual(candidate.read_bytes(), original)

    def test_dry_run_does_not_write_bound_or_unbound_files(self):
        accepted = self.tmp / "docs/specs/accepted.md"
        accepted.parent.mkdir(parents=True)
        accepted.write_bytes(b"---\ntitle: accepted\n---\n# Contract\n")
        unbound = self.tmp / "docs/unbound.md"
        unbound.write_bytes(b"---\ntitle: unbound\n---\n# Ordinary doc\n")
        self._write_ledger(
            "bets:\n- id: BET-TEST\n  accepted_specifications:\n"
            "  - spec_ref: repo://docs/specs/accepted.md\n"
        )
        m = self._coverage_module()
        original_argv = sys.argv
        sys.argv = ["frontmatter-coverage.py", "--class", "docs", "--json"]
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                code = m.main()
        finally:
            sys.argv = original_argv
        # Coverage gate correctly reports incomplete metadata while remaining read-only.
        self.assertEqual(code, 2)
        self.assertEqual(accepted.read_bytes(), b"---\ntitle: accepted\n---\n# Contract\n")
        self.assertEqual(unbound.read_bytes(), b"---\ntitle: unbound\n---\n# Ordinary doc\n")

    def test_apply_keeps_patching_unbound_files(self):
        candidate = self.tmp / "docs/candidate.md"
        candidate.write_text("---\ntitle: candidate\n---\n# Body\n", encoding="utf-8")
        self._write_ledger("bets: []\n")
        m = self._coverage_module()
        result = m.apply_patches(m.coverage_all())
        self.assertFalse(result.get("refused", False))
        self.assertEqual(result["errors"], [])
        self.assertEqual([item["path"] for item in result["patched_files"]], ["docs/candidate.md"])
        patched = candidate.read_text(encoding="utf-8")
        self.assertIn("schema:", patched)
        self.assertIn("last-reviewed:", patched)

    def test_apply_cli_returns_zero_after_successful_patch(self):
        candidate = self.tmp / "docs/candidate.md"
        candidate.write_text("---\ntitle: candidate\n---\n# Body\n", encoding="utf-8")
        self._write_ledger("bets: []\n")
        m = self._coverage_module()
        original_argv = sys.argv
        sys.argv = ["frontmatter-coverage.py", "--class", "docs", "--apply", "--json"]
        output = io.StringIO()
        try:
            with contextlib.redirect_stdout(output):
                code = m.main()
        finally:
            sys.argv = original_argv
        report = json.loads(output.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(report["totals"]["below_50pct_count"], 0)
        self.assertEqual(report["patched_files_count"], 1)
        self.assertIn("schema:", candidate.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
