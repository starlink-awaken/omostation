---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Agora explicit proxy configuration and lazy service identity
bet_id: BET-Y2Q4-T10-403
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-30
---
# Agora explicit proxy configuration and lazy service identity

Principal requested independent deployability, deterministic long-running services, interaction and observability on 2026-12-30 09:22 and 10:09 China; verified commits and merges authorized at 08:22. T401/T402 validated KOS and Cockpit separately. At Agora main 003ff6ecece2a433fef810c4ef68c79745202db0, actual isolated in-memory registry with synthetic alpha/beta and fail-on-call client showed both saved configs took the last row; reversing the rows reversed the wrong identity. No connection or process launch. A separate temp file with explicit services=[] was overwritten by mocked defaults and called the mocked manager; all-disabled returned zero manager calls but the source startup fallback invokes raw configuration eagerly. No live production incident inferred.

- Parse and validate proxy configuration without side effects: explicit empty and legacy list are valid decisions; missing file alone permits defaults/discovery, malformed, duplicate names or invalid enabled flag fail closed without regeneration. Preserve existing metadata on startup read.
- Keep automatic service identity bound to the matching configuration; explicit disabled rows cannot be restored by fallback, registry sync, lazy cache, or gateway owner. No automatic registration in an empty or entirely disabled profile. Enabled configuration retains reviewed command, args, endpoint and other transport fields; intentional owner activation is restricted to configured enabled known services when a profile exists, preserving legacy known-backend behavior only when no profile exists. Pure explicit manual registration remains a separate action; do not disconnect or terminate existing running services as part of a passive sync. Invalidate disabled saved reconnect configuration without making a running-client drain claim.
- Native bootstrap is the only automatic start path at initial boot; remove truthiness-triggered eager fallback. Periodic registry reconciliation stays lazy and respects the same current disabled/empty decision, including invalid config fail-closed. Feature-group and valid legacy input behavior remains supported; an explicit false service flag cannot be overruled in automatic activation.
- Real tests use isolated files and synthetic service identities, patched client/manager/injection, never a real configured backend, inference, a2a, external notifications or process spawn. Positive/negative tests for order, empty/missing/invalid/disabled, normal HTTP/stdio and owner scope; full current CI and dedicated regression step. Engineering merge only on exact required CI and unchanged baseline failures; no production, actual host, operational/value, T01/F4 or complete BET claim. Agora health readiness and controlled real service interop remain separate.
