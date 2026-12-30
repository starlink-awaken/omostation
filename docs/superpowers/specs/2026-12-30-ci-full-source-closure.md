---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Run-bound full locked source closure in CI
bet_id: BET-Y2Q4-T10-409
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-30
---
# Run-bound full locked source closure in CI

The release lock preflight validates input only. A green recursive checkout is not evidence for detached child declarations. Require the existing isolated source-only materializer and its independent verifier to acquire and examine every declared repository at the exact reviewed root lock, on the CI runner itself.

- Extend explicit `--release-lock` materialization to default to all declared pinned repositories when no `--require` is passed; explicit scopes and the existing `--pins` mode remain compatible. Full source verification checks the root and every child and the complete declared path-dependency closure; no fetched script executes as its own authority.
- The existing Governance Check required job checks out the actual submitted root SHA, resolves its committed lock, creates a fresh exclusive runner-temp bundle outside the checkout and runs `--ci-closure` full source composition with a bounded step. Bind the expected checked-out commit and positive run/attempt IDs before network work. Independently read back the full inventory using the verifier from the invoking checkout; compare the full exact child map, root SHA, resolved manifest SHA and receipt/marker across proof sources, reject missing, mismatched, incomplete, duplicate or tampered evidence. Bind Github run ID/attempt and root pin to proof digests; upload only evidence, not downloaded source, credentials, caches, or live data.
- CI preflight alone remains NOT_MEASURED on source coverage; the new gate reports SOURCE_READY only for the complete locked source scope, explicitly not runtime, worker, production, deployment or L4 readiness. Existing strict and shadow gates remain unchanged; no skip, continue-on-error, synthetic proof, or fallback to branch tips. Hermetic positive/negative Git fixtures plus actual exact CI readback and baseline comparison precede merge.
