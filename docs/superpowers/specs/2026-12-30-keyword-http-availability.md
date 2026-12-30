---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Explicit keyword HTTP index availability
bet_id: BET-Y2Q4-T10-417
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-30
---
# Explicit keyword HTTP index availability

Actual isolated KOS and Cockpit endpoints returned health 503 unavailable but search 200 empty after the synthetic FTS table was removed. Healthy no-match must remain empty; unavailable index must not be presented as absence of knowledge. A warmed cache must not obscure a missing or structurally invalid index.

Use a shared, shallow, read-only structural keyword schema probe, without a full document count or deep integrity scan per query. Before returning cached results from explicit keyword HTTP search, verify the required index is available; actual SQLite keyword query failure after the probe must propagate to the API's typed unavailable response, without leaking details. Missing source must not be created by the keyword request. Preserve legacy direct best-effort callers, semantic/hybrid and optional graph behavior, existing input/zone contract, and runtime authorization. Do not claim deep index integrity, provider/model behavior or authorization from the structural check.

External Kairon code and documentation, dedicated fixed synthetic tests and their CI are reviewed independently; this root scope covers this spec/ledger and precise reviewed child release pin after successful child merge.

Acceptance: true empty 200, missing and broken FTS 503, warm cache followed by broken index 503, actual SQLite error after preflight 503, valid scoped search and unknown zone remain compatible, published 503 envelope validates, actual KOS-to-Cockpit in-process tests match intended statuses and no vector invocation. Preserve existing keyword scoped/readiness and caller regression tests. Record critical/high impact and graph uncertainty; no live user data, actual production task or formal L4 claim.
