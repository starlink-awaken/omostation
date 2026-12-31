---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Unified static Cockpit UI artifact binding verification
bet_id: BET-Y2Q4-T10-467
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-31
---
# Unified static Cockpit UI artifact binding verification

Extend the existing `prepare_cockpit_release_dependencies.py` source and dependency authority with optional read-only validation of an already-extracted static UI artifact. Require a separately reviewed manifest SHA256, exact source-lock digest, UI Git pin and tree, Bun lock and package manifest digest, and an exact set of regular canonical `dist/` files with matching sizes and SHA256. Reject missing/extra files, invalid record shape, mismatched provenance and path aliases before dependency staging; no automatic archive extraction, build, network access or install. Require the existing source/dependency proof before UI artifact verification and retain separate semantics for artifact byte integrity, build reproducibility, browser and runtime verification.

Demonstrate actual verification of the restored three-artifact release and block an earlier, internally hash-consistent UI artifact from a different source lock before any staging. Exercise hermetic mismatch and no-write tests and the existing root CI gates. The source-bound dependency manifest remains the dependency authority; this optional validation is not a new release or runtime authority.

## KOS precedent

KOS CLI was unavailable in the isolated work environment. Repository-local precedents: [T459 release rebind](2026-12-31-cockpit-ui-release-rebind.md), [T462 source transport](2026-12-31-local-source-object-transport.md), and [T465 passive coverage release composition](2026-12-31-passive-coverage-release-rebind.md). Preserve their boundaries and source proof contracts.

This source engineering scope does not authorize actual service startup, host changes, task execution, formal L4 certification or business-value promotion.
