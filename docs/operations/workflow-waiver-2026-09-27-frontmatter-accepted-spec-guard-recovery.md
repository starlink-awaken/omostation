---
schema: workflow-waiver/v1
status: completed
lifecycle: history
owner: governance-team
created: 2026-09-27
last-reviewed: 2026-09-27
title: One-time latest-main recovery registration waiver for BET-Y2Q4-T10-208
type: doc
---

schema_version: workflow-waiver/v1
waiver_id: WAIVER-2026-09-27-T10-208-RECOVERY
issued_at: 2026-09-27T12:57:05Z
issued_by: user-authorized-agent
authorization:
  user_reply: "授权"
  bounded_scope: The user approved the immediately preceding request to issue one new,
    one-time waiver solely to restore the already accepted BET and specification onto
    the latest-main successor, preserve the specification's exact bytes and binding,
    and leave T9-01 unchanged; the follow-on implementation must use the normal
    workflow bound to this BET.
scope:
  run_id: 20260927T125523Z-project-doc-change-b245ada3
  workflow: project-doc-change
  paths:
  - docs/operations/workflow-waiver-2026-09-27-frontmatter-accepted-spec-guard.md
  - docs/operations/workflow-waiver-2026-09-27-frontmatter-accepted-spec-guard-recovery.md
  - docs/plans/3y-bet-ledger.yaml
  - docs/superpowers/specs/2026-09-27-frontmatter-accepted-spec-digest-guard.md
reason: The prior registration existed only on a stale, uncommitted worktree; the current
  latest-main baseline lacks BET-Y2Q4-T10-208, so a normal bound implementation run cannot
  start until the existing registration is safely restored.
gate_bypass:
  env: AGCP_REQUIREMENT_ITERATION_GATE=0
  use: One process-scoped workflow start only; the environment override is not permitted
    for claim, verification, compliance, closeout, implementation, or any Git action.
constraints:
- Preserve the accepted specification bytes exactly; required SHA-256 is
  c03cd1cce07954d02c46a9e65b4733abb2a76e28d32580922f262d38c1eda9c0.
- Insert the existing BET entry once using ledger-safe-insert.py against the execution-time
  latest ledger; do not alter its status, accepted specification binding/digest, or retro.
- Do not change T9-01 status, accepted digest, or existing retrospective conclusion.
- This waiver authorizes no implementation edits and no further unbound workflow start.
- After registration, the implementation must start and claim a normal workflow bound to
  BET-Y2Q4-T10-208.
expiry: Immediately after the authorized registration run closes.
