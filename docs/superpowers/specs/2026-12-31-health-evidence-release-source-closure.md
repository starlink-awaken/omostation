---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Health evidence release source closure
bet_id: BET-Y2Q4-T10-450
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-31
---
# Health evidence release source closure

Bind the existing Cockpit and Cockpit UI release source pins together, with no other source, registry, dependency, deployment or workflow authority changes. Cockpit moves from 14725aced7546da9d0aed88c3775e7b0e958bf99 to 4e693a08a231f16245e74ae9eb1f97c3b36e4840 (exact tree df4c614b3132fd6fad8bd7963fad7d56c39c0924); UI moves from c2c41a9c58e0857a630b7f690278c14576427cd7 to 873594d239e46884dc9e40ed080960b4a6ba3bd1 (exact tree a8d48d4139632eabb9b711c0bd05fadae1a374cd). Both exact child main CI runs passed: [Cockpit](https://github.com/starlink-awaken/omostation-cockpit/actions/runs/52931733051) and [UI](https://github.com/starlink-awaken/omostation-cockpit-ui/actions/runs/52932220317).

T447 displays actual BFF router-load evidence separately from service/runtime readiness. T448 uses the configured mutable state root at call time for active queue counts, distinguishes unobserved/null from observed zero, uses complete observed L4 document coverage or labeled runtime ratio, and adds a mandatory health evidence regression to CI. T449 consumes that contract and hides stale or malformed metrics and legacy unobserved numeric sentinels. Actual selected producer plus desktop/mobile Chromium in a disposable synthetic probe harness observed queue A/B/missing/failure/recovery with numbers 2/0/N/A/N/A/2, HTTP 200/200/200/503/200, zero JavaScript errors and panel overflow. No actual operational service, production state or task action was invoked. All other browser API calls were blocked in the harness. This is read-only observation, not measured production health, L4 certification or user value.

Use the native source-only materializer, exact child checks, root source inventory and required CI without reducing existing gates. Retain inherited shadow and not-measured findings; full runtime deployment, guest upgrades, external execution and formal Creator authority remain separate acceptance gates.
