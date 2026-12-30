---
schema_version: specification/v1
spec_version: 1.0.0
title: OMOStation deployment readiness wave 1
bet_id: BET-Y2Q4-T10-395
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-30
---
# Deployment readiness wave 1 — OMOStation

## Decision and scope
Principal approved formal registration and separate repository PRs for the four validated candidate groups on 2026-12-30 (Asia/Shanghai). Review proposals only: no merge, deployment, live service activation, model load, scheduler change, production state mutation, or modification of T01/F4 protections. Registration is not delivery acceptance. The prior tested candidate is an isolated engineering baseline, not live or independent verification.

## Slices
1. OMO kernel: refresh locked dependency metadata; audit metrics must produce pure machine-readable JSON, distinguish measured/partial/unmapped/invalid records and no measurement; preserve existing non-metrics audit modes.
2. Kairon: move the semantic evaluation dependency onto an opt-in evaluation extra, preserve evaluation dev tests and give an actionable missing-extra error. Verify project-local GitNexus impact and changed graph, telemetry import, and Cockpit locked installation. Do not invoke external inference.
3. Root GaC: record absent detached-checkout dependencies as NOT_MEASURED with coverage counters rather than a green complete summary. Preserve actual blocking semantics. Coordinate file overlap with pending BET-Y3H2-T6-34; do not absorb its timeout/memory work.
4. Root monthly audit: report missing source or collector and unvalidated results as NOT_MEASURED/ERROR, not as a successful empty audit; verify actual Git/source identity and report scope, source commit, coverage, grade/return code, and unchanged sources. Do not claim restoration of the historical collector or actual audit coverage without evidence. Read-only source bundle verifier must distinguish real gitlinks from standalone clones and pin-check the selected declared source closure.

## Acceptance
PRs must remain separate repository proposals with exact bases, children first for source identity, patch scope, tests and caveats. Compare parent and child hashes; no synthetic evidence may be labelled live. Re-run the narrow regression tests using isolated state and the reviewed dependency graph. Missing logs and collector remain NOT_MEASURED. Test no-input control, missing required repo, preserved blocking behavior; locked installation and CLI checks do not prove a clean named-profile onboarding or portable artifact. A later, separately reviewed cold-bootstrap check must exercise the intended agent-clone governance/Worker profile from an empty pinned root, and measure portable artifact only if that is the selected contract. No claim of deployment readiness beyond proven scope.

## Deployment constraints
Engineering review first, then explicitly authorized single-host shadow and independent evidence; existing native OMO/Orca/Multica task identity and placement are authoritative. No new dispatcher, no production host writes, no source bundle deployment, no cross-host data copy, no F4/T01 change. Unverified or blocked work stays pending. Independent approval and deployment gates remain separate.

## Rollback
Before merge, close the draft PR or restore only its isolated candidate branch. No operational rollback is implied because no production operation is authorized.
