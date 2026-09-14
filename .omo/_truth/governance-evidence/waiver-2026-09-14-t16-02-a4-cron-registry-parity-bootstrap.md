---
id: waiver-2026-09-14-t16-02-a4-cron-registry-parity-bootstrap
scope: BET-Y1Q4-T16-02 A4 remote-hygiene cron registry parity recovery
created: '2026-09-14'
owner: governance-team
status: active
---

# T16-02 unbound child bootstrap waiver

## Authority

The active user objective requires A1–A9 execution-environment recovery and
continued progress. `BET-Y1Q4-T10-146` and `BET-Y1Q4-T10-151` have no accepted
specification binding, while completed `BET-Y1Q4-T16` cannot be reopened. A
new bounded child was therefore required before the A4 declaration-plane
recovery could be claimed.

`AGCP_REQUIREMENT_ITERATION_GATE=0` was used exactly once to start unbound run
`20260914T023256Z-project-doc-change-4f2c277d`. Every path claim, edit, test,
Git operation, PR, CI merge, and closeout uses the default gates.

## Claimed surfaces

- `docs/superpowers/specs/2026-09-14-a4-remote-hygiene-cron-registry-parity-design.md`
- `docs/plans/3y-bet-ledger.yaml`
- `.omo/cron/registry.yaml`
- `.omo/_knowledge/retros/BET-Y1Q4-T16-02.md`
- `.omo/_truth/governance-evidence/waiver-2026-09-14-t16-02-a4-cron-registry-parity-bootstrap.md`

## Recovery boundary

- Register the existing installed remote-hygiene cron job; do not change its
  schedule, command, or installed state.
- Correct only the invalid T7-07 track value to `T7-SCENE`.
- Do not add an orphan allowlist, alter scheduler semantics, or claim A8 or
  external-driver admission.

## Verification record

- Before: `scheduler-compile.py --check` reported `drift_count=0`,
  `orphan_count=1`; Ledger lint reported one unknown-track error.
- After: `scheduler-compile.py --check` reported `drift_count=0`,
  `orphan_count=0`; Ledger lint reported 411 bets, 12 tracks, no errors.
- `remote-hygiene-check.py` exited 0.
- The isolated worktree was intentionally not used as full-environment proof
  because its ecos/omo submodules were not fully initialized after a known
  transport stall. A1/A2/A3/A5 and both remote checks passed in the canonical
  runtime environment after the registered state refresh; A4 passed in this
  worktree.
