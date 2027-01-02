---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Passive observation expiry across producer, API and UI
bet_id: BET-Y2Q4-T10-484
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2027-01-02
---

# Work-Agent passive observation freshness

Owner explicitly authorized T484 source and isolated acceptance on 2027-01-02
08:12 China. Dependency: completed T481. This is passive, source-only product
engineering, not authorization for collection or deployment.

The exact reviewed baseline is Work-Agent
`1af86bfd4cfb429b638bb57307ec068f8a264a5f`, Cockpit
`47083b395aa686d1cc6882b38a47c0baa03c927a`, UI
`122f7f9147763e1329efd5ae97237a648898b261`, and root
`e0afd58c264d3f1cef21ae48bd3f6dfea560f74c`. Read relevant existing
T455 passive coverage, T478 hermetic acceptance and T481 release evidence before
editing. Real KOS/runtime context is not available in the isolated workspace;
tracked documentation and exact source are the review inputs.

Keep v1 producer output the default and readable. Allow opt-in v2 JSON stdout
only: an anonymous aggregate cohort of counts with immutable observation expiry
deadlines. No raw identities or new probe, publisher, schedule or access. Reject
future observations relative to snapshot generation and malformed, inconsistent,
untrusted or ambiguous evidence. Retain snapshot TTL and declared-vs-observed
coverage semantics. A measured zero is distinct from unknown. Cached data cannot
gain successful counts as observations expire; v1 after export cannot establish
current count freshness. Historic count, declared assets, business health and
execution authority are separate.

Cockpit and UI consume the versioned optional aggregate projection and original
deadlines without requiring a network refresh. Legacy readers/payloads must not
invent current success. Validate chronology, aggregate equations, null rules, and
boundary behavior including independent expiry, whole snapshot expiry, malformed
input and future timestamp. UI must reconcile on visible return or persisted
pageshow even when callbacks were withheld and no response arrives; a same-snapshot
clock rollback/late response must not revive expired counts. If duration cannot
be trusted, present unknown until independently fresh evidence. No demonstrated
physical laptop suspend is claimed from synthetic tests.

Each child source change is independently reviewed and tested in its own isolated
checkout and PR/CI. Run producer, reader, UI domain/component and cross-source
synthetic replay including two-to-one-to-zero-to-unknown and input invariance.
Keep v1 shape, exact baseline authority and unrelated health unchanged. No actual
host SSH or data collection. Rebind only accepted Cockpit and UI release sources
and affected dependency/wheel/static asset identities; review any intervening
source delta rather than silently incorporating it. Work-Agent remains a separate
producer, not a new root release dependency. Verify complete source closure,
actual cold isolated install of new artifacts, passive HTTP checks and old
artifact refusal, preserving prior artifact identity and cleanup evidence. Run
native required CI, review and exact merged-source readback before completion.

Root write surfaces: this specification, canonical BET ledger, reviewed release
source lock, Cockpit dependency manifest and README, only if actually changed
reviewed lock/hash export, native regression test if needed, T484 report and retro.
Child write surfaces: Work-Agent ops_digest producer and native tests/docs,
Cockpit web coverage reader and native tests/docs, Cockpit UI coverage projection,
component and tests/docs. Do not edit runtime configuration, real data, clocks,
production, host/VM/network, worker/task dispatch, protected settings, or formal
World Genesis L4. Source binding/isolated acceptance does not prove operational
fleet coverage, production readiness or business value. Stop on source mismatch,
unreviewed dependency change, invalid identity, unresolved impact or failed gate.
