---
schema: md/v1
type: report
status: completed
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

## Merged implementation and exact CI

[T481 implementation PR #6323](https://github.com/starlink-awaken/omostation/pull/6323)
merged at `d14c867a8812d4bd5c83445f2b2e61ea33e6a596`, exact tree
`038a7868d748d2d21abdb431d8896b1444ddd964`.
All five changed blobs were independently read back from that merged commit.
The universal lock/requirements remained the reviewed byte-identical artifacts.
Native BET verification passed 57 tests in strict Linux configuration and all
ten D0 paths; native diff verification and closeout both passed all four
required checks. Native implementation acceptance archive SHA-256
`0b65fd21b5c8287fe6d47368abae4ba37998fc63bb53c85ab9873cebf6b7beb7`.
Native verify receipt `0521321ee0176f46d22876b80664f178095b1e769ed9b70256c4955baead5a11`;
closeout receipt `5228e6153922d499203d0ae7d7fd0c11055a2df201dd56f944e868375a7fd5ab`.

- [PR Governance run 53139684262](https://github.com/starlink-awaken/omostation/actions/runs/53139684262):
  12/12 PR workflows, 3780 passed, 170 skipped, 37 warnings, zero failed.
  Independently verified source artifact 18400554253 SHA-256
  `c8f403408bd882489e32278da6074cd3abb507f79a3ae8a9d0eac44e51f1ec25`
  and dependency artifact 18401482058 SHA-256
  `1e1a6d79678d4179486cb6810aa12e630412b95cccaabff289927bffdff31018`.
- [Main Governance run 53141005782](https://github.com/starlink-awaken/omostation/actions/runs/53141005782):
  exact merged root 13/13 push workflows, 3780 passed, 170 skipped,
  37 warnings, zero failed. Independently verified source artifact 18402326079
  SHA-256 `9ebfc0f8f24256d76ce0301f92d2cd76721fa932f52ac7f59c4acbd0f864b96c`
  and dependency artifact 18401488214 SHA-256
  `147d1a030f2945fb689dbf5cebd9ef7bc0a2b68f1d123e159cb9349e777b3fd5`.
  Both dual proofs bind the exact new source lock and all 16 matching clean
  repo pins, zero source-path gaps, 165/149/16 dependency records; CI dependency
  staging is not runtime or installation proof.

## Actual exact merged-root replay and disposition

On the exact merged root, native materialization/transport produced a new
source archive rooted at `d14c867a8812d4bd5c83445f2b2e61ea33e6a596`
(17 repositories, archive SHA-256
`9d6b8b0840f97aa1786fb2202c628c3cbf847bff2f75ef2fd5beb9bdc194eb55`).
The canonical T480 cold wrapper installed from the new reviewed wheelhouse
and UI. Actual raw receipt SHA-256
`77014f3e4e6e1fffecc7865e6a18d20ea25926e889f426c9e8813c892abc2fb8`.
All installed-file identity fields match the earlier candidate operation;
passive-smoke fields are equal excluding the explicitly different root pin.
The full raw receipts are not identical. Scoped semantic replay receipt
`2cf1b938312c6e0c685ee9d0e3d8e59583a43a4a8d800c2e8026797373e31cf6`.
Actual Linux installation: 149 distributions, 15,643 owned files, 14,983
exact original payload member bytes and one shebang transform, 15,494 RECORD
hashes, 149 self rows and 63 console commands; 49 passive routes, 111 static
files, health/router/SPA HTTP 200 and missing route/asset HTTP 404. Lifespan
not started, runtime and production flags false.

Exact installed KOS synthetic PDF suite 8/8 again:
SHA-256 `fe873db4da52a1e42a86244cbfba60d0d04cf237b29dc86b9fc65a743e4671ee`.
Old identical-version KOS bytes rejected before installation/receipt (rc2,
artifact_verification, underlying WHEELHOUSE_FILE_MISSING_OR_WRONG_SIZE);
failure receipt `7a5a017d5842d951d0c77dd89b587a6b9cabfd47c3d46d6c0216b73c7922236d`,
positive receipt unchanged. Independent readback after all PDF tests while
source/UI/wheelhouse/cache were detached verified 15,494 RECORD hash/size
entries and persistent canonical interpreter and installed KOS origin
(`8c8360eb35a78c39122a7de5821a3253ba9721db137d9338a5fcb1fa99d46c6d`).
Restored inputs then removed only newly generated installer, negative, control
wheelhouse and PDF-fixture roots; original input archives unchanged, cleanup
`2559bb9943f0fc533f03391f6f560c0532f08a910b7093a5fac4328c60397966`.
Complete merged replay proof ZIP SHA-256
`a68a804c08fa9d5abbd436e55d84e5bd9e2cab6710ba5bab0230b22cdcb9b8ea`.

Engineering verification and scoped isolated offline installer operation are
supported. Production deployment, actual tasks, service uptime, other
platforms, formal L4, and business value remain unproven; no OCR/model/provider
or real database was used. Value remains NOT_PROVEN.
