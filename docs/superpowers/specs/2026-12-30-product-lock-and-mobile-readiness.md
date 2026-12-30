---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Product dependency lock and mobile front-door readiness
bet_id: BET-Y2Q4-T10-400
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-30
---
# Product dependency lock and mobile front-door readiness

Principal requested independent deployability, product functionality, usability, observability and performance on 2026-12-30 09:22 China, with earlier explicit authorization to commit, push and merge verified work. Prior root #6282 merged at d542139a968dc693a22b9e68617dd7b32728f58e; actual clean exact-source composition of all declared repos, local Cockpit installation/build and browser navigation are source/front-door proof, not system runtime acceptance. KOS CLI for native spec search is unavailable in this checkout; prior T395/T398/T399 contracts, observed project-local state, committed lock requirements and actual CI are precedents.

Four independent child pull requests, exact reviewed bases rechecked before each write:

- Runtime `aabd6b5fd43dedc626e20aa318f006c86b34299e`: tracked uv.lock drift versus declared dependencies; update only lock metadata/resolution (croniter, openai), no runtime code or model activity.
- MetaOS `924b7d64cbe21161b0de1a0a569a4f0cd9a7d234` and Agora `d766c69a0198296ed34d6e509792bc8fd8f671ce`: tracked lock drift from pinned cross-repository dependency declarations; update only uv.lock using the complete reviewed source composition. No switching registries, unreviewed branch pins, optional dependency semantics changes or live service activation.
- Cockpit UI `40283f366fc77362a8af72d50ef90e07feeeeb9f`: correct skip link layout, narrow viewport navigation, menu open/close/Escape/focus, route navigation closure, title and status wrapping, accessible desktop default and explicit mobile test viewport. Reuse existing UI, no parallel front door. Do not commit generated partial dist/index.html, dist assets, package manager changes, production data or configuration.

Actual prior candidate evidence: three independent fresh `uv lock --check` and `uv sync --locked --no-dev` passes; runtime selected three tests rc0, MetaOS 90 passed, Agora 80 passed/264 skipped (explicit no full coverage). UI candidate targeted 37 passes, full 104 files / 929 passed / 3 skipped, frozen install and build successful; isolated 390 viewport menu, Escape and focus return, navigation close, full-width main, desktop render and UNKNOWN status. Root PASW claim exposes missing gitlinks; exact isolated child checkout composition may be used to run native workflow bootstrap and affected graph without fabricating native worker identity. User did not authorize production deployment or model launch; no T01/F4 mutation, no force push, no new dispatcher. Generated UI output remains untracked release output.

Acceptance: unique new native ledger entry and accepted spec, exact root/child base verification, scoped path claims, independent child diffs and test evidence, separate PRs with exact required workflow success and no newly introduced baseline regressions, merge only if exact branch/head/base and repository policy allow. Preserve upstream CI skips/warnings as such. Root registration may merge as pending, never imply BET DONE or all operational/value coverage. Remaining separate acceptance: explicit full product set and reproducible platform/toolchain/python dependency release input, off-host clean-room, actual Core services and deployment/rollback, graceful-vs-forced stop under benign in-flight request, worker identity and capability-level evidence.
