---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Native agent-clone source-only composition for detached declarations
bet_id: BET-Y2Q4-T10-398
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-30
---
# Native agent-clone source-only composition

Principal explicitly authorized project refinement, commit/push/merge after verification on 2026-12-30. The exact merged main 938c03200fbdd2613fab529bff48ca5b1c417eb1 has 16 declared child origins but zero root gitlinks; the legacy governance profile correctly rejects missing gitlink pins. Prior reviewed isolated prototype composed 11 exact sources (post-merge root/OMO/Kairon source trees verified, closure 11/11, deliberately absent ecos failed, isolated OMO/Cockpit install succeeded). This slice brings the capability into the existing agent-clone CLI without misrepresenting a source bundle as a dispatchable clone. Precedent: existing scripts/verify_release_sources.py source-closure check, agent-clone.py gitlink/readiness/guard contract, and the submodule inclusion policy. KOS CLI is unavailable in the isolated checkout; local canonical contract and tests checked instead.

New source-only command:
`python3 bin/gac/agent-clone.py source-bundle --profile governance --pins <reviewed-pins.json> --destination <new-directory> --json`
and governance-aetherforge for its existing named required set. The JSON pin map must contain full exact root and project commit SHA values, no duplicate or unsafe paths; never guess latest. Required profile inputs and declared transitive source closure must be exact and verified by the trusted **invoking checkout's** existing verifier, not executable code from downloaded sources. Fixed GitHub organizational authorities, tracked .gitmodules, isolated Git environment, no checkout hooks, no existing destination/symlink/legacy gitlink shadowing, atomic no-overwrite receipt or explicit failure; never start/install services, write production, create identities or emit worker readiness. SOURCE_READY only asserts source materialization with runtime_verified false. Do not alter legacy create/provenance/manifest/transfer/guard/readiness semantics, restore or replace gitlinks, reclassify standards or introduce another dispatcher.

Acceptance: script registry and real required CI test step; synthetic positive/negative controls (exact scope, absent/malformed/duplicate pins, existing/symlink collision, old gitlink reject, missing required closure, malformed verifier proof, immutable marker, native CLI profile dispatch); exact actual fresh 11-source manifest from merged version, no execution of fetched root scripts, root and child pins checked, original guard still cannot treat bundle as verified independent clone. User authorizes merge only after exact CI and verification; no production rollout/BET done/operational or business proof.
