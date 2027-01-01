---
schema: md/v1
type: report
status: completed
lifecycle: evidence
owner: governance-agent
last-reviewed: 2027-01-01
bet_id: BET-Y2Q4-T10-467
---

# BET-Y2Q4-T10-467 scoped static UI artifact verification closeout

## Engineering evidence

- Merged delivery: [OMOStation PR #6311](https://github.com/starlink-awaken/omostation/pull/6311), main commit `2d25506b056d014edddb982505d12221b290fd73`. Independently compare this commit to subsequently reviewed main `0bd5c368f89d470a605fec50fe21e51b9c5e3d23`: ahead 8, behind 0, merge base exact #6311 merge. Native verifier Git blob `efa823a5e63a39a43156b726a908ab76d43c5d67` identical on #6311 merge, tested release `31350a527171437b11bdac626fff9eb68814add5`, and subsequently reviewed main. No extrapolation to changed release inputs.
- Tests: [main Governance run 52955758272](https://github.com/starlink-awaken/omostation/actions/runs/52955758272), job 163956213974, 13/13 push workflows successful; dedicated Cockpit release dependency staging and offline verification steps successful, including 24 T467 and six T469 tests; shadow 3725 passed, 170 skipped, zero failed. Original compiler/linter/CI reports are linked, not restated as runtime proof.
- Diff: [base-to-merge comparison](https://github.com/starlink-awaken/omostation/compare/feaf02c6d4e504b5eb5c05edf8905827c854c1fa...2d25506b056d014edddb982505d12221b290fd73). Existing source and dependency authority extended with reviewed manifest digest, source lock, UI pin/tree, exact file coverage and SHA, plus native register/test files. Spec binding remains sha256:df891890cf177f879e66f7ba6455d67cf4476ed9f11d256f94a7d92276d06f24.
- Rollback: actual cloud canary used an older independently hash-consistent 111-file static UI artifact; passing its own exact reviewed digest failed before dependency lock staging with `UI_SOURCE_BINDING_MISMATCH`, rc2 and no uv.lock created. Correct artifact then verified and staged exactly. The prior T479 isolated guest release-selection rollback retains old inventory and old raw/logical fixture bytes, receipt SHA `6beecae420b7fc42460ca999996709d35c4f507ea1753e1c61d636d68aeec236`. This is tool-level refusal/preservation, not production cutover.

## Operational evidence — actual authorized cloud verifier use only

2027-01-01, fresh cloud Linux x86_64 CPython 3.13.5, packaged source/dependency/UI and native helper SHA verified before use. No user VM, service start, personal database, actual worker, model or production change.

- Live canary: fixed #6312 artifact set; existing exact native T467 implementation, 16 pinned sources, 149 locked wheel artifacts and actual platform tags verified, 111 canonical static files matched; staged dependency SHA `837880a85a6996fd41d5b7ddf6d27da7bc4402076bbf648d61fb45c2cf49711d`.
- Fresh receipt: T499 direct JSON receipt SHA `d074b7cda4240a2e1f20ffbb142a86c107e9717964aa1344190b8255b9d91dc8`. Proof archive SHA `c5ba43a520485a918a64fd61389530d8931ab960baf6b0e142043820148fa5f5`; preserved original raw receipts, exact input hashes and CLI output.
- Replay: independent second native invocation read the same selected package, produced byte-identical positive JSON and matched staged lock SHA; separate negative source-mismatched UI refused before staging.
- Cleanup: removed only generated temporary T467 cloud directory, verified absent; all five original input archives rechecked equal their initial SHA-256. No pre-existing workspace or user data removed.

## Boundaries

The tool's intended operation is static artifact validation and optional local lock staging. Operational proof is this actual isolated operation, not an application lifecycle, build reproducibility, browser test, production, value, or formal L4. Value remains NOT_PROVEN. The earlier blocked governance review was preserved when independent replay/cleanup evidence was missing; only the user-approved isolated supplement resolved those gaps.
