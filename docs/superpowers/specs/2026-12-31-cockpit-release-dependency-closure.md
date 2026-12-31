---
type: ssot
schema_version: specification/v1
spec_version: 1.0.1
title: Cockpit release dependency closure
bet_id: BET-Y2Q4-T10-454
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-31
---
# Cockpit release dependency closure

Productize the exact committed source closure without creating a new runtime or release authority. Extend the source materialization front door established by the existing root release-source lock and T451 pending source remediation. Keep the existing source lock unchanged. This engineering specification does not represent Creator L4 certification.

- Pin the Cockpit Python dependency resolution, exact local project owner identities, registry artifact hashes and lock/export digests to the reviewed full source composition. Verify the source materialization receipt independently before staging an ignored dependency lock into a clean detached source bundle, and never overwrite a pre-existing lock or accept an unbound source/pin/manifest mismatch.
- Support read-only verification of a separately assembled platform-specific wheelhouse with hash-bound requirements. Stage only within the explicitly selected materialized bundle; do not install packages, start components, run collectors, or access any real runtime data from the verifier or CI gate. No network action is performed by the new verifier.
- Wire the independent dependency verification/staging proof and its fixture-based contract tests into the existing GitHub Governance Check without replacing source closure evidence or changing the current required gates.
- Document exact supported platform evidence and operator installation prerequisites. Linux x86_64 CPython 3.13.5 cold isolated package verification: 149 installed wheels, dependency consistency, passive no-lifespan Cockpit BFF 49/49 routers ready. macOS arm64 is artifact availability analysis only, not executed installation. The source and dependency archives are evidence of the previously pinned root/source closure and are not a new release or deployment receipt.

Acceptance requires the exact current root's complete source verification and unchanged source lock, all selected positive/negative fixture tests, clean scoped lint, real CI staging proof tied to the correct run and exact commit, no regression in required CI and the complete shadow batch, and a source-only GitHub merge followed by equivalent main CI. Runtime service restart, real node installation, worker dispatch, production data, VM or network changes, formal operational/value/L4 acceptance remain excluded.

## Script registry gate correction

Actual PR Governance Check run 52939603094 passed the locked-source and dependency stages, but its required governance orchestrator path-resolution test exposed one missing script registry entry. Register the new verifier in the existing governance script registry, with no operational trigger and the same source-only scope. Keep the registry validator and all five orchestrator compliance checks unchanged. Re-run the validator and the three path-resolution tests, then repeat the complete PR and main verification.
