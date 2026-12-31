---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Read-only Cockpit UI distribution check
bet_id: BET-Y2Q4-T10-461
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-31
---
# Read-only Cockpit UI distribution check

The root UI distribution judge currently invokes a build when assets are missing and treats absent source as a plain skip. Replace this with a read-only check using the existing product lifecycle asset-reference helper, honoring an explicitly selected UI distribution path. Implicit absent source is NOT_MEASURED; a materialized source or explicitly configured distribution with missing/invalid assets remains blocking FAIL. No build, dependency resolution, process launch or machine operations are invoked by the judge. Normalize its JSON contract in existing GaC policy regardless of policy source. The lifecycle build reference helper rejects symlink index/public mount roots/asset links, validates local icon references, retains principal JS requirements and preserves explicit backend-only logic. Existing fake-process lifecycle tests must remain green without executing any real service. Eight new fixture checks and actual prebuilt UI read-only PASS are source engineering evidence, not browser or runtime readiness.

Pending engineering-only acceptance; no operational or value authorization.
