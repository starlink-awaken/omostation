---
schema: md/v1
type: report
status: active
lifecycle: evidence
owner: governance-agent
last-reviewed: 2027-01-01
bet_id: BET-Y2Q4-T10-481
---

# BET-Y2Q4-T10-481 Kairon release composition evidence

## Accepted scope

The [accepted specification](../superpowers/specs/2027-01-01-kairon-release-rebind.md)
was registered in [PR #6322](https://github.com/starlink-awaken/omostation/pull/6322),
merged at `abf259e7b2b70e35e2d7306ff6893e7ca4dc1adf`. Registration PR CI passed 11/11;
the superseding independent Panorama root
`29fa39936f29d13f913597195da4201c9647cae8` passed 11/11 main workflows
([Governance run 53136681392, attempt 2](https://github.com/starlink-awaken/omostation/actions/runs/53136681392)),
including 3780 passed, 170 skipped, 37 warnings and no test failures. Its source
and dependency proof archives were independently hash-verified against the exact root,
all sixteen pins, and the reviewed lock. Two earlier interrupted main Governance
attempts were recorded as cancelled, not as completed or waived. The separate
[PR #6321](https://github.com/starlink-awaken/omostation/pull/6321) corrected only
the finite dry-run gate timeout budget while preserving all failure semantics.

## Source and dependency identity

Only `projects/knowledge/kairon` moves from
`1371ba15a382c83dbc68b690cc0da0573e7a1320` to
`17e3d21d2c5c8fc4b6d442ae5d23b8bd1c8a2697` ([Kairon #117](https://github.com/starlink-awaken/kairon/pull/117));
the other fifteen source pins are byte-for-byte unchanged. The new source lock is
SHA-256 `60a4cc3578a3d4e7c42116b0c8bc8cca464b2c09ead5a4d5a1577f276d3301e8`.
The independently rebuilt four Kairon local wheels retain the old bytes for eidos,
kairon-observability and kairon-utils; only KOS 2.0.0 changes from SHA-256
`7881694e07cd5418d7723ff9b7d6b58243c28d905b95c543fc133f54f6a95934` to
`802a876c0be70caeeaa2531f0bade9c82bc9e89009b7e0320d30a3f05a96a6e8`.
Build/resolver proof archive SHA-256
`3eea24c651d3d2f9992cb27fe0e3cbf022e17092d30c0072015937f35e9af329`.
The fresh unseeded resolver's unrelated version drift was rejected; the actual
reviewed seeded offline resolution and hash export were byte-identical to the
previous universal lock (165 records; SHA-256
`837880a85a6996fd41d5b7ddf6d27da7bc4402076bbf648d61fb45c2cf49711d`)
and requirements (SHA-256
`9055be5b03722464af0edc0ca3f3f92b80c638cc2ae30633b68d133d590c026e`).
No unrelated registry dependency was upgraded or downgraded.

The new wheelhouse archive is SHA-256
`47f05e20f793477f0f7065476d0c39cb2c6d4e7b519afd1e229b8ad389413b51`;
its manifest is `753f2e53d6f48ef92ba100e464d310952b1eafdf436a2ac961de6b9e71839058`.
The other 145 wheels are unchanged. The UI archive SHA-256 is
`cb1fdba5b81366c210c9db77bab10f841a84bc29af6b33f3156edf40a0869a30`,
manifest `8c5fc3620fcf27b617947d6c40ee3dc20694de768cafa706a67184570fc9da64`.
The unchanged UI source pin, tree, Bun lock, package manifest and all file bytes
were independently verified and rebound, not freshly built. Prior release
observations in the manifest are explicitly historical.

## Actual isolated candidate operation

The root candidate before this report/retro is
`835c7a45f4ab82c75e833929240229decbcc212b`
(tree `b4ce851d0181911706100a5c1b3933ed766060c7`).
The native public-authority source materializer produced 16 exact child repos and
source receipt, then native transport packed 17 repositories (including root);
source archive SHA-256 `94fdc562d121479d356a447e87cbeeb4085f3875ad1f4b1be3ca36a6017d3956`.
Restored into a fresh directory with the archive and root digest bound; raw
restore receipt SHA-256 `3510124f55eb9649f45a407aef8af134cae569da955005bec61aa7be2a24e0ae`.

Actual T480 canonical offline wrapper on cloud Linux x86_64 CPython 3.13.5 and
uv 0.13.15 returned OFFLINE_INSTALL_VERIFIED. Raw receipt SHA-256
`0c42c3fd2fec3bcc6b8f1dbddbffd9adb2e80f040a1508001cdc074a9d06acb3`.
It installed 149 distributions; verified 15,643 owned files, 14,983
byte-identical wheel payload files and one explicit script shebang transform,
15,494 installed RECORD digests/size checks, 149 RECORD self rows, and 63 console
entries. Passive API health, router health and SPA deep link HTTP 200, missing API
and static asset HTTP 404, 49 routes and 111 static files matched. No lifespan
was started, runtime_verified=false, external I/O fence scope is Python audit
events only. This is not a production deployment.

The exact Kairon synthetic PDF contract suite ran against installed KOS, not an
editable checkout: 8/8 passed. It covers success, unavailable parser, blank and
malformed PDF, preservation of good body/fingerprint/FTS, named retry, legacy
preview and maintenance/KEMS semantics. No real database, OCR or model calls.
Test file SHA-256 `7e24ab8dbf2bc34ecca6a4505fd054ccfefcc5cb8790465c8d1847d431a359ee`;
raw test log SHA-256 `6e252e7858f894c4eb6f3da0f4335787ed5b9dd016af685ea6a4b008842b9f77`.

Swapping only the prior same-version KOS wheel into a disposable copy of the
new wheelhouse was refused before creating a venv or success receipt (rc2,
artifact_verification, underlying WHEELHOUSE_FILE_MISSING_OR_WRONG_SIZE).
Actual failure SHA-256
`7a5a017d5842d951d0c77dd89b587a6b9cabfd47c3d46d6c0216b73c7922236d`. The raw proof archive retains the exact failure and output. The accepted installation receipt remained unchanged.

After the PDF tests, independent verification with source, wheelhouse, UI and
retained cache detached again matched all 15,494 RECORD hashes, 149 self rows
and the canonical interpreter/KOS origin. Detachment receipt SHA-256
`6dcf8ce276d1a2e922d37db7f88853dca18f7596a6c96d78da9c53bc8497ac8d`.
Only the generated positive/negative install roots, old-wheel control copy and
PDF fixture directories were removed. Original archive digests remained unchanged.
Cleanup receipt SHA-256 `60040dcf812e1d6911754c50b971e8931f8ba48003e88a8f1fcdd705dc1d6b42`.
The complete captured candidate operation proof ZIP is
`584e242d3a42a9a9687e0013173bdc29e2cf4f24f1747d1c71bea3400aaee3aa`.
Earlier independent installed wheel/PDF proof ZIP SHA-256
`aed54d1a7f426ae780aee782dbc2f5d7802acaada692c92d66febce4e06d8944`.

## Remaining acceptance

Native scoped regression tests passed in the first verify (57 tests, strict
Linux configuration); D0 remained pending until this evidence report and retro
were prepared. Full native verify and closeout, exact PR CI/source and dependency
proof, and actual merged-root cold wrapper replay remain required before the
ledger can be closed. The scope is the reviewed isolated Linux installer and
synthetic PDF contract only. Production, actual tasks, service uptime, other
platforms, value and formal L4 remain unproven.
