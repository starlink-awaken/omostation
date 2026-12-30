---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Wave 1 script registry reconciliation
bet_id: BET-Y2Q4-T10-396
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-30
---
# Wave 1 script registry reconciliation

Principal authorized comprehensive project refinement and formal PR work on 2026-12-30. This narrow follow-up closes a measured CI regression in draft #6280 without widening the previous immutable WorkPacket.

The actual PR checkout at 8ec7a3d32d38e3ce94bfd7f8cf05493686932842 fails the governance-orchestrator compliance test's script_registry leg. Its validator reads HEAD (not index), and reports exactly two missing registrations: scripts/audit_rollout_ci_receipt.py and scripts/verify_release_sources.py. The original base passes with 764 registered scripts. Use the existing script-registry register command and register the two actual scripts with reviewed descriptions. No verdict bypass, script behavior change, old-entry mutation or live operation.

Acceptance: after making an actual successor commit/tree containing the two entries, script-registry validate reports 766 registered scripts without missing/orphan/duplicate registrations; re-run the affected governance CI on that exact head. Draft PR remains unmerged. Historical document compliance failure, historical completion evidence and missing signers are separate debts, and must not be suppressed or date-farmed.
