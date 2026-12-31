---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: KOS UI release source closure
bet_id: BET-Y2Q4-T10-441
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-31
---
# KOS UI release source closure

Bind only the existing declared Cockpit UI release source pin from 4780275a920a8d3bdcad477c4865cc05fa977f9c to 2fbc10d36c1864dde526d1f83923d1d7cf03a527. Child PR [#65](https://github.com/starlink-awaken/omostation-cockpit-ui/pull/65) and [main CI](https://github.com/starlink-awaken/omostation-cockpit-ui/actions/runs/52916787452) are reviewed engineering evidence. Exact child tree c5cdb3431fd0732247abf7a65b3f7ce43d75a136 was independently read back. Local and CI final full unit suites pass; no new dependency, project or writer.

T440 actual Chromium desktop and mobile checked the real KOS REST producer pinned at 1371ba15a382c83dbc68b690cc0da0573e7a1320 and Cockpit KOS proxy pinned at 4b6feeca98a76c5c9c13e144f4935dd9d66e318d with a disposable synthetic single-document index. The previous UI discarded the returned snippet. Candidate shows the snippet as text and canonical source reference, stacks the mobile card, keeps no-match separate from failure, and exposes no evidence-task button for no match. Test other application surfaces separately: the browser harness explicitly blocked out-of-scope requests, and did not create or dispatch any task. Do not treat this as full BFF readiness.

Use the existing native source materializer and read-only verifier for all declared exact source pins and required paths. No service installation, live data, actual task creation, production or VM changes, model invocation or formal L4 claim. The separately verified T431 guest has not migrated to this source composition. Keep task retry identity, explicit persistent state root, and lost-response reconciliation a later separate synthetic acceptance gate.
