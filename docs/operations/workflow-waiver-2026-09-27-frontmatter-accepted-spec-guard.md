---
schema: md/v1
status: completed
lifecycle: governance
owner: governance-team
last-reviewed: 2026-09-27
type: ephemeral
---

# One-time workflow waiver — accepted-spec guard registration

- Authorization: the principal replied `授权，仅限上述登记阶段一次` to the request to start one unbound `project-doc-change` run solely to record this waiver and register/bind a new governance BET with its accepted spec.
- Authorized run: `20260927T120412Z-project-doc-change-5d6ab711` (`project-doc-change`, `governance-agent`).
- Scope: create this waiver, `BET-Y2Q4-T10-208`, and its accepted specification; insert the BET in `docs/plans/3y-bet-ledger.yaml` and verify the binding.
- Expiry: immediately when the authorized registration run closes. This waiver authorizes no implementation edits, subsequent unbound run, T9-01 mutation, or other workflow bypass.
- Follow-on requirement: implementation must use a normal workflow run bound to `BET-Y2Q4-T10-208` and claim its declared write surfaces before edits.
- Protected boundary: do not alter T9-01's status, accepted-spec digest, or existing retro conclusion.
