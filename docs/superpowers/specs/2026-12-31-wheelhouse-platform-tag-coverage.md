---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Wheelhouse platform tag coverage
bet_id: BET-Y2Q4-T10-460
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-31
---
# Wheelhouse platform tag coverage

An x86_64 Linux CPython 3.13 designation alone cannot prove native wheel ABI or platform-tag compatibility, for example distribution-specific glibc versions. Keep byte/hash verification independent from compatibility. On the declared Linux CPython family, use the existing optional packaging tag API to intersect each exact wheel filename tag set with the running interpreter's supported tags. If unsupported target or mismatch, report explicit false; when tag API or supported set is unavailable, report NOT_MEASURED with null compatibility. No implicit download, dependency install or runtime activation. Malformed wheel filenames and mismatched target manifest labels are rejected. Count actual matches without treating them as installed package or runtime proof. The newly assembled T459 cold wheelhouse has 149/149 matched tags on the actual tested Linux interpreter, and distinct fixture tests cover supported, incompatible, missing tag API and target mismatch. Re-run existing hash validation tests and complete root CI. Creator L4 authorization, macOS execution, real deployment and runtime service readiness are excluded.
