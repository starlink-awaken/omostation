---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Task UI and startup resilience release source closure
bet_id: BET-Y2Q4-T10-446
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-31
---
# Task UI and startup resilience release source closure

Bind the existing declared Cockpit and Cockpit UI release source pins together, with no other source, registry or dependency changes. Cockpit moves from 9bf6b6db793ef1719a01e19fc3f2fd302961b4b6 to 14725aced7546da9d0aed88c3775e7b0e958bf99 (exact tree d1c875a68e63cc1037dd926dfb1115a658544c6a); UI moves from 2fbc10d36c1864dde526d1f83923d1d7cf03a527 to c2c41a9c58e0857a630b7f690278c14576427cd7 (exact tree 67eb481768e19815521ffa5832d70acf7529434c). Both exact main CI results are reviewed: [Cockpit](https://github.com/starlink-awaken/omostation-cockpit/actions/runs/52928799146) and [UI](https://github.com/starlink-awaken/omostation-cockpit-ui/actions/runs/52928632714).

T444 actual desktop/mobile Chromium used the selected real task GET surface, with disposable synthetic state available, unavailable, then restored; actual 200/503/200, read-only actions disabled, no false empty status, no JavaScript errors or horizontal overflow. Full local and CI UI test suites and static offline browser checks passed. T445 reduced-environment actual dashboard had crashed while classifying optional unavailable modules; repaired import allows passive health and router report to respond, distinguishing optional attention from critical degradation and retaining existing authentication and route registration. Limited previously blocked task read-only tests now pass; no full BFF readiness assertion. Separate-state task writers remain explicitly fenced until native write-plane authority and retry are independently verified.

Use the existing native source materializer and read-only verifier on the combined fixed source lock. Re-run exact child targeted checks, retain required root CI and original source closure proof. No new task registration, worker launch, actual live service startup, production or VM change, model invocation, or formal L4 promotion. The T431 isolated guest has not been migrated to this source composition.
