---
schema: md/v1
type: report
status: completed
lifecycle: evidence
owner: governance-agent
last-reviewed: 2027-01-01
bet_id: BET-Y2Q4-T10-480
---

# BET-Y2Q4-T10-480 explicit offline installer scoped closeout evidence

## Scope and engineering candidate

Owner-approved [T480 specification](../superpowers/specs/2026-12-31-explicit-offline-release-install.md), SHA-256 `4590fdc0b08798dd46a14745b083da34eb0e6d74a1e20fa570def3749114221b`, was registered in [PR #6317](https://github.com/starlink-awaken/omostation/pull/6317). Registration main `6230a05cae48ab000f54199ea52245244185fa6c` passed all 12 push CI workflows, with independently verified source and dependency artifacts. Registration is not implementation acceptance.

The candidate reuses the T469 source/dependency/UI authority and T475 passive HTTP verifier, creates a new canonical venv, checks original wheel member bytes and installed RECORD independently, detects cross-distribution file-ownership collisions, verifies the exact generated console scripts and persistent interpreter, and detaches the installer-private cache before final readback. It uses offline/no-index/require-hashes/copy mode and retains exclusive failure diagnostics. No external activation or host changes.

- Candidate script SHA-256 `53ac19e7d24d6cc07fc253d4d538534e490fa5644839a9ec7d8ecb9e3907c7c9`; regression test file SHA-256 `3f089ed0cfa683567b62d3b186a18ecf19f447ae2f68c476658b9cc5bc54340e`; original candidate aggregate patch SHA-256 `e142a8aab2351707811ec788c080a18383aca1c6e9bdc0f646292a6fc77904c8`.
- Actual local native BET verify: 22 tests passed, including strict Linux unprivileged CPython 3.13 / local uv one-wheel fixture; no skip. Synthetic companions are deliberately isolated. Additional cases distinguish shared directories from duplicate final files, reject even identical-byte conflicting ownership and RECORD aliases, and reject same-version substituted payload despite a rehashed RECORD.
- Actual local committed-range checks passed: three single-lane commits, zero violations, script registry validated; native exact five-file diff checks passed. Native verify receipt SHA-256 `a722077d79189b307c9b799ae350bc9e64a870f08b7e028f85135297c87d5eab`; lane proof `5d9ba63c67430346d3291d85ce03cc364c3befaaa389cfe74ad3dddbe4be908f`. The first work packet rejected the required retrospective path; the run was closed blocked rather than claiming completion, and the required evidence paths were registered in [PR #6318](https://github.com/starlink-awaken/omostation/pull/6318), merged with all PR checks passing. The implementation merged in [PR #6319](https://github.com/starlink-awaken/omostation/pull/6319); final main CI and evidence closure are recorded below.

## Actual isolated wrapper rehearsal

On 2027-01-01 the actual candidate wrapper, not the earlier manual preflight, installed the reviewed Linux x86_64 CPython 3.13.5 release candidate rooted at `31350a527171437b11bdac626fff9eb68814add5`, with reviewed wheelhouse manifest SHA-256 `60ec31c710cbc938ebcd581ef64bd3e1f073c5517dbf8746fa8f3f049e187522`. The source, dependency and static UI bindings were independently checked. The wrapper used actual cloud Python and uv executables, SHA-256 `889c603f0d17cb54060951bcf4c4f9b8c9ebd9e52b392c70209bbb9755d797d9` and `47c768c92ed361f861eb2dad29f78737499b32cb5c4580cbac094fcba02d68b4`.

- Verified 149 distributions and 15,642 owned installed files. Original wheel payload: 14,982 byte-identical members and one explicit script shebang transformation. Checked 15,493 installed RECORD hash/size entries plus 149 RECORD self entries, and 63 generated console commands. No conflicting or uncovered files accepted.
- Native passive smoke: HTTP 200 health, router health and deep link; HTTP 404 missing API and asset. 49 routes and 111 static files byte-matched. Lifespan not started. I/O fence scope is Python audit events only, not an OS/network isolation attestation.
- After detaching the private cache, the wrapper rechecked identity. Independent follow-up moved the disposable source, wheelhouse, UI and retained cache away temporarily, verified 15,493 RECORD hashes, 63 canonical console shebangs and base interpreter, then restored inputs for further engineering checks. No pre-existing installation was altered.
- Actual final wrapper receipt SHA-256 `413094f3797bc3be57eb5de41fcf8aa158dfdb080be61ce773395acbb0669479`; independent detachment receipt SHA-256 `1d50fedff57497d17cfd1e7b00b5867cff526ae3a2bf77cfb74d54a67bc459e8`. Preserved exact candidate and raw proof ZIP SHA-256 `ff790467265f8964f53bcdc4ba52eba730e3a0eb8a630ba43fcc35fd5a007099`; native committed-candidate proof ZIP `576803426d208a68183484c7ffdccc74752d6567967eacd56a091a23ad074f3a`.

## Evidence boundaries

This is a scoped cloud rehearsal of the installer and passive verification. It does not certify platform variants, production service activation, real task execution, uptime, formal L4 maturity, or business value. Runtime and production release flags are false. The evidence matrix is limited to engineering delivery and the actual isolated installer operation; value remains NOT_PROVEN.

## Merged implementation and CI

- Implementation [PR #6319](https://github.com/starlink-awaken/omostation/pull/6319) merged into `bacfc9abb8aaec9b49eb8288868b4593d32c2cf3`, exact tree `ffa87b4552998784f3690a1345fece68aced0643`. Seven changed files were independently read back with matching blob identities; the exact installed wrapper and test bytes match the earlier actual receipt. [Diff](https://github.com/starlink-awaken/omostation/compare/f8447acdc6504816a43ac181a099483fa7edd3c1...bacfc9abb8aaec9b49eb8288868b4593d32c2cf3).
- [PR Governance run 53108934787](https://github.com/starlink-awaken/omostation/actions/runs/53108934787) job 164458288368: all 12 PR workflows succeeded, strict Linux case 22 passed, no skip, shadow 3760 passed / 170 skipped / 37 warnings / zero failures. Independently verified source artifact 18389008977 SHA-256 `715cf56379e248c9431e2a246546931c4343ba84dc2422bce15b95505ce98b3a` and dependency artifact 18388989069 SHA-256 `a4de64753b2dc2bb960cb2d70427ca1f01b2695562236c6838ec4027e2c5d401`. Both verify exact source and lock binding, not runtime.
- Native delivery run `20270101T073846Z-bet-execution-94f271f0` passed 5/5 exact file-surface checks, strict BET 22/22 and D0 checks, and completed native closeout with the required retrospective. Verify SHA `b15522370149f9dc2b76b36ff5cdd179a90275b13d9b563cebe80bd48c4a85e9`, closeout SHA `19c80385b88f955f7c3e81ccc34869f2e5288845b75def947fd21db8dc22edd3`.
- [Main Governance run 53110974099](https://github.com/starlink-awaken/omostation/actions/runs/53110974099) job 164464612105: all 13 main workflows succeeded; dedicated strict Linux tests 22 passed with no skip, shadow 3760 passed / 170 skipped / 37 warnings / zero failed. Independently verified main source artifact 18389762711 SHA-256 `d45ffbab5ef368849dff59aac27992738b18840d7499ff8f2ff5c03e7dbf1c5b` and dependency artifact 18390430870 SHA-256 `7d283ed60f5e1317adba8c31b54bd3912791ee94d7440ab7582fe7ddcac4fb4b`; exact merged root, all 16 source pins, zero path gaps, 149 registry plus 16 local lock entries. Source/lock staging is not a runtime attestation.

## Exact merged wrapper replay, negative controls and cleanup

A fresh isolated cloud rehearsal executed the exact merged installer against the same reviewed source/wheelhouse/UI inputs, using the independently reviewed tool hashes. Actual replica outcome `OFFLINE_INSTALL_VERIFIED` with 149 distributions, 15,642 owned installed files, 14,982 original byte matches plus one expected rewrite, 15,493 RECORD hashes, 63 console scripts; 49 passive routes and 111 static byte matches. Raw receipt SHA-256 `dbe331a4a6ec8eba4314dcfca0e612b018bf5109f23db3dd1f27d446abd46b6f`. Entire semantic receipt matched the prior final exact-code receipt after normalizing only the distinct canonical venv path prefix, normalized SHA-256 `988ceac3b7e31b7947207f03bc824b0b85db341484ef9b45687cfc6c83b94499`. Replay summary SHA-256 `a953fca21e93ee729cf1c6ca4c8cabc1f16cf31479f43f60d0e25ceb83d20ac6`.

Actual negative control: intentionally wrong reviewed UI digest returned rc2, companion `UI_MANIFEST_DIGEST_MISMATCH`, installer failure at artifact verification, no venv or success receipt; failure SHA `7a5a017d5842d951d0c77dd89b587a6b9cabfd47c3d46d6c0216b73c7922236d`. Intentionally retrying the already-created *disposable* destination was refused as `DESTINATION_NOT_NEW`, original success receipt unchanged; negative SHA `b9a68f75aecaad64e8fcce0c0917768432152b9ee907c6c5ddaec00e5eb87c17`. No active selector or existing user environment was changed; this is fail-closed, not a production rollback trial.

After copying actual logs and receipts, the test harness removed only the new positive/negative installation fixture directories and extracted replay wheelhouse; all three authoritative archive SHA-256 values remained unchanged. Private source/UI for native governance checks retained. Cleanup receipt SHA `94ad8587500dd44ab40e3747b8028ab6d6b2c8887aceeb5ff88f3e9997cbf18d`; raw evidence bundle SHA `1d2096a5d97ca652fe01a248c74a97ef5b7d8932f2942c52e115e9c31775a47a`. Negative logs preserved. This confirms actual scoped installation, no host or service/runtime activation, no formal L4 or business value certification.
