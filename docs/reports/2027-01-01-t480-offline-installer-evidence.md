---
schema: md/v1
type: report
status: draft
lifecycle: evidence
owner: governance-agent
last-reviewed: 2027-01-01
bet_id: BET-Y2Q4-T10-480
---

# BET-Y2Q4-T10-480 explicit offline installer candidate evidence

## Scope and engineering candidate

Owner-approved [T480 specification](../superpowers/specs/2026-12-31-explicit-offline-release-install.md), SHA-256 `4590fdc0b08798dd46a14745b083da34eb0e6d74a1e20fa570def3749114221b`, was registered in [PR #6317](https://github.com/starlink-awaken/omostation/pull/6317). Registration main `6230a05cae48ab000f54199ea52245244185fa6c` passed all 12 push CI workflows, with independently verified source and dependency artifacts. Registration is not implementation acceptance.

The candidate reuses the T469 source/dependency/UI authority and T475 passive HTTP verifier, creates a new canonical venv, checks original wheel member bytes and installed RECORD independently, detects cross-distribution file-ownership collisions, verifies the exact generated console scripts and persistent interpreter, and detaches the installer-private cache before final readback. It uses offline/no-index/require-hashes/copy mode and retains exclusive failure diagnostics. No external activation or host changes.

- Candidate script SHA-256 `53ac19e7d24d6cc07fc253d4d538534e490fa5644839a9ec7d8ecb9e3907c7c9`; regression test file SHA-256 `3f089ed0cfa683567b62d3b186a18ecf19f447ae2f68c476658b9cc5bc54340e`; original candidate aggregate patch SHA-256 `e142a8aab2351707811ec788c080a18383aca1c6e9bdc0f646292a6fc77904c8`.
- Actual local native BET verify: 22 tests passed, including strict Linux unprivileged CPython 3.13 / local uv one-wheel fixture; no skip. Synthetic companions are deliberately isolated. Additional cases distinguish shared directories from duplicate final files, reject even identical-byte conflicting ownership and RECORD aliases, and reject same-version substituted payload despite a rehashed RECORD.
- Actual local committed-range checks passed: three single-lane commits, zero violations, script registry validated; native exact five-file diff checks passed. Native verify receipt SHA-256 `a722077d79189b307c9b799ae350bc9e64a870f08b7e028f85135297c87d5eab`; lane proof `5d9ba63c67430346d3291d85ce03cc364c3befaaa389cfe74ad3dddbe4be908f`. The first work packet rejected the required retrospective path; the run was closed blocked rather than claiming completion, and the required evidence paths were registered in [PR #6318](https://github.com/starlink-awaken/omostation/pull/6318), merged with all PR checks passing. Remote implementation CI and final BET completion remain pending here.

## Actual isolated wrapper rehearsal

On 2027-01-01 the actual candidate wrapper, not the earlier manual preflight, installed the reviewed Linux x86_64 CPython 3.13.5 release candidate rooted at `31350a527171437b11bdac626fff9eb68814add5`, with reviewed wheelhouse manifest SHA-256 `60ec31c710cbc938ebcd581ef64bd3e1f073c5517dbf8746fa8f3f049e187522`. The source, dependency and static UI bindings were independently checked. The wrapper used actual cloud Python and uv executables, SHA-256 `889c603f0d17cb54060951bcf4c4f9b8c9ebd9e52b392c70209bbb9755d797d9` and `47c768c92ed361f861eb2dad29f78737499b32cb5c4580cbac094fcba02d68b4`.

- Verified 149 distributions and 15,642 owned installed files. Original wheel payload: 14,982 byte-identical members and one explicit script shebang transformation. Checked 15,493 installed RECORD hash/size entries plus 149 RECORD self entries, and 63 generated console commands. No conflicting or uncovered files accepted.
- Native passive smoke: HTTP 200 health, router health and deep link; HTTP 404 missing API and asset. 49 routes and 111 static files byte-matched. Lifespan not started. I/O fence scope is Python audit events only, not an OS/network isolation attestation.
- After detaching the private cache, the wrapper rechecked identity. Independent follow-up moved the disposable source, wheelhouse, UI and retained cache away temporarily, verified 15,493 RECORD hashes, 63 canonical console shebangs and base interpreter, then restored inputs for further engineering checks. No pre-existing installation was altered.
- Actual final wrapper receipt SHA-256 `413094f3797bc3be57eb5de41fcf8aa158dfdb080be61ce773395acbb0669479`; independent detachment receipt SHA-256 `1d50fedff57497d17cfd1e7b00b5867cff526ae3a2bf77cfb74d54a67bc459e8`. Preserved exact candidate and raw proof ZIP SHA-256 `ff790467265f8964f53bcdc4ba52eba730e3a0eb8a630ba43fcc35fd5a007099`; native committed-candidate proof ZIP `576803426d208a68183484c7ffdccc74752d6567967eacd56a091a23ad074f3a`.

## Evidence boundaries

This is a scoped cloud rehearsal of the installer and passive verification. It does not certify platform variants, production service activation, real task execution, uptime, formal L4 maturity, or business value. Runtime and production release flags are false. Remote implementation CI and final evidence matrix update must be checked before setting the BET done.
