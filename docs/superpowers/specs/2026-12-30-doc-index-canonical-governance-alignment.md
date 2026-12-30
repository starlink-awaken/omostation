---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Align document index CI with canonical warning governance
bet_id: BET-Y2Q4-T10-397
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-30
---
# Doc index canonical governance alignment

Principal authorized comprehensive refinement and, once completed, commit/push/merge on 2026-12-30. This follow-up addresses the measured root PR #6280 document CI conflict. The index turns every SSOT staleness into a hard failure, including the exact 90-day standards warnings governed by the existing canonical checker. The registered `legacy-omo-standards-stale-review` exception already specifies an owner, threshold, expiry and substantive review obligation; the canonical checker with `--no-new-warnings --scope tracked` reports warnings, within approved budget. Do not modify the policy, any review dates, budgets, expiry, warning identities or prior evidence. Local repository search confirmed the document governance standard and existing registry as precedent; KOS CLI is unavailable in this isolated cloud checkout.

In the CI check mode explicitly adopt the canonical warning policy: run the canonical checker on the same checkout and fail closed unless it returns a successful, configured, enforced report. Only index SSOT-STALE issues for exact paths independently reported as stale_review warnings by the checker may remain warnings. All issues remain visible, all unmatched staleness and other hard issues still block; strict and ordinary checks remain strict to their existing meanings, missing/error/malformed canonical proof blocks. No invented budget or broad suppression. Trigger CI on relevant checker/policy inputs and keep the path registry consistent. Test positive and negative controls, including unmatched findings, invalid or failed canonical results, strict/default checks; demonstrate canonical budget is unchanged and actual clean checkout CI command passes. Other historical problems and operational readiness are separate.
