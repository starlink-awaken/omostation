---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: KOS and Cockpit HTTP readiness and scoped retrieval contract
bet_id: BET-Y2Q4-T10-401
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-30
---
# KOS and Cockpit HTTP readiness and scoped retrieval contract

Principal's 2026-12-30 productization and verified merge authorization covers this bounded engineering slice. On the exact root fc25757ee589fbecf97b704926b69cf64764cc61, Kairon 62d5490c0455a5665053d8f33e9496376ec21be4 and Cockpit ea5144b99bbcf20640350cca3d8c6aed3e7f9fdc, actual isolated KOS FastAPI and Cockpit dashboard HTTP on loopback returned healthy HTTP 200 for missing documents, valid indexed KOS was rejected by CLI, and the proxy silently discarded explicit zone parameters (wrong and unknown zones returned a synthetic alpha-zone document). Withdrawal and unavailability were separately observed. No user data or inference was used. Precedents: existing port-registry KOS REST API, ADR-0294, prior T399/T400 deployment evidence; production KOS native spec search unavailable in this isolated source-only workspace.

- Kairon: lightweight shallow health must distinguish missing required index schema, a valid empty index, and populated index; typed service/API identity and readiness, HTTP 503 on not ready, preserve diagnostic checks, do not run expensive deep integrity scans or touch vector providers.
- Cockpit: canonical health endpoint used consistently by CLI and HTTP proxy; reject wrong-service/malformed, missing-index and incompatible legacy liveness-only responses instead of false ready. Preserve explicit zone across proxy and reject mismatching returned zones rather than exposing them; preserve existing unscoped caller behavior (no new access policy, no global authorization inference). Preserve upstream validation failure as such and dependency error as unavailable; no direct KOS package coupling.
- Tests: direct missing schema/empty/populated, false identity, validation and transport failure; actual direct + Dashboard proxy + CLI isolated synthetic two-zone keyword retrieval, explicit wrong-zone/unknown-zone negative controls, withdrawal and preserved other document, service stop. No live hosts, model, real data, new ports, dispatchers, or security policy expansion.
- Acceptance: native ledger registration and path claims, independent child diff/readback, exact-head required CI with no new baseline failure, user-authorized merge only when all gates satisfied. Native host/runtime and value remain unmeasured. This does not confer system-wide deployment readiness or mark BET DONE.
