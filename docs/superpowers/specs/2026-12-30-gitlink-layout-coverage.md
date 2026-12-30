---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Honest Gitlink layout coverage and history regression
bet_id: BET-Y2Q4-T10-410
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-30
---
# Honest Gitlink layout coverage and history regression

Current committed root has declared detached projects and no Gitlinks. The pointer drift command emits an empty result and reports ALL ALIGNED; the old rewind regression assumes the last path-touching commit is a Gitlink rather than a removal. Both distort proof.

- Distinguish committed/selected index Gitlink scope from detached declarations by checked Git reads, never interpreting Git errors, malformed output, duplicate/unregistered paths or unresolved stages as a successful empty set. Emit one row per declared path, actual Gitlinks measured with the existing drift/strict semantics; detached declarations explicitly skip pointer comparison and never fetch or bump. Coverage counts identify selected HEAD/index, detached, actual, measured and unmeasured Gitlinks, with NOT_APPLICABLE/PARTIAL/MEASURED/INCOMPLETE and no claim of source-lock verification. Text cannot claim all aligned when no applicable or unmeasured Gitlink. Preserve existing JSON status enums and consumers. Fix/apply requires a genuine unchanged applicable Gitlink, not a detached path.
- Use real local parent/child Git fixtures for mixed layout, index-vs-HEAD, failure and no-clobber, and retain actual legacy pin semantics. Construct an actual child commit and parent Gitlink history followed by deletion; assert previous pointer is the last child object rather than the parent commit, plus absent history returns None. Do not weaken or skip an assertion to green. Wire the two suites as an explicit CI gate if not already blocking; existing strict, source closure, and full shadow tests remain unchanged.
- No real host/deployment/worker/PASW or overall L4 claim. Exact CI logs and proof, reduce the known historical shadow failures by the two named cases without adding failures.
