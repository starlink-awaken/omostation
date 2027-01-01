---
schema: md/v1
type: report
status: completed
lifecycle: evidence
owner: governance-agent
last-reviewed: 2027-01-01
bet_id: BET-Y2Q4-T10-475
---

# BET-Y2Q4-T10-475 scoped passive installed-release verifier closeout

## Engineering evidence

- Merged delivery: [OMOStation PR #6312](https://github.com/starlink-awaken/omostation/pull/6312), main commit `31350a527171437b11bdac626fff9eb68814add5`. Independent ancestry comparison to reviewed main `04a3ddbbf9403585a92fa70e02be2c58fd3eff0c` returned ahead 5, behind 0, exact #6312 merge base. The native verifier Git blob `0e2cbff5f2a56fd7013a44bce59d7a8b25b50917` matched both commits and the actual isolated T499 fixture.
- Tests: [main Governance run 52959673300](https://github.com/starlink-awaken/omostation/actions/runs/52959673300), job 163969172156; all 13 push workflows successful, dedicated passive-install unit tests 7 passed, shadow 3732 passed, 170 skipped, 37 warnings, zero failed. Original source and dependency artifacts independently verified. This is engineering evidence, not deployment or runtime attestation.
- Diff: [base-to-merge comparison](https://github.com/starlink-awaken/omostation/compare/2d25506b056d014edddb982505d12221b290fd73...31350a527171437b11bdac626fff9eb68814add5). Passive verifier binds existing reviewed source, dependencies and UI identity and checks installed distributions, static bytes and ASGI routes without starting lifespan. Accepted specification SHA-256 `dc1b0d7500d65c07155977e8060fbfaa69eb67874d2e2dbc567dd558a8dea81f`.
- Rollback/fail-closed: actual T499 wrong reviewed UI manifest digest returned rc2 `UI_MANIFEST_DIGEST_MISMATCH` before destination creation. No existing installation was altered. The T479 isolated release-selection rollback receipt SHA `6beecae420b7fc42460ca999996709d35c4f507ea1753e1c61d636d68aeec236` separately preserves prior fixture hashes, not evidence of production cutover.

## Operational evidence — actual authorized cloud verifier use only

On January 1, 2027, fresh isolated Linux x86_64 CPython 3.13.5 with uv 0.13.15. Exact reviewed source archive, wheelhouse, UI and native tool hashes verified. A new venv was installed separately using offline, no-index, require-hashes inputs; the actual uv dependency check checked 149 packages and reported all compatible. The verifier itself did not install packages.

- Live canary: actual existing native passive verifier returned `PASSIVE_INSTALL_VERIFIED` for the exact #6312 pin. Observed 149 installed distributions, 49 routers, 111 static files byte matched, health/router-health/SPA deep link HTTP 200, missing API and asset HTTP 404. Background observation present; lifespan_started=false, runtime_verified=false, production_release=false. I/O fence scope was Python audit events only, not an OS or network sandbox attestation.
- Fresh receipt: actual T499 T475 evidence SHA `78f8ba0f5689e835e5ddf103347414e8bbe9af0a810ae065da96ab7bb9a07cb2`; proof ZIP SHA `c5ba43a520485a918a64fd61389530d8931ab960baf6b0e142043820148fa5f5`. Raw positive receipt SHA `60cc01fdc05ca31f4be9eca96550089f746b93e1874414ce54bd7b89eef2a965`, raw negative SHA `870753c0e51bb0ede5fe241cfa1f7e7093941f2d1f843b6f0808a25545f7bb95`. These direct records were rechecked from the archived evidence.
- Replay: two independent fresh smoke destinations returned byte-identical positive JSON, not two production instances. Archived source, wheelhouse and UI inputs remained unchanged.
- Cleanup: generated verifier and isolated install directories removed and confirmed absent; all five original input archives rehashed unchanged. No pre-existing state or real service affected.

The intended operation is scoped passive installed-release verification. This does not prove a service lifecycle, durable activation or rollback of portable venv paths, installed wheel file-byte provenance beyond the measured scope, live dispatch, production, formal L4 or user/business value. Value remains NOT_PROVEN.
