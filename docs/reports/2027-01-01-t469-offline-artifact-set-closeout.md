---
schema: md/v1
type: report
status: completed
lifecycle: evidence
owner: governance-agent
last-reviewed: 2027-01-01
bet_id: BET-Y2Q4-T10-469
---

# BET-Y2Q4-T10-469 scoped offline artifact-set verifier closeout

## Engineering evidence

- [PR #6311](https://github.com/starlink-awaken/omostation/pull/6311), merged main `2d25506b056d014edddb982505d12221b290fd73`; independently confirmed ancestor of subsequently reviewed main `0bd5c368f89d470a605fec50fe21e51b9c5e3d23`. The verifier Git blob `df2b5d1cb35d83e33d92d6cab88c3d7ca5fb8a3e` is identical on the engineering merge, the tested root `31350a527171437b11bdac626fff9eb68814add5`, and subsequently reviewed main.
- Tests: [main Governance run 52955758272](https://github.com/starlink-awaken/omostation/actions/runs/52955758272), job 163956213974; all 13 push workflows green, dedicated T469 six tests and T467 24 tests green; shadow 3725 passed, 170 skipped, 0 failed.
- Diff: [base-to-merge comparison](https://github.com/starlink-awaken/omostation/compare/feaf02c6d4e504b5eb5c05edf8905827c854c1fa...2d25506b056d014edddb982505d12221b290fd73). Composition of existing source-object restoration, bounded ZIP members, source/dependency and UI manifest authority, fresh destination and optional lock stage. Spec binding sha256:21109fa3396e736529e8a4860b505ad1f19d4341aca0324d8f4d1bb9c7728b19. No new source authority.
- Rollback/fail-closed: in the approved cloud fixture an incorrect reviewed UI archive SHA refused rc2 `ARCHIVE_DIGEST_MISMATCH`, destination absent. No existing tree overwritten. Original inputs preserved. Prior actual T479 isolated upgrade/rollback tool receipt SHA `6beecae420b7fc42460ca999996709d35c4f507ea1753e1c61d636d68aeec236` supports old inventory preservation, not production runtime.

## Operational evidence — actual authorized cloud verifier use

2027-01-01, fresh Linux x86_64 CPython 3.13.5 cloud temporary directory. Original reviewed source/wheelhouse/UI archive SHA checked before execution, all native tools byte-verified.

- Live canary: actual one-command fresh restore exact root31350a, source closure all16, all149 wheel hashes/tags matched and 111 UI files matched, `ARTIFACTS_VERIFIED` and `LOCK_STAGED`, no install/runtime.
- Fresh direct receipt: T499 T469 JSON SHA `a04082768fa474b3b2bc2f86b596e1523e5455b5570cf4f416924bcd43fa902d`. Proof archive SHA `c5ba43a520485a918a64fd61389530d8931ab960baf6b0e142043820148fa5f5`. Includes raw negative and two positive results and exact input hashes.
- Replay: two separately created fresh destinations produced byte-identical positive JSON. Wrong outer digest negative returned rc2 and never created a destination.
- Cleanup: both generated artifact destinations removed after approved next passive test (T475), verified absent; input archive digests unchanged. No existing project state replaced or removed.

The operation is transport verification only. It is not an installation, service lifecycle, live dispatch, production release, user value, or formal L4. Value remains NOT_PROVEN.
