---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Guarded worker cancellation evidence and capacity fencing
bet_id: BET-Y2Q4-T10-412
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-30
---
# Guarded worker cancellation evidence and capacity fencing

After guarded control authorization, cancellation lifecycle correctness is a distinct I4 engineering prerequisite. Local no-host fixtures identified incomplete cancellation/launch coordination and unverified termination. Fix the existing worker lifecycle rather than add a dispatcher, task authority or production rollout. Control request acceptance is not completion, verified cancellation or reversal of effects.

External engineering surfaces: starlink-awaken/work-agent services/lb-worker/app.py, docs/TASK-PROTOCOL.md, tests/test_lb_worker_idempotency.py. Work-Agent retains its code and review/CI; this root claim covers the native spec and ledger, not a parallel task authority.

- When guarded cancellation is enabled, atomically coordinate the existing job and cancellation locks so a cancellation confirmed before execution ownership fences any later executor entry. Preserve genuine terminal results, do not launch a cancelled queued/pending reservation, and never release capacity or schedule a replacement while a claimed execution may still run. Feature-off behavior and origin authorization remain unchanged. Distinguish a verified never-started cancellation from a requested interrupt and a confirmed ended process; unknown/failed process or state-store observations remain explicit. A cancellation HTTP response must not certify a terminal result without the corresponding evidence.
- Use the current in-memory job/slot state and existing durable reservation. Never start again on duplicate input, never overwrite revoked/foreign/mismatched attempts, keep readback digests and identity. For guarded persistent mode confirm durable terminal readback; write failure, unknown process exit, or restart without proof cannot certify completion. Do not assert rollback of effects by termination alone. Limit waits; retain unknown execution fencing and expose reconciliation need rather than automatically releasing capacity or replaying.
- Use hermetic actual handler/temp SQLite with spawn/runner/process objects mocked, deterministic barriers for queued/claimed-before-handle/unconfirmed termination, genuine verified completion, and failed persistence. Prove no launch after never-started confirmation, no slot release while termination unconfirmed, no duplicate or foreign side effect, correct durable terminal evidence, and existing E3 tests remain meaningfully passing. Preserve existing protocol and required CI including bounded-read constraints; external source review only; no real task, process, host, actual runtime/production or formal L4 claim.
