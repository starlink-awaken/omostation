---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Agora typed startup and readiness with scoped Cockpit consumer
bet_id: BET-Y2Q4-T10-406
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-30
---
# Agora typed startup and readiness

The product must not certify availability on process presence. At the current Agora source, isolated actual lifespan + HTTP route still showed healthy after synthetic proxy bootstrap and checker failure. A collector exception also yielded HTTP 200/ok. Cockpit TUI interpreted an unrelated open port as Agora online. These are synthetic/source findings, not observed production incidents.

- Native process-local lifecycle records startup and sync outcomes, reset before startup and shutdown; an allocated manager, partial bootstrap or owner start error is not successful initialization. Explicit empty/all-disabled profile remains legitimate; do not classify lazy standby as dead or connect services on a readiness probe. No automatic retry, production or host change.
- Separate liveness (HTTP handler reachable, no collector) and readiness (startup/sync and existing measured health). Unknown or degraded is not ready; legacy health success keeps established report fields, never returns false success on unknown. Checker exception or malformed observations are explicit unknown, not live/dead/standby evidence. Probe GET does not send alerts or invoke real backends; preserve scoped explicit health tool alert authority but prohibit false recovery on unknown. Readiness covers gateway, not downstream business success.
- Cockpit TUI uses existing configured Agora SSE address and typed ready endpoint, requires service identity and strict ready boolean, rejects legacy/unknown/error response. Generic health transport helper remains unchanged; fallback Agora status row uses ready endpoint, other services unchanged. Test actual registered route/lifespan and consumer with isolated fake sources, no actual backend, network, alert, model, protected window, or production deployment.
- Native CI and independent exact tree readback required; no operational/value/L4 promotion.
