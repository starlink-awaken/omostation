---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: OMO task source readback and scoped CLI
bet_id: BET-Y2Q4-T10-405
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-30
---
# OMO task source readback and scoped CLI

The product requires reliable cross-project reconciliation, deployable state isolation and human/machine usable errors. T404 introduced fail-closed creation on partial evidence. In isolated CLI fixtures the actual creation receipt exists under runtime/omo, but the CLI prints a non-existent .omo/_delivery path. Its evidence flag is optional although the broker requires it. Calling the outer task list invokes a dashboard mutation hook; that hook independently resolves code/workspace root instead of the selected task state. These are source and fixture findings, not production incidents.

- Provide a native read-only source_ref lookup under the original ingress lock without creating a lock, registry, projection, folder or synthetic receipt. Return typed complete creation, incomplete provenance, conflict, not found in inspected authority, and unknown/unmeasured; preserve stable original ID(s), current task path when known, creation artifact location and reason. Invalid/missing evidence, unavailable lock or malformed/unreadable authority cannot become successful absence; no blind retry or inference of delivery/terminal state. Reuse original fingerprint/audit/trail/mutation validation; no second task authority.
- CLI exposes stable machine-readable lookup and distinct exit codes, and reports actual receipt path and validation/conflict errors. Evidence flag required by parser. Explicit task state root takes precedence; an explicitly declared state profile must not silently fall back to code root. Preserve existing default behavior when no profile is declared.
- Read-only task list/lookup never refresh projections. On successful actual mutating task subcommands the existing debt refresh hook uses the same resolved task root; no arbitrary new writers. Test with isolated separate roots, no actual production data. Readback scope is existing broker records, not hidden or purged archives, power-loss guarantees or external worker dispatch.
- Existing native tests and independent CI/run/tree readback required. Register the sanitized draft product acceptance proposal only as proposed gate design, not a status ledger, operational sign-off, L4 promotion or external expansion approval.
