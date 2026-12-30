---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Work-Agent guarded control mutation authorization
bet_id: BET-Y2Q4-T10-411
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-30
---
# Work-Agent guarded control mutation authorization

Isolated exact Work-Agent source validation at `de50d111882c3e832ac6df943fd2502edc80aaae` identified missing guarded control authorization. Close the E3 authorization boundary before I1/I4 integration. Evidence is engineering-only and not a production observation. The native OMO root owns this acceptance proposal; Work-Agent retains the actual worker code and its own review/CI.

External engineering surfaces: `starlink-awaken/work-agent:services/lb-worker/app.py`, `docs/TASK-PROTOCOL.md`, and `tests/test_lb_worker_idempotency.py`. Use a separate fresh Work-Agent worktree and its existing project CI; the root claim covers this spec and native ledger, not an invented external task authority.

- When HMAC guard is enabled, enabled mutable control routes authenticate before reading/exposing or mutating job state; sign a domain-separated method + canonical route, never accept a GET or submission/body signature as control authorization. Exact caller key ID must match the originating request. Persisted mode checks the durable attempt binding, and unavailable/mismatched/legacy unidentified state fails closed; never allow memory to supersede durable identity. Nonpersistent authenticated cancel uses the originating in-memory caller identity. Invalid signatures 401, other caller/missing identity 404 without job disclosure; durable store unavailable 503. Keep feature-disabled 501 and explicit HMAC-disabled legacy behavior separate. Key ID in shared HMAC model is not independent credential isolation.
- Do not make unauthenticated control changes, signal a process, release a slot, mutate SQLite or reveal task details. Preserve existing authenticated submit/readback/idempotency behavior. Restrict scope to control authorization; cancellation request, actual termination, and durable terminal proof remain distinct and must not be promoted to verified stop. Do not open production or alter production flags; existing rootless worker/OMO authority contract is unchanged.
- Existing actual handler/temp SQLite fixtures with spawn mocked prove authorization denials leave state/counters/slot unchanged; verify correct method-bound owner permits existing control behavior and malformed/foreign/legacy/missing/durable-error controls are denied. Preserve default feature-off compatibility and all existing Work-Agent required CI. Bind exact OMO root/lock, Work-Agent proposal base and eventual tested merged SHA, Fleet Ops candidate source (not merged/admitted) in existing integrated acceptance scope; engineering-only evidence. No real worker/process/task/remote network.
