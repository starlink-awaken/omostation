---
schema_version: superpowers-spec/v1
bet_id: BET-Y1Q4-T16-02
status: accepted
version: 1.0.0
decision_ref: decision://accepted/BET-Y1Q4-T16-02
created: '2026-09-14'
owner: governance-team
implementation_authorized: true
---

# A4 remote-hygiene cron registry parity recovery

## Problem

PR #3752 added the installed hourly `fix-remotes.py` hygiene job to
`crontab.new`, but did not register it in `.omo/cron/registry.yaml`. PR #3754
corrected the script name in `crontab.new` and left the registry omission
unchanged. As a result `scheduler-compile.py --check` reports one unaccepted
orphan and A4 remains red even though the installed job is intentional.

The current Ledger also has one pre-existing lint error: `BET-Y1Q4-T7-07`
uses undeclared track `T7-COOPERATION`. Its predecessor and semantic track are
`T7-SCENE`; leaving this error blocks honest Ledger verification for this
recovery.

## Scope

- Register the existing hourly remote-hygiene cron job as an active crontab
  job with owner, SFOP slot, reality, and reconciliation provenance.
- Correct only the invalid T7-07 track value to the existing `T7-SCENE` track.
- Add the bounded child BET and honest completion evidence.
- Record the one-time unbound bootstrap waiver and retrospective.

## Non-goals

- Do not change the schedule, command, installed crontab, or runtime behavior.
- Do not alter scheduler compiler semantics or add the job to a known-orphan
  allowlist.
- Do not modify the remote-hygiene implementation or its tests.
- Do not claim A6/A7/A8/A9 admission or any value proof.

## Acceptance

- `python3 bin/scheduler-compile.py --check` exits 0 with
  `drift_count=0` and `orphan_count=0`.
- `python3 bin/plan/bet-ledger.py lint` exits 0.
- `python3 bin/gac/gate-health-check.py --json` reports A1–A5 and both remote
  integrity checks as passing.
- The PR diff is limited to the five claimed governance paths.

## Rollback

Revert the registry entry and Ledger correction. No runtime rollback is needed
because installed cron state and command behavior are unchanged.
