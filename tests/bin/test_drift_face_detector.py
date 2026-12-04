#!/usr/bin/env python3
"""Unit tests for drift-face-detector.py + auto-pruner.py (BET-Y2Q4-SH-1).

Tests cover:
  - detector: 5 classes triggered correctly with fixtures
  - pruner: dry-run vs apply behavior for ephemeral (move) + runs (status flip)
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class DriftDetectorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        # create workspace-like layout
        (self.tmp / "docs/reports").mkdir(parents=True)
        (self.tmp / ".omo/_control/debt-dashboard").mkdir(parents=True)
        (self.tmp / "runtime/dashboard").mkdir(parents=True)
        (self.tmp / ".omo/state/heartbeats").mkdir(parents=True)
        (self.tmp / ".omo/_delivery/agent-workflows/runs").mkdir(parents=True)
        (self.tmp / ".omo/_delivery/agent-workflows/locks").mkdir(parents=True)

    def test_dashboard_stale(self):
        # 检测器读的是真看板 .omo/debt/dashboard/current.yaml (见 detect_dashboard
        # 的 docstring: 不再读 .omo/_control/debt-dashboard/ 那份 tracked 镜像)。
        (self.tmp / ".omo/debt/dashboard").mkdir(parents=True)
        (self.tmp / ".omo/debt/dashboard/current.yaml").write_text(
            "generated_at: '2026-01-01T00:00:00Z'\nfoo: bar\n"
        )
        det = _load("drift_face_detector", ROOT / "bin/ssot/drift-face-detector.py")
        det.WORKSPACE_ROOT = self.tmp
        findings = det.detect_dashboard()
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["id"], "DASHBOARD-STALE")
        self.assertGreater(findings[0]["age_hours"], 0)

    def test_dashboard_absent_is_not_a_finding(self):
        """真看板缺席 (干净检出) 不是 drift —— 检测器刻意跳过, 不报 DASHBOARD-MISSING。

        detect_dashboard() 的 docstring: 「真看板是 gitignored 的运行时产物 ——
        干净检出里不存在属正常, 不是 drift, 因此跳过而不是报 DASHBOARD-MISSING
        (旧行为会让每个干净检出都挂一条 high)」。本用例把该决策钉住。
        """
        det = _load("drift_face_detector", ROOT / "bin/ssot/drift-face-detector.py")
        det.WORKSPACE_ROOT = self.tmp
        self.assertEqual(det.detect_dashboard(), [])

    def test_ephemeral_detect(self):
        (self.tmp / "docs/reports/old-report.md").write_text(
            "---\ntype: ephemeral\nstatus: completed\n---\n# old\n"
        )
        (self.tmp / "docs/reports/active-report.md").write_text(
            "---\ntype: report\nstatus: active\n---\n# active\n"
        )
        (self.tmp / "docs/reports/done-no-type.md").write_text(
            "---\nstatus: completed\n---\n# done\n"
        )
        det = _load("drift_face_detector", ROOT / "bin/ssot/drift-face-detector.py")
        det.WORKSPACE_ROOT = self.tmp
        findings = det.detect_ephemeral()
        ids = [f["id"] for f in findings]
        self.assertIn("EPHEMERAL-old-report", ids)
        self.assertNotIn("EPHEMERAL-active-report", ids)
        self.assertNotIn("EPHEMERAL-done-no-type", ids)

    def test_runs_stale(self):
        run_file = self.tmp / ".omo/_delivery/agent-workflows/runs/old-run.yaml"
        run_file.write_text(
            "id: old-run\nstatus: active\ncreated_at: '2026-01-01T00:00:00Z'\nupdated_at: '2026-01-01T00:00:00Z'\n"
        )
        # fresh active run (not stale)
        (self.tmp / ".omo/_delivery/agent-workflows/runs/fresh-run.yaml").write_text(
            f"id: fresh-run\nstatus: active\ncreated_at: '{__import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat()}'\n"
        )
        det = _load("drift_face_detector", ROOT / "bin/ssot/drift-face-detector.py")
        det.WORKSPACE_ROOT = self.tmp
        findings = det.detect_runs()
        ids = [f["id"] for f in findings]
        self.assertIn("RUN-STALE-old-run", ids)
        self.assertNotIn("RUN-STALE-fresh-run", ids)

    def test_runs_nested_status_active_is_not_stale(self):
        """真实形状: 顶层 `status: ok` + `work_packet` 里嵌套 `status: active`。

        2026-12-05 实测 `.omo/_delivery/agent-workflows/runs/`: 290 个文件含子串
        `status: active`, 其中 **289 个顶层是 ok/blocked/failed**。检测器若改用子串
        判定就会把这些已关闭 run 误报成 RUN-STALE。
        """
        run_file = self.tmp / ".omo/_delivery/agent-workflows/runs/nested.yaml"
        run_file.write_text(
            "run_id: nested\n"
            "status: ok\n"
            "created_at: '2026-01-01T00:00:00Z'\n"
            "updated_at: '2026-01-02T00:00:00Z'\n"
            "closed_at: '2026-01-02T00:00:00Z'\n"
            "work_packet:\n"
            "  id: nested\n"
            "  status: active\n"
        )
        # 自证装置不是空转: 子串判据在这份 fixture 上确实为真
        self.assertIn("status: active", run_file.read_text())
        det = _load("drift_face_detector", ROOT / "bin/ssot/drift-face-detector.py")
        det.WORKSPACE_ROOT = self.tmp
        self.assertEqual(det.detect_runs(), [])

    def test_runs_top_level_status_is_authoritative(self):
        """顶层 `status` 是唯一权威 —— 不靠「顶层键恰好排在最前」的侥幸。

        旧实现 `^\\s*status:` 取**首个**匹配, 嵌套段落在先时就会读成嵌套值。
        本 fixture 把嵌套 `status: ok` 放在顶层 `status: active` 之前, 让「取首个
        匹配」与「只认顶层」两种读法结论相反 —— 用它钉住后者。
        """
        run_file = self.tmp / ".omo/_delivery/agent-workflows/runs/order.yaml"
        run_file.write_text(
            "run_id: order\n"
            "work_packet:\n"
            "  status: ok\n"
            "status: active\n"
            "created_at: '2026-01-01T00:00:00Z'\n"
            "updated_at: '2026-01-01T00:00:00Z'\n"
        )
        det = _load("drift_face_detector", ROOT / "bin/ssot/drift-face-detector.py")
        det.WORKSPACE_ROOT = self.tmp
        ids = [f["id"] for f in det.detect_runs()]
        self.assertIn("RUN-STALE-order", ids)

    def test_ritual_lapsed(self):
        from datetime import datetime, timezone
        # recent weekly
        hb = self.tmp / ".omo/state/heartbeats/weekly-review.json"
        hb.write_text(json.dumps({
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "ok": True,
        }))
        det = _load("drift_face_detector", ROOT / "bin/ssot/drift-face-detector.py")
        det.WORKSPACE_ROOT = self.tmp
        findings = det.detect_ritual()
        self.assertEqual(findings, [])


class AutoPrunerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        (self.tmp / "docs/reports").mkdir(parents=True)
        (self.tmp / ".omo/_delivery/agent-workflows/runs").mkdir(parents=True)
        (self.tmp / ".omo/_delivery/agent-workflows/locks").mkdir(parents=True)

    def test_ephemeral_dry_run(self):
        src = self.tmp / "docs/reports/old.md"
        src.write_text("---\ntype: ephemeral\nstatus: completed\n---\n# old\n")
        pr = _load("auto_pruner", ROOT / "bin/ssot/auto-pruner.py")
        pr.WORKSPACE_ROOT = self.tmp
        actions = pr.prune_ephemeral(dry_run=True)
        self.assertEqual(len(actions), 1)
        self.assertFalse(actions[0]["applied"])
        self.assertTrue(src.exists(), "dry-run should not move")

    def test_ephemeral_apply(self):
        src = self.tmp / "docs/reports/old.md"
        src.write_text("---\ntype: ephemeral\nstatus: completed\n---\n# old\n")
        pr = _load("auto_pruner", ROOT / "bin/ssot/auto-pruner.py")
        pr.WORKSPACE_ROOT = self.tmp
        actions = pr.prune_ephemeral(dry_run=False)
        self.assertEqual(len(actions), 1)
        self.assertTrue(actions[0]["applied"])
        self.assertFalse(src.exists(), "apply should move")
        self.assertTrue((self.tmp / "docs/reports/archive/old.md").exists())

    def test_runs_close(self):
        run = self.tmp / ".omo/_delivery/agent-workflows/runs/old.yaml"
        run.write_text(
            "id: old\nstatus: active\ncreated_at: '2026-01-01T00:00:00Z'\nupdated_at: '2026-01-01T00:00:00Z'\n"
        )
        pr = _load("auto_pruner", ROOT / "bin/ssot/auto-pruner.py")
        pr.WORKSPACE_ROOT = self.tmp
        actions = pr.prune_runs(dry_run=False)
        self.assertEqual(len(actions), 1)
        self.assertTrue(actions[0]["applied"])
        new_text = run.read_text()
        self.assertIn("status: closed", new_text)

    def test_runs_nested_status_active_is_not_closed(self):
        """已关闭 run 的嵌套 `status: active` 不得被当成 run 状态改写。

        这是 `--apply` 的静默损坏面: 旧实现用 `re.sub(r"^(\s*)status:\s*active", ...,
        count=1)` —— `count=1` 取的是**第一个**匹配, 而第一个匹配是嵌套那行
        (顶层 status 在文件第 3 行, 但它是 `status: ok`, 不匹配), 于是改的是
        `work_packet.status` 而不是 run 状态。本用例要求: 顶层非 active ⇒ 不动文件。
        """
        run = self.tmp / ".omo/_delivery/agent-workflows/runs/nested.yaml"
        original = (
            "run_id: nested\n"
            "status: ok\n"
            "created_at: '2026-01-01T00:00:00Z'\n"
            "updated_at: '2026-01-02T00:00:00Z'\n"
            "work_packet:\n"
            "  id: nested\n"
            "  status: active\n"
        )
        run.write_text(original)
        pr = _load("auto_pruner", ROOT / "bin/ssot/auto-pruner.py")
        pr.WORKSPACE_ROOT = self.tmp
        actions = pr.prune_runs(dry_run=False)
        self.assertEqual(actions, [])
        self.assertEqual(run.read_text(), original, "顶层非 active 的 run 必须逐字节不动")

    def test_active_report_not_archived(self):
        src = self.tmp / "docs/reports/active.md"
        src.write_text("---\ntype: ephemeral\nstatus: active\n---\n# active\n")
        pr = _load("auto_pruner", ROOT / "bin/ssot/auto-pruner.py")
        pr.WORKSPACE_ROOT = self.tmp
        actions = pr.prune_ephemeral(dry_run=False)
        self.assertEqual(len(actions), 0)
        self.assertTrue(src.exists())


if __name__ == "__main__":
    unittest.main()