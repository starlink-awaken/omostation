---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Cockpit static UI release source rebind
bet_id: BET-Y2Q4-T10-459
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-31
---
# Cockpit static UI release source rebind

The accepted Cockpit child PR #299 normal main merge 5355276c76ee8b27a80620a39487bcdbc88cb98b fixes public static resource serving. Its exact prior root pin is 4e693a08a231f16245e74ae9eb1f97c3b36e4840; atomically update only this root project pin and the source-bound dependency manifest. Other 15 source pins and the 165-record universal dependency lock remain byte-identical after independent uv lock --check --offline in full candidate composition. The rebuilt Cockpit wheel retains byte-identical distribution METADATA; all 148 unaffected prior wheels were independently SHA reverified and exactly reused. The new 149-wheel archive, initial-empty-cache offline installation, identical installed names/versions and dependency consistency are explicit evidence. Real installed candidate BFF no-lifespan readback: 49/49 routers loaded, all 111 static UI files returned exact bytes, health/missing APIs/missing assets/SPA deep links preserve their distinct semantics. Static UI source pin remains 873594d239e46884dc9e40ed080960b4a6ba3bd1; two frozen offline warmed-cache builds match byte-for-byte. Re-run exact dual source and dependency CI proofs and full shadow before merge and on main. No service lifecycle, real deployment, macOS execution, business-value or formal L4 promotion.

This engineering-only pending specification does not represent Creator L4 authorization.
