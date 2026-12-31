---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Cockpit passive coverage release composition
bet_id: BET-Y2Q4-T10-465
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-31
---
# Cockpit passive coverage release composition

Atomically bind the root source lock and its Cockpit dependency candidate to accepted Cockpit main `46cc7859a2ea99bbd27af234432bd0846994af7f` (#300) and Cockpit UI main `35ec8546075084604073fc93466737e19815911d` (#69). The remaining 14 project pins and universal dependency resolution are unchanged; require independent full source materialization and `uv lock --check --offline` before reuse. Preserve the exact previous wheel bytes for unaffected packages, rebuild only the Cockpit local wheel from the new source, and require fresh isolated hash-locked offline installation and dependency consistency. Build the new UI twice from its exact Git archives with the frozen Bun lock and lifecycle scripts disabled, requiring byte equality. Actual installed BFF reads the synthetic Work-Agent envelope through the supported authenticated health summary, preserving observed/missing/expired states and protecting its source bytes; isolate unrelated host observations. The static files must match byte-for-byte and no lifespan may start. Use the existing local source-object pack/restore and source/dependency authorities for final release proof. Verify both CI artifact identities and full shadow evidence on the exact PR and main.

## KOS precedent

KOS CLI was not available in this isolated environment. The existing source rebind specification [T459](2026-12-31-cockpit-ui-release-rebind.md) and local transport specification [T462](2026-12-31-local-source-object-transport.md) are the repository-local precedents; keep their authorities and guardrails unchanged.

No new collector, dispatch, task writes, actual service lifecycle, protected host or network changes, cross-platform runtime claim, business-value claim, or formal L4 signoff. This specification is an engineering acceptance contract, not a Creator operational authorization.
