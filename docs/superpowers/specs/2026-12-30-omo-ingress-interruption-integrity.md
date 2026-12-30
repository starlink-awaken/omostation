---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: OMO planned task ingress interruption integrity
bet_id: BET-Y2Q4-T10-404
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-30
---
# OMO planned task ingress interruption integrity

Owner requested commercial-grade integrated OMOStation L4 deployment capability and Work-Agent/Fleet Ops collaboration on 2026-12-30 11:52 China; verified commit and merge authorized earlier. Existing OMO task broker remains the sole task authority. On exact OMO main 0400424ae255320718e2b3d2f63d0254a3930b8d, isolated artifact-write failure left a task YAML without an artifact. Equal payload retry incorrectly reported success and a new ID with the same source_ref produced a second task. This is synthetic proof, not a production incident.

- Under the existing broker lock, reject source identity contradictions and reserve the original task identity even if registry publication was interrupted. For missing source index, check the existing task lifecycle and original creation artifacts, plus registry ID entries. Never create another task for a source already recorded; return explicit original ID(s) for reconciliation. No second task authority.
- Exact existing planned payload can be acknowledged only with matching registry identity, creation artifact and native audit, trail and mutation evidence. Do not create retrospective evidence or silently recreate registry at retry; incomplete or inconsistent records fail closed with stable task ID and operator reconciliation guidance. Registry publication follows native evidence writes for new creation. An already-lifecycle-moved task, orphan registry or creation artifact is not treated as a new task.
- Tests use disposable state; inject failure at artifact, audit, trail, mutation and registry boundaries, verify same-ID and new-ID retries, legacy partially registered records, source conflicts, exact successful replay with unchanged evidence, and concurrent calls. No production, worker dispatch, protected hosts, new control-plane or outcome inference. Recovery beyond fail-closed detection requires explicit evidence-based reconciliation.
- Required CI, independent exact tree readback and baseline comparison before engineering merge. No operational/value/L4 or BET DONE claim; World Genesis maturity gates unchanged.
