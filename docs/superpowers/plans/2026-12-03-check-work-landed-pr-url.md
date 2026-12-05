---
status: active
lifecycle: plan
owner: governance-agent
last-reviewed: 2026-12-05
bet_id: BET-Y2Q4-T10-389
---

# check-work-landed PR URL Support Implementation Plan

> **For agentic workers:** Execute the accepted BET-389 workflow task by task; retain checkbox tracking.

**Goal:** Recognize GitHub pull-request URLs for the workspace's own `origin` repository without weakening existing SHA or bare PR-number checks, then publish the scoped fix with auditable operational evidence.

**Architecture:** Preserve URL owner/repo through extraction and accept the URL number only when it matches the current workspace's GitHub `origin` remote. Keep bare `#N` behavior unchanged. Verify PR #5553 against current `origin/main`, preserve unlanded-SHA coverage, and record a current CLI canary plus replay/cleanup evidence in the BET-389 retro.

**Tech Stack:** Python 3, pytest, repository GaC workflow.

## Constraints

- Implementation/test changes only in `bin/gac/check-work-landed.py` and `tests/test_gac/test_check_work_landed.py`.
- Governance writes only in the BET-389 write surfaces.
- Never edit historical run records; do not alter governance-ratio semantics or bin quota baselines.
- User authorized selection-limited commit, push, and PR creation after revising the no-commit scope. Merge is not authorized.
- Keep the Bet incomplete while its required merged-reachable-commit evidence is absent.

---

### Task 1: Add regression coverage

**Files:** `tests/test_gac/test_check_work_landed.py`

- [x] Add an assertion that the workspace's `/pull/5553` URL extracts PR number `5553`.
- [x] Retain assertions for `#521`, `PR#522`, ordinary issue-number references, and SHA extraction.
- [x] Add a regression that a sibling repository URL cannot be treated as a landed PR in the workspace root.
- [x] Cover HTTPS, HTTP, SSH, and SCP origin normalization; fail closed when origin is unavailable.
- [x] Keep the main URL test hermetic while exercising `_refs_landed` with a stubbed Git log and proving URL-backed PR #5553 settles.
- [x] Preserve legacy SHA extraction even when a PR URL contains a hex-like path component.
- [x] Keep bare-PR, SHA, and BET fallback main-flow tests independent of live `origin/main`; stub git-log output at the helper boundary.

### Task 2: Scope PR URLs to the workspace repository

**Files:** `bin/gac/check-work-landed.py`

- [x] Extend the PR-reference extraction boundary to recognize `/pull/<decimal>` while preserving `#<decimal>` behavior.
- [x] Compare URL owner/repo against the workspace's `origin` GitHub remote; reject URLs from other repositories.
- [x] Do not alter `_refs_landed`, SHA logic, or the gate's window/blocking rules.
- [x] Run the scoped regression test red before the production edit, then run the focused test file green.

### Task 3: Reconcile the accepted governance contract

**Files:** BET-389 spec, this plan, workflow waiver, BET ledger, and retro.

- [x] Record the user's authorization to widen the no-commit boundary; keep merge explicitly unauthorized.
- [x] Update the accepted spec version and BET ledger binding/digest and allowed write surfaces.
- [x] Preserve historical run records and all unrelated BET boundaries.

### Task 4: Verify behavior and operational evidence

**Files:** no historical run-file changes; record current evidence in the BET-389 retro.

- [x] Confirm PR #5553 is represented in current `origin/main`.
- [x] Run the focused test file and `bin/gac/check-work-landed.py --json`.
- [x] Confirm URL-backed PR #5553 is not falsely blocking and an unlanded SHA remains blocking; report unrelated existing blockers separately.
- [x] Record a timestamped current CLI canary, fresh output receipt, replay result, and cleanup result; do not describe local CLI execution as a production deployment.

### Task 5: Publish the reviewed change

**Files:** only the claimed BET-389 write surfaces.

- [x] Review the final PR diff (7 paths) and confirm unrelated upstream changes are excluded from the PR comparison.
- [x] Selectively commit BET-389, push the isolated branch, and open draft PR #5771. User-approved non-rewriting origin/main integration resolved the ledger-only conflict (merge commit `701acf2`); the PR itself remains unmerged.
- [x] Do not merge the PR; separate user authorization is still required to satisfy the completion matrix.
