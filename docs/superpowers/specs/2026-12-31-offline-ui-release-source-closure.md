---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Offline UI release source closure
bet_id: BET-Y2Q4-T10-431
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-31
---
# Offline UI release source closure

The isolated Ubuntu product rehearsal exposed eager external font resources in the compiled Cockpit UI. The reviewed child source uses the pinned unmodified Inter variable font and its upstream license as a local static resource; removes an unused remote font and stale tracked generated build stubs; and enforces automatic HTML/CSS asset closure and browser smoke with a synthetic unavailable backend.

Bind only the existing declared Cockpit UI release pin to the exact merged child source after its independent main CI and actual build/browser gate pass. Preserve all other declared pins and source ownership. Use the existing native release materializer and read-only verifier to establish complete source identity and required paths. The UI build must provide local font bytes and generated asset references; source-only checkout without a build is not UI readiness.

Previously accepted isolated host package, reboot, and synthetic WAL recovery evidence is bound to its own root pin, not retroactively to this new source composition. Browser smoke using a synthetic unavailable backend is not proof of live application interaction, service reliability, business value or formal L4. Do not change the lab VM, its isolation, other project declarations, runtime, models, real task dispatch or authority.

The local KOS precedent lookup is unavailable in this isolated environment. The prior observation release-source closure specification and the scoped keyword availability contract are checked-in precedents; retain their distinctions between measured source, unavailable data and operational proof.
