---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Passive installed Cockpit release acceptance smoke
bet_id: BET-Y2Q4-T10-475
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-31
---
# Passive installed Cockpit release acceptance smoke

Add a bounded post-install smoke check for an explicit isolated virtualenv that already contains verified release dependencies. Use the existing native source/dependency/UI verifier first, require matching host wheel tags, then independently compare the complete actual installed distribution-name/version set and installed Cockpit module origin. Use a fresh canonical separate smoke state/home/config/cache, avoid inherited credentials, and fence external socket/process operations in the test process. Read the actual installed app through in-memory HTTP transport without executing application lifespan; verify typed liveness, complete router-load evidence and exact UI file bytes, missing API/assets and SPA deep link semantics. Where the indexer contract exists, require no background task started. Preserve source and artifact evidence; stdout is a single machine-readable smoke receipt with no install, runtime or production readiness claim. Do not re-resolve dependencies, start workers, open remote connections, activate service lifecycle, alter real host state or dispatch. A failed probe is blocked, never operationally ready.

Require isolated synthetic tests for version-set mismatch, byte changes, malformed readiness, no-clobber state root and I/O fence, plus an actual installed exact candidate package rehearsal. Existing native CI remains the source engineering gate. This is independent post-install evidence and must not be folded into operational or value acceptance.

## KOS precedent

KOS CLI was unavailable in this environment. Local contracts [T462 source transport](2026-12-31-local-source-object-transport.md), [T467 static artifact binding](2026-12-31-ui-artifact-binding-verification.md) and [T469 three-archive verifier](2026-12-31-offline-artifact-set-verification.md) remain the source and artifact authorities. The new check is a passive consumer, not a second deployment engine.
