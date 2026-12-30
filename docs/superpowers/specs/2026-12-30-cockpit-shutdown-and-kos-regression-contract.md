---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Cockpit shutdown outcome and KOS regression contract
bet_id: BET-Y2Q4-T10-402
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-30
---
# Cockpit shutdown outcome and KOS regression contract

Principal explicitly requested independent deployability, robust product behavior, interaction and observability on 2026-12-30 09:22 and 10:09 China; verified commits and merges authorized at 08:22. T399 owned launcher, T401 native integration are precedents. Actual isolated T401 in-flight test: one-second controlled upstream request completed HTTP 200 and owned child exited -15; eight-second request was cut off at roughly the existing five-second grace threshold, child -9; both stop invocations returned 0. Host runtime/data/value acceptance remains separate. T401 new tests passed standalone, but child CI did not run them. Old Kairon Web OpenAPI/Markdown still described HTTP 200/500, and the actual installed CLI rejected the documented `kos web` subcommand. KOS native production precedent search is unavailable in this source-only isolated environment.

## Scope

- The existing token-owned Cockpit launcher is the sole owner of its child. Preserve inherited socket/lock, token fences and five-second TERM / two-second kill wait / nine-second operator timeout. Record terminal outcome, stop/TERM/kill requests and actual reaped return code, with explicit unknown/legacy and natural or unexpected exits. No observation claims universal graceful drain; a separate specific request receipt proves only that request. Forced, failed or unmeasured shutdown must not return stop success; status may truthfully report the instance is no longer running. Preserve no-instance idempotence and forbid arbitrary PID signaling or replacement. A changed ownership token during stop is not confirmation for the requested instance.
- Test real short/long benign in-flight HTTP with owned launcher plus controlled local upstream, including the exit code/result difference, lock release and safe restart. Existing inherited-socket fixture remains deterministic regression gate.
- Kairon: align published Web API reference and OpenAPI with T401 typed service/API identity/ready/data_state and 200/503, keep /health liveness distinct and avoid model/integrity scanning. Correct launch hint to actual loopback Uvicorn entry with installed KOS Web interpreter. Add local validated schema check and existing CI test step for health tests. Cockpit: attach existing typed-health and explicit-zone negative regressions to current CI using minimal verified Python3.13 dependencies. No replacement of existing tests by narrower tests.
- Engineering acceptance requires exact reviewed root/child bases, native ledger and accepted specification, scoped path claims, tested exact tree, all current required workflows and no newly introduced baseline failure. No user data, host changes, production deployment, model calls, T01/F4, new scheduler, forced push or complete BET/runtime/value claim. No wholesale OpenAPI regeneration or unrelated behavior changes.

