---
schema: workflow-waiver/v1
status: completed
lifecycle: history
owner: governance-team
created: 2026-09-27
last-reviewed: 2026-09-27
title: One-time retrospective-scope registration waiver for BET-Y2Q4-T10-208
type: doc
---

schema_version: workflow-waiver/v1
waiver_id: WAIVER-2026-09-27-T10-208-RETRO-SCOPE
issued_at: 2026-09-27T13:46:45Z
issued_by: user-authorized-agent
authorization:
  user_reply: "授权"
  bounded_scope: One unbound project-doc-change start solely to register the mandatory
    retrospective path in BET-Y2Q4-T10-208.write_surfaces; all retrospective writing
    and closeout must then use a normal run bound to BET-Y2Q4-T10-208.
scope:
  run_id: 20260927T134645Z-project-doc-change-3a0e6816
  workflow: project-doc-change
  paths:
  - docs/plans/3y-bet-ledger.yaml
  - docs/operations/workflow-waiver-2026-09-27-frontmatter-accepted-spec-guard-retro-scope.md
reason: The existing BET WorkPacket does not include its required retrospective path,
  so the normal claim cannot write the retrospective until the BET's declared write
  surfaces are minimally expanded.
gate_bypass:
  env: AGCP_REQUIREMENT_ITERATION_GATE=0
  use: One process-scoped workflow start only; not permitted for claim, verification,
    compliance, closeout, implementation, or Git actions.
constraints:
- Add only .omo/_knowledge/retros/BET-Y2Q4-T10-208.md to the BET write_surfaces list.
- Preserve BET status, all other BET fields, accepted specification bytes and digest,
  T9-01 status/digest/retrospective conclusion, and all other entries.
- This waiver authorizes no implementation or retrospective edits.
- After registration, continue only with a normal run bound to BET-Y2Q4-T10-208.
expiry: Immediately after the authorized registration run closes.
