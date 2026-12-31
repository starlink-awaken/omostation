---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Cross-root task observation release source closure
bet_id: BET-Y2Q4-T10-443
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-31
---
# Cross-root task observation release source closure

Bind only the existing declared Cockpit release source pin from 4b6feeca98a76c5c9c13e144f4935dd9d66e318d to 9bf6b6db793ef1719a01e19fc3f2fd302961b4b6. Child [PR #296](https://github.com/starlink-awaken/omostation-cockpit/pull/296) and [main CI](https://github.com/starlink-awaken/omostation-cockpit/actions/runs/52925788533) are reviewed engineering evidence. Exact child tree ad740c6153e347b4aac89c5e1c24bd0dbcbd3b91 was independently read back. New regression tests passed against pinned OMO and standalone; real isolated A/B/A read-only processes observed the shared synthetic state row and not the stale checkout decoy. All source and state file manifests remained unchanged.

The child resolves passive task observations from an explicit state root and rejects unavailable configured state rather than fabricating emptiness. Separate roots expose observation-only task router behavior until write-plane authority is separately migrated and verified. Existing same-root task behavior remains unchanged. This scope does not certify other Cockpit entry points, full BFF readiness, writable split-root mode, idempotent retry, task execution or worker dispatch.

Use the existing native source materializer and read-only verifier, all declared exact pins and required paths. No live data, service installation, production or VM changes, model invocation or formal L4 claim. T431 guest remains separately verified at its exact source composition, not yet migrated. Later task ingress and receipt acceptance needs stable intent identity, unchanged payload, explicit readback and independent validation, without real tasks or dispatch.
