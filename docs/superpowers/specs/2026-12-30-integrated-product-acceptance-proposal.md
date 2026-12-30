---
schema: md/v1
type: ssot
status: draft
lifecycle: spec
owner: governance-team
created: 2026-12-30
last-reviewed: 2026-12-30
---
# Integrated product acceptance proposal

This is a draft engineering acceptance design, not a current state inventory, publication authorization, adoption decision, or a new control plane. "L4" here means a proposed product-maturity target, not the self layer specified in [layer-contract](../../layer-contract.yaml). External expansion remains subject to the existing decision in the governance repository. A release candidate cannot certify organizational or operational adoption by itself.

## Existing authorities

Use the workspace project and port registries, native release/source manifests and locked dependencies for code, topology, and build facts. OMO Task/Grant/Claim/Run and existing workflow/terminal records own governing task identity; dispatch remains with the existing dispatcher. External executors reference the native task and attempt rather than authoring a parallel task ledger. Node and service inventory, observation, and recovery evidence remain with the respective infrastructure owner. UI and knowledge indexes are read projections, not state-write authorities. Existing decision history and owner acceptance remain the authority for operational adoption. Refer to [the architecture](../../../ARCHITECTURE.md) and [document ownership contract](../../../.omo/standards/doc-ssot-contract.md), not another registry.

## Proposed acceptance gates

Each gate is a conjunction of its applicable assertions with exact scope and independent evidence. This table defines test requirements, not measured results or another status ledger.

| Gate | Prerequisites | Evidence required |
|---|---|---|
| E1 Source and release provenance | None | Exact root and external repository object IDs; supported platform matrix; lock and artifact digests; closed dependency graph; license/SBOM and supply-chain scan; reject missing or unverified source or artifacts. |
| E2 Reproducible engineering | E1 | Required CI run and job identity, actual execution and negative controls, baseline comparisons, explicit expected coverage and skipped/missing distinction. Compare performance under matched environment and fixture with preregistered budgets. |
| E3 Identity and authorization | E2 | Scoped credentials, least privilege, secret-free artifacts, authorization and revocation denials, principal and grant identity; distinguish valid transport authentication from business permission. |
| D1 Clean host install | E1–E3 | Fresh supported OS/architecture and state root, non-admin install, actual start/stop/restart/upgrade/uninstall, dependency and port conflict failure handling. Independent native host reproduction; untested platforms remain unmeasured. |
| D2 Usable interaction | D1 | CLI and applicable real browser interaction, API schema/identity, error/empty/loading states, pagination and accessibility; verify real business reads, not HTTP status alone. |
| D3 Upgrade and restore | D1 | Disposable state migration and rollback, verified backup and scratch restore, before/after state digest, fault injection and observed recovery objectives. Production recovery is separate. |
| I1 Governed task handoff | D1–D2 | Stable source/task/attempt/lease identity, exactly one accepted result, end-to-end native task/claim/result/readback; duplicate, stale, revoke, cancel, unknown outcome and late receipt refused or explicitly reconciled. |
| I2 Execution takeover | I1 | Preserve original attempt and evidence; verify old writer/lease stopped or fenced before new generation; no blind replay; independent receipt and recovery path. |
| I3 Routing and capacity | I1 | Independent jobs scheduled only into authorized capacity; disabled/empty/invalid configuration distinguished; identity-bound route, bounded retries, resource admission and negative control with no unauthorized model/tool invocation. |
| I4 Controlled interruption | I1, D3 | Request, delivery, completion and termination separated; drain, timeout, force and unknown distinguished; verified stop/recovery/rollback, no second execution after uncertain side effect. |
| O1 Observability | I1–I4 | Fresh typed readiness and component identity, observer/source/time/boot identity, expected coverage, unavailable and stale distinguished from observed down; only measured states represented. |
| O2 Service objectives | O1 | Owner, measured native uptime/latency/resource budgets, explicit sample window and denominator; missing data not counted as success; appropriately scoped notifications and readback. |
| O3 Operational recovery | O1, D3 | Real applicable non-production host recovery followed by specifically authorized operational verification. Runbook, backup custody, reversible rollout, capacity and independent review. |
| V1 Actual use | O1–O3 | Separately authorized real task and recipient evidence, adoption/use versus delivery, cost and failure/rework; measurable reduction in operator intervention; never manufacture acceptance. |
| G1 Authority integrity | Parallel | Original decision/receipt version and issuer scope, trustworthy anchor, revocation and freshness, evidence completeness. Preserve historical decisions; new evidence does not rewrite them. |
| G2 Operational owner acceptance | O1–O3, V1, G1 | Accountable owner, applicable service/recovery objectives, runbook, cost/capacity, genuine independent review and explicit authority acceptance according to existing governance. |
| G3 Maturity promotion | G2 | Existing maturity contract and formal governance decisions are conjunctive and unchanged; scope-specific explicitly authorized sign-off. No percentage or inferred grade. |

## Evidence semantics

Use the existing native evidence schemas and extend adapters only where necessary. A useful receipt binds an existing scope and gate to exact source/release digest, environment/host identity and profile, tool or task attempt, original time window, expected coverage, actual results, artifact hashes, relevant authority and independent reviewer. Case identity must be unique, expected and observed denominators reconcile, timestamps are timezone-aware and non-future, and expired/missing/mismatched evidence is not success. Report all failed/missing/skipped/invalid cases separately; no unmeasured mandatory assertion can become PASS. Do not copy raw secret or personal records into release evidence. Keep engineering, isolated deployment, operational, and value evidence separate; CI success cannot promote actual operations or final maturity. Preserve protected windows and existing owner approvals.

## Sequencing and non-goals

Register accepted slices through the existing BET, specifications, workflow claims, and each repository's normal CI and merge path; no additional task authority, release ledger or deployment agent is prescribed here. First close reproducible source and task/receipt integrity; then rehearse independent deployment and interop in disposable state; only after specific operational approval verify actual service use and adoption. No public hosting, multi-tenant activation, commercial transaction, production mutation, or higher authorization follows from this proposal.

Do not optimize PR count, test count, a dashboard score, or deployment count as a proxy for actual capability. Measure stable outcomes, operator effort, reliability, latency, scope and cost under the original contracts.
