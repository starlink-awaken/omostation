---
type: operations
status: active
lifecycle: history
owner: governance-agent
created: 2026-12-03
last-reviewed: 2026-12-05
scope: workflow-requirement-iteration-waiver
---
# Workflow Waiver Record — BET-Y2Q4-T10-389 Registration and Scope Extension

## Reason

ADR-0203 requires a requirement-iteration run to bind a registered BET, while
`agent-workflow.py start --bet` rejects an unregistered BET. The previously completed
BET-Y2Q4-T10-383 explicitly excluded the remaining work-landed reference correction,
so it could not bind this separate parser fix. The normal cycle therefore had a registration
circularity for this exact task.

## Initial Explicit Authorization

On 2026-12-03, the user approved a one-time exception to register a separate BET and
then start its normally bound workflow. The initial implementation scope was limited to
recognizing GitHub pull-request URLs in `check-work-landed`, adding focused regression
tests, and verifying the existing merged PR #5553 evidence.

## Subsequent Scope Extension

On 2026-12-03, the user explicitly authorized revising the no-commit/no-push boundary
and then continuing with a selective commit, push, PR creation, and auditable operational
evidence. This extension does not authorize merging the PR. The completion matrix must
remain truthful: `merged_reachable_commit` cannot be recorded until a merge is separately
authorized and verified.

## Authorized Actions

- Register BET-389 and bind it to its accepted specification.
- Run the standard Bet workflow and claim the exact BET-389 write surfaces.
- Implement and verify the PR URL parser scoped to the workspace's `origin` repository; preserve existing bare PR and SHA semantics.
- Selectively commit only BET-389 changes, push the isolated branch, create a PR, and record
  current operational evidence in the BET-389 retro.

## Boundary

- Do not modify historical workflow-run YAML/JSON/evidence or synthesize historical authorization.
- Do not change governance-ratio policy, waivers, data inputs, or bin quota baselines.
- Do not delete scripts, touch BET-382, or alter completed BET-383/388 deliverables.
- Do not merge the PR without separate user authorization.
- The original registration-only waiver expired when the bound workflow started; the later
  scope extension is the sole authorization for publication actions listed above.
