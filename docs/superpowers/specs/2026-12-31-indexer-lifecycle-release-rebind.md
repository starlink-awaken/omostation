---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Indexer lifecycle Cockpit release composition
bet_id: BET-Y2Q4-T10-473
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-31
---
# Indexer lifecycle Cockpit release composition

Atomically rebind the existing root source lock and Cockpit dependency manifest to accepted Cockpit main `527513f24668c469ef230db1ab8ffcefa471eeb7` (#301) and Cockpit UI main `122f7f9147763e1329efd5ae97237a648898b261` (#70). Require full sixteen-repository source composition, unchanged exact universal lock independently checked offline, and re-verification of retained wheels before constructing the new hash-bound candidate. Rebuild the changed Cockpit wheel from exact source (distribution metadata remains unchanged), repeat isolated cold hash-required installation and exact version consistency, and build UI twice from exact Git archives using the frozen Bun lock and no lifecycle scripts. Require actual installed BFF passive HTTP/static evidence and knowledge-indexer local state remains unmeasured before application lifespan; separate synthetic provider lifecycle/browser evidence must show partial, stale, unconfirmed and awaited owned shutdown without any actual remote subscription or dispatch. Validate three exact archives through the existing native artifact set authority, and the two actual CI proof artifacts on PR/main. No actual production runtime, live host deployment, service activation outside synthetic tests, formal L4 or business-value promotion.

## KOS precedent

KOS CLI unavailable in this isolated environment. Use the existing [T465 release composition](2026-12-31-passive-coverage-release-rebind.md), [T467 static artifact binding](2026-12-31-ui-artifact-binding-verification.md), and [T469 offline artifact set](2026-12-31-offline-artifact-set-verification.md) contracts. Preserve their exact source and artifact authorities.
