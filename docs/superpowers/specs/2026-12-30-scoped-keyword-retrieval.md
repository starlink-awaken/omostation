---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Scoped keyword retrieval correctness
bet_id: BET-Y2Q4-T10-416
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-30
---
# Scoped keyword retrieval correctness

A synthetic two-document local fixture through actual KOS and Cockpit ASGI endpoints demonstrated a false empty result: the requested zone has an orchard match, but the API applied the global result limit before filtering the zone. Increasing the limit exposed the same matching document. The fix is restricted to explicit keyword + zone search, with no change to unscoped or semantic/hybrid behavior or authorization.

Apply the existing query's bound zone restriction before keyword candidate ranking and graph-linked candidate selection when that branch contributes to keyword search. Isolate scoped cache identity from unscoped and other zone queries; retain final scope checks. Preserve other callers' signatures, ranking behavior and error contracts. Zone is a relevance filter, not an authorization policy. No provider/model or real data is required for this acceptance.

External Kairon engineering surfaces: packages/kos/src/kos/hybrid_search.py, packages/kos/src/kos/web/app.py and focused tests. Kairon owns its changes and exact CI. Root surfaces are this specification, ledger, and reviewed exact release child pin after independently verified child merge; no runtime deployment.

Acceptance: real isolated SQLite/FTS fixture covers the scoped Top 1 match, genuine empty and unknown-zone validation, scoped graph contribution, repeated same query in different scopes and unscoped legacy search, durable cache isolation, actual KOS and Cockpit caller readback. No vector invocation. Impact is high/critical; report graph uncertainty, targeted and existing relevant regressions, exact CI and merge trees. No claim of independent physical machine, full search modes or formal L4.
