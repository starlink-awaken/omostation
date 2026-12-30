---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Existing native worktree source-only composition
bet_id: BET-Y2Q4-T10-407
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-30
---
# Existing native worktree source-only composition

Principal requested autonomous, reproducible deployment-quality engineering. Exact current root has detached child declarations and zero Git links; native PASW worktree claim correctly fails when legacy gitlink initialization has no source. The existing source-bundle command composes a new root, but engineers must repeatedly hand-materialize child sources into already created native linked worktrees. Extend that native entry without claiming PASW identity or runtime success.

- Opt-in `agent-clone.py source-bundle --profile governance --pins <full reviewed pins> --worktree <existing linked agent worktree> --destination <fresh external receipt dir> --json`. Require exact root SHA and canonical root origin, real registered linked agent branch, pristine tracked/untracked root, canonical paths and full declared child pins; reject old gitlinks, unsafe ancestors, existing target paths or tracked collisions before fetching any child. Never checkout or change existing root branch, lock ownership, or user data. Exclusive local composition lock and no-overwrite receipt; retain partial failure evidence, no automatic overwrite/retry. No guessed branch/latest or executing fetched scripts.
- Use trusted existing source verifier and exact readback; require original source inventory, all pinned origins, full closure and clean roots. Mark SOURCE_READY only for source presence, explicit pasw_verified false, runtime/worker/release false; do not create agent identity, launch services, or change existing PASW fail-closed behavior. Provide diagnostic guidance only when native claim cannot use gitlinks.
- Hermetic actual Git linked-worktree tests and negative controls for mismatched/dirty roots, collision/partial/oldgitlink, pin coverage, reuse/refusal, and exact native CLI receipt. An actual disposable linked worktree may be verified against reviewed exact GitHub sources; no production or protected machine changes. Required exact CI, no new baseline failures, independent tree readback before engineering merge.
