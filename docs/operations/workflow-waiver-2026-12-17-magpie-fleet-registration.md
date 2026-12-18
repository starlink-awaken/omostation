---
type: operations
status: active
lifecycle: entry
owner: governance-agent
created: 2026-12-17
last-reviewed: 2026-12-17
scope: workflow-requirement-iteration-waiver
---
# Workflow Waiver Record — Magpie Fleet candidate registration

## Reason

ADR-0203 requires a requirement-iteration workflow to bind a registered startable BET. The authoritative ledger currently contains 640 BETs, all done, and zero candidate BETs. The existing BETs closest to this work are completed and have unrelated write surfaces. The canonical runner therefore cannot start a bound workflow for this separately authorized project.

On 2026-12-17, the principal explicitly authorized drafting an automatically generated BET candidate command. The principal subsequently approved continuing project initialization after the registration gate was reported. This waiver records that narrow registration-and-design scope; it does not waive BET lint, candidate validation, workflow start/claims after registration, or any production safety gates.

## Authorized actions

- Add one T6-EVOLUTION BET candidate for creating the Magpie Fleet project skeleton and a deployment design specification.
- Create the linked accepted-status specification that constrains this BET to design/initialization and read-only validation.
- Start the normal project-doc-change workflow bound to the new BET and claim the exact write surfaces before creating the project files.
- Create a sanitized project skeleton, deployment manifest schema/examples without secrets, and a staged implementation/verification plan.
- Run ledger insertion dry-run, ledger lint, workflow verification, secret scans, and focused document validation.

## Boundaries

- No Magpie, MCP, provider, gateway-key, subscription, or OMLXC configuration changes.
- No deployment to any additional machine, no launchd/system service mutations, no remote-node authorization, and no model load/unload.
- No API keys, sign-in material, machine secrets, private user paths, raw local logs, or account identifiers in the project.
- No default gateway-key issuance or publication; per-machine credentials remain locally provisioned and manually authorized.
- No commit, push, PR, merge, or submodule-pointer change without separate authorization.
- The waiver expires when the new BET-bound workflow starts; implementation beyond the candidate's design-only scope requires a separate BET and approval.
