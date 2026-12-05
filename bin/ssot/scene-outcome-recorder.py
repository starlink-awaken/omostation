#!/usr/bin/env python3
"""Scene Outcome Recorder — 结果面人类裁决记录 (四面一脊 ④).

Records human adjudication after a scene/journey reaches terminal state.
Supports accepted/rejected/revised outcomes with revision notes.
Feeds back into scene-reflection for feedforward learning.

Usage:
  python3 bin/ssot/scene-outcome-recorder.py record --scene-card <path> --run-id <id> --adjudication accepted
  python3 bin/ssot/scene-outcome-recorder.py list --scene-id <id> --limit 10
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from _shared import ROOT, append_jsonl, load_yaml, read_jsonl, utc_now

OUTCOME_SCHEMA = "scene-outcome/v1"
OUTCOME_LOG = ROOT / ".omo" / "_knowledge" / "workflow-mesh" / "scene-outcomes.jsonl"
VALID_ADJUDICATIONS = {"accepted", "rejected", "revised"}
VALUE_EVIDENCE_LOG = ROOT / ".omo" / "_delivery" / "ingress" / "value-evidence.jsonl"
VERDICT_MAP = {"accepted": "accept", "revised": "edit", "rejected": "reject"}


def _warn_write_failure(bridge: str, exc: BaseException) -> None:
    """Announce a swallowed write failure (BET-Y2Q4-SH-5.2).

    The bridges stay non-blocking — an episode is never worth failing a
    closeout for — but "we tried to write and did not" must not look identical to
    "nothing to write".  Absent-kernel paths are deliberately quiet; this fires
    only where a write was attempted.
    """
    print(f"  [WARN] {bridge} wrote nothing: {type(exc).__name__}: {exc}", file=sys.stderr)


def _canonical_principal_id(raw: str | None) -> str:
    """Normalize an OMO_PRINCIPAL_ID to the canonical ``principal:<id>`` form.

    Sovereignty enforces a strict ``principal:`` prefix on principal
    references (see ``projects/omo/src/omo/sovereignty/roles.py
    _ID_PREFIXES['principal']``).  Event-ledger rows emitted without
    that prefix are invisible to
    ``PersonalEpisodeService.observe_principal``, which filters
    ``principal_id == principal_id`` exactly.  SH-5.1 fixes the silent
    filter mismatch at the recorder boundary; SH-6 may audit the
    broader OMO_PRINCIPAL_ID usage across all call sites.
    """
    value = str(raw or "").strip()
    if not value:
        return ""
    if ":" in value:
        # Already prefixed (e.g., ``principal:x``, ``role:y``) — trust it.
        return value
    return f"principal:{value}"


# W2-05 personal episode kernel scene (must match omo.personal_episode).
PERSONAL_SIGNAL_SCENE_ID = "personal-followup-dogfood"
# Episode revision receipt closed vocabulary (omo.personal_episode_helpers).
EPISODE_CHANGED_FIELDS = ("title", "context", "deadline", "next_action")


def _load_scene_card(path: Path) -> dict[str, Any]:
    body = load_yaml(path)
    if not body:
        raise ValueError(f"scene card must be an object: {path}")
    return body


def record_outcome(
    scene_card_path: Path,
    run_id: str,
    adjudication: str,
    *,
    actor: str = "operator",
    notes: str = "",
    revision_diff: str = "",
    review_seconds: int | None = None,
    saved_seconds: int | None = None,
    episode_changed_fields: list[str] | None = None,
) -> dict[str, Any]:
    """Record one human adjudication outcome."""
    if adjudication not in VALID_ADJUDICATIONS:
        raise ValueError(f"adjudication must be one of {VALID_ADJUDICATIONS}")

    card = _load_scene_card(scene_card_path)
    scene_id = card.get("scene_id", "unknown")
    ts = utc_now()

    entry = {
        "ts": ts,
        "schema": OUTCOME_SCHEMA,
        "scene_id": scene_id,
        "run_id": run_id,
        "adjudication": adjudication,
        "actor": actor,
        "notes": notes[:500],
        "revision_diff": revision_diff[:500],
        "digest": f"sha256:{hashlib.sha256(f'{scene_id}:{run_id}:{adjudication}:{ts}'.encode()).hexdigest()[:16]}",
    }

    append_jsonl(OUTCOME_LOG, entry)

    # T-B2: outcome → MOS decision_outcome bridge (控制论反馈闭环).
    # 结果写入 MOS 因果模型, Trust Policy 读取后可校准能力评估.
    mos_outcome_id = _write_mos_decision_outcome(entry)
    entry["mos_outcome_id"] = mos_outcome_id

    # X3 价值证据桥: adjudication → value-evidence/v1 (裁决词汇 1:1 映射).
    # estimated_time_saved 以场景自主执行时长为估计值 (真实工作时长, 非合成).
    _write_value_evidence(entry, review_seconds=review_seconds, saved_seconds=saved_seconds)
    entry["value_evidence"] = True

    # North Star 信任链: adjudication → Outcome.Human.v1 → event-ledger.
    # North Star meter 只信任 broker-verified human outcomes.
    _write_event_ledger_outcome(entry, review_seconds=review_seconds, saved_seconds=saved_seconds)
    entry["north_star_bridge"] = True

    # W2-05 集成: scene outcome → PersonalEpisodeService (readiness gate 反馈).
    # personal-followup-dogfood 场景的裁决进入 episode 内核, 供授权机制消费.
    episode_id = _write_personal_episode_outcome(
        entry,
        review_seconds=review_seconds,
        saved_seconds=saved_seconds,
        episode_changed_fields=episode_changed_fields,
    )
    if episode_id is not None:
        entry["personal_episode_id"] = episode_id
        entry["personal_episode_bridge"] = True

    entry["status"] = "recorded"
    return entry


def _write_event_ledger_outcome(entry: dict[str, Any], *, review_seconds: int | None = None,
                                saved_seconds: int | None = None) -> None:
    """Bridge scene outcome → Episode.Decision.v1 + Outcome.Human.v1 in event-ledger.

    BET-Y2Q4-SH-5: emit a paired Decision + Outcome event so
    PersonalEpisodeService.observe_principal can count it as a qualifying
    episode.  Each scene outcome becomes its own episode (decision = scene
    adjudication, outcome = the human verdict).

    Failures are silent — the trust loop never blocks outcome recording.
    """
    try:
        import os as _os
        import uuid as _uuid

        omo_src = str(ROOT / "projects" / "omo" / "src")
        if omo_src not in sys.path:
            sys.path.insert(0, omo_src)
        from omo.event_ledger.surface import EventLedgerSurface

        principal_id = _canonical_principal_id(_os.environ.get("OMO_PRINCIPAL_ID", "xiamingxing"))
        scene_id = str(entry.get("scene_id", ""))
        run_id = str(entry.get("run_id", ""))
        verdict = VERDICT_MAP.get(entry.get("adjudication", ""), "reject")
        episode_id = f"episode-{_uuid.uuid5(_uuid.NAMESPACE_DNS, f'{scene_id}:{run_id}')}"
        # PersonalEpisodeService.observe_principal filters on
        # ``producer == PERSONAL_EPISODE_PRODUCER`` ("omo-personal-episode")
        # so episode-scoped events must carry that producer to be counted.
        episode_producer = "omo-personal-episode"

        surface = EventLedgerSurface()
        # Step 1: Episode.Decision.v1 — the principal accepted/rejected the scene.
        surface.append(
            event_type="Episode.Decision.v1",
            producer=episode_producer,
            principal_id=principal_id,
            space_id="personal",
            episode_id=episode_id,
            correlation_id=run_id,
            idempotency_key=f"decision:{scene_id}:{run_id}",
            payload={
                "scene_id": scene_id,
                "run_id": run_id,
                "decision": "closeout",
                "verdict": verdict,
                "source": "scene-outcome-bridge",
            },
        )
        # Step 2: Outcome.Human.v1 — the actual human verdict.
        surface.append(
            event_type="Outcome.Human.v1",
            producer=episode_producer,
            principal_id=principal_id,
            space_id="personal",
            episode_id=episode_id,
            correlation_id=run_id,
            idempotency_key=f"outcome:{scene_id}:{run_id}",
            payload={
                "verdict": verdict,
                "scene_id": scene_id,
                "run_id": run_id,
                "review_duration_seconds": review_seconds,
                "estimated_time_saved_seconds": saved_seconds,
                "source": "scene-outcome-bridge",
            },
        )
        surface.close()
    except Exception as exc:
        _warn_write_failure("event-ledger", exc)  # non-blocking, but never silent


def _write_personal_episode_outcome(entry: dict[str, Any], *, review_seconds: int | None = None,
                                    saved_seconds: int | None = None,
                                    episode_changed_fields: list[str] | None = None) -> str | None:
    """Bridge scene outcome → PersonalEpisodeService (W2-05 readiness gate).

    Only the personal-signal-driven scene participates.  The latest episode
    (chronological) whose start payload carries the personal scene id and
    which has a recorded never-send candidate (Evidence.LocalDraft.v1)
    receives the mapped verdict; replay with the same feedback id is
    idempotent inside the kernel.  ``episode_changed_fields`` carries the
    kernel's closed-vocabulary receipt for edit verdicts.  Any failure is a
    silent no-op so the trust loop never blocks outcome recording.
    """
    if entry.get("scene_id") != PERSONAL_SIGNAL_SCENE_ID:
        return None
    try:
        import os as _os

        omo_src = str(ROOT / "projects" / "omo" / "src")
        if omo_src not in sys.path:
            sys.path.insert(0, omo_src)
        from omo.event_ledger.broker import LedgerBroker
        from omo.event_ledger.surface import _resolve_db_path
        from omo.personal_episode import (
            EVT_EVIDENCE_LOCAL_DRAFT,
            EVT_EPISODE_DECISION,
            PersonalEpisodeService,
        )

        verdict = VERDICT_MAP.get(entry.get("adjudication", ""))
        if verdict is None:
            return None
        fields = [f for f in (episode_changed_fields or []) if f in EPISODE_CHANGED_FIELDS]
        if verdict == "edit" and (not entry.get("revision_diff") or not fields):
            return None  # edit verdict requires a revision receipt the kernel accepts

        principal_id = _canonical_principal_id(_os.environ.get("OMO_PRINCIPAL_ID", "xiamingxing"))
        feedback_id = f"scene:{entry.get('scene_id')}:{entry.get('run_id')}"
        broker = LedgerBroker.connect(str(_resolve_db_path()))
        try:
            starts = [
                row
                for row in broker.read(event_type=EVT_EPISODE_DECISION)
                if json.loads(row.get("payload_json") or "{}").get("scene_id") == PERSONAL_SIGNAL_SCENE_ID
                and row.get("principal_id") == principal_id
            ]
            episode_id = None
            for row in reversed(starts):
                candidate = str(row["episode_id"])
                if broker.read(episode_id=candidate, event_type=EVT_EVIDENCE_LOCAL_DRAFT):
                    episode_id = candidate
                    break
        finally:
            broker.close()
        if episode_id is None:
            return None

        service = PersonalEpisodeService.open(str(_resolve_db_path()))
        context = service.reload_execution_context(episode_id, principal_id)
        service.record_outcome(
            context,
            verdict,
            feedback_id=feedback_id,
            review_duration_seconds=float(review_seconds) if review_seconds else None,
            estimated_time_saved_seconds=float(saved_seconds) if saved_seconds else None,
            revision_digest=f"sha256:{hashlib.sha256(entry['revision_diff'].encode()).hexdigest()}" if verdict == "edit" else None,
            changed_fields=fields if verdict == "edit" else None,
        )
        return episode_id
    except Exception:
        return None  # episode kernel not configured / episode not actionable — non-blocking


def _scene_run_duration_seconds(scene_id: str, run_id: str) -> int:
    """Read execution duration from calibration DB (real measured seconds)."""
    try:
        import sqlite3

        _here = str(Path(__file__).resolve().parent)
        if _here not in sys.path:
            sys.path.insert(0, _here)
        from _shared import scene_metrics_db_path
        db = scene_metrics_db_path(ROOT)
        if not db.exists():
            return 0
        conn = sqlite3.connect(str(db))
        try:
            row = conn.execute(
                "SELECT duration_ms FROM scene_execution WHERE scene_id=? AND run_id=? ORDER BY created_at DESC LIMIT 1",
                (scene_id, run_id),
            ).fetchone()
            return int(row[0] // 1000) if row and row[0] else 0
        finally:
            conn.close()
    except Exception:
        return 0


def _write_value_evidence(entry: dict[str, Any], *, review_seconds: int | None = None,
                          saved_seconds: int | None = None) -> None:
    """Bridge scene outcome to value-evidence/v1 (X3 data source).

    verdict: accepted→accept / revised→edit / rejected→reject (1:1).
    estimated_time_saved_seconds = scene autonomous work duration (from
    calibration DB) unless explicitly provided; review_duration_seconds
    is human-provided (0 = unknown).

    The JSONL record is legacy operational telemetry only. Personal-value
    qualification is owned exclusively by the OMO Event Ledger.
    """
    try:
        import os

        scene_id = str(entry.get("scene_id", "unknown"))
        run_id = str(entry.get("run_id", ""))
        duration_s = _scene_run_duration_seconds(scene_id, run_id)
        review_s = int(review_seconds or 0)
        saved_s = int(saved_seconds if saved_seconds is not None else duration_s)
        adjudication = entry.get("adjudication", "")
        evidence = {
            "schema": "value-evidence/v1",
            "timestamp": entry.get("ts", ""),
            "principal_id": _canonical_principal_id(os.environ.get("OMO_PRINCIPAL_ID", "xiamingxing")),
            "scene_id": scene_id,
            "run_id": run_id,
            "review_duration_seconds": review_s,
            "estimated_time_saved_seconds": saved_s,
            "verdict": VERDICT_MAP.get(adjudication, "reject"),
            "net_saved_seconds": max(0, saved_s - review_s),
            "qualifying": saved_s > review_s
            and adjudication in ("accepted", "revised"),
            "source": "scene-outcome-bridge",
        }
        VALUE_EVIDENCE_LOG.parent.mkdir(parents=True, exist_ok=True)
        append_jsonl(VALUE_EVIDENCE_LOG, evidence)

    except Exception as exc:
        # X3 wiring must not break the trust loop, but a failed write is reported.
        _warn_write_failure("value-evidence", exc)


def _write_mos_decision_outcome(entry: dict[str, Any]) -> str | None:
    """Write outcome to MOS decision_outcome (复用 omo_belief.MOSBeliefManager)."""
    try:
        import sys

        omo_src = str(ROOT / "projects" / "omo" / "src")
        if omo_src not in sys.path:
            sys.path.insert(0, omo_src)
        from omo.omo_belief import MOSBeliefManager

        # 运行态面: 不显式传 root —— 由 MOSBeliefManager 跟随 state_root() (ADR-0456),
        # 未声明 profile 时与 ROOT 逐字节相同, 声明后落 state 根, 不写进检出。
        manager = MOSBeliefManager()
        do_id = manager.record_decision_outcome(
            decision_type=f"scene:{entry.get('scene_id', 'unknown')}",
            input_summary=f"run_id={entry.get('run_id', '')}",
            expected_outcome="scene execution to terminal",
            actual_outcome=f"adjudication={entry.get('adjudication', '')}",
            delta=entry.get("notes", "")[:200],
            source_run_id=entry.get("run_id", ""),
        )
        # Trust 校准链: outcome → capability_calibration (控制论反馈闭环)
        adjudication = entry.get("adjudication", "")
        success_rate = 1.0 if adjudication == "accepted" else 0.0 if adjudication == "rejected" else 0.5
        manager.record_capability_calibration(
            capability_ref=f"scene:{entry.get('scene_id', 'unknown')}",
            success_rate=success_rate,
            sample_size=1,
            last_run_id=entry.get("run_id", ""),
        )
        return do_id
    except Exception:
        return None  # MOS not configured, non-blocking


def list_outcomes(scene_id: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
    """List recent outcomes, optionally filtered by scene_id."""
    entries = read_jsonl(OUTCOME_LOG)
    if scene_id is not None:
        entries = [e for e in entries if e.get("scene_id") == scene_id]
    return entries[-limit:]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)

    sub = parser.add_subparsers(dest="command")

    rec_parser = sub.add_parser("record", help="record one outcome")
    rec_parser.add_argument("--scene-card", type=Path, required=True)
    rec_parser.add_argument("--run-id", required=True)
    rec_parser.add_argument("--adjudication", required=True, choices=sorted(VALID_ADJUDICATIONS))
    rec_parser.add_argument("--actor", default="operator")
    rec_parser.add_argument("--notes", default="")
    rec_parser.add_argument("--revision-diff", default="")
    rec_parser.add_argument("--review-seconds", type=int, default=None,
                            help="human review duration (X3 evidence; default: DB duration or 0)")
    rec_parser.add_argument("--saved-seconds", type=int, default=None,
                            help="estimated time saved (X3 evidence; default: scene work duration)")
    rec_parser.add_argument("--episode-fields", default="",
                            help=f"comma-separated episode fields changed on revised "
                                 f"(W2-05 receipt; one of {','.join(EPISODE_CHANGED_FIELDS)})")

    list_parser = sub.add_parser("list", help="list recent outcomes")
    list_parser.add_argument("--scene-id", default=None)
    list_parser.add_argument("--limit", type=int, default=20)

    args = parser.parse_args(argv)
    command = args.command or "list"

    if command == "record":
        result = record_outcome(
            args.scene_card,
            args.run_id,
            args.adjudication,
            actor=args.actor,
            notes=args.notes,
            revision_diff=args.revision_diff,
            review_seconds=args.review_seconds,
            saved_seconds=args.saved_seconds,
            episode_changed_fields=[f.strip() for f in args.episode_fields.split(",") if f.strip()] or None,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    if command == "list":
        entries = list_outcomes(scene_id=args.scene_id, limit=args.limit)
        if not entries:
            print("No outcomes recorded yet.")
            return 0
        print(f"Recent outcomes ({len(entries)} entries):")
        for e in entries:
            print(f"  {e['ts'][:19]}  {e.get('scene_id', '?'):25s}  {e['adjudication']:10s}  by={e['actor']}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
