---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Bind unified KOS PDF extraction to a new reviewed Cockpit release candidate
bet_id: BET-Y2Q4-T10-481
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2027-01-01
---

# Kairon source rebind and same-version wheel identity

Owner explicitly approved this bounded release rebind on 2027-01-01 17:49 China. This is not a production release. Depends on completed T480 installer delivery. Kairon #117 is independently merged and child main is exact `17e3d21d2c5c8fc4b6d442ae5d23b8bd1c8a2697`, one commit ahead of root-pinned `1371ba15a382c83dbc68b690cc0da0573e7a1320`. No package metadata changes in that diff. Bind only the Kairon owner pin; keep the other fifteen reviewed sources unchanged unless a separately reviewed dependency requirement changes, and stop rather than silently expanding scope.

The Cockpit dependency manifest includes four local Kairon packages: eidos, kairon-observability, kairon-utils, and kos. Rebuild or independently verify each from the exact new owner source, not simply relabel old wheel provenance. Review a fresh universal dependency resolution and hash export against the previous lock; an unchanged resolution is allowed only after actual validation. Produce a newly source-bound wheelhouse manifest, exact per-wheel hashes and sizes, requirements, source transport and static UI release manifest. Existing unchanged UI bytes may be reused only with independent source and file identity verification, never represented as a newly reproduced build. Preserve original release artifacts and inputs; publish new candidates at unique identities, not overwrite.

Verify old same-version KOS wheel cannot satisfy the new manifest and new installed payload equals the exact new wheel/RECORD. Exercise synthetic PDF success, parser unavailable/no text/damaged input, preservation of existing good body and fingerprint, explicit named retry, no real DB. Use actual T480 canonical fresh cloud installer for the reviewed new Linux artifact set, passive HTTP, no service activation, compare old and new artifact identities and retain negative and cleanup evidence. Full native CI and independent source/dependency artifact proof before merge.

Non-goals: no production, host/VM/network changes, real DB migration, OCR/model/provider call, background worker dispatch, actual service activation, formal L4 or business-value promotion. No active-release selector change. Stop on source mismatch, unbound manifest/wheel, missing evidence, unsupported runtime or failed required gate.

Exact authorized write surfaces for native review: docs/plans/3y-bet-ledger.yaml, docs/superpowers/specs/2027-01-01-kairon-release-rebind.md, scripts/release-source-lock.json, scripts/release-dependencies/cockpit-manifest.json, scripts/release-dependencies/cockpit.uv.lock and scripts/release-dependencies/cockpit-requirements.txt (only if actually reviewed changed), scripts/release-dependencies/README.md and tests/unit/test_prepare_cockpit_release_dependencies.py only if needed, docs/reports/2027-01-01-t481-kairon-release-rebind-evidence.md, .omo/_knowledge/retros/BET-Y2Q4-T10-481.md. Register explicit paths before edits, derive ledger total by canonical native safe insertion, use native worktree and per-commit lanes. Artifacts in uniquely named separate evidence bundles.
