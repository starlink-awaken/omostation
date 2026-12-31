# Cockpit release dependency lock

The root owns this dependency candidate because the Cockpit application uses several local
path sources which are versioned together by `scripts/release-source-lock.json`.
`cockpit.uv.lock` is a uv universal resolution, not the root development dependency lock.
`cockpit-manifest.json` binds the lock and the hash-exported third-party requirements to the
complete declared repository pin map. A new source lock requires a newly reviewed dependency
candidate; no old lock may be silently reused.

## Verified release source bundle

1. Use the existing `scripts/materialize_release_sources.py --release-lock --destination <fresh-bundle>`
   to produce a complete source-only receipt. A partial bundle or existing linked worktree is
   deliberately not a dependency staging target.
2. From the trusted root version, run
   `python3 scripts/prepare_cockpit_release_dependencies.py --bundle <fresh-bundle>`.
   This verifies the ready receipt, all exact Git pin identities, source closure, lock hash,
   source provenance and external artifacts' declared digests. It does not install anything.
3. Add `--stage` to place the verified dependency lock exclusively at
   `<fresh-bundle>/workspace/projects/cockpit/uv.lock`. An existing identical lock is
   idempotent; a different lock or symlink is blocked. There is no overwrite or live runtime
   target.
4. For the separately delivered Linux wheelhouse, extract it into a fresh location,
   then add `--wheelhouse <extracted-wheelhouse>` to the verification command. The
   verifier checks its version-bound manifest, all 149 wheel digests and sizes, and the
   hashed requirements list. On the declared Linux CPython family it intersects each
   wheel filename's ABI/platform tags with the actual local interpreter tags (optional
   `packaging` module); unavailable tag API is explicitly `NOT_MEASURED` / null,
   target mismatch or any unmatched wheel is false. A hash match is not platform or
   install readiness. It never installs the wheels.
5. From the isolated bundle workspace, the operator may run
   `uv sync --project projects/cockpit --locked --no-dev` and separately build Cockpit UI
   with its existing frozen Bun lock. The dependency stage itself performs no network or
   installation. For the verified Linux wheelhouse, an operator may instead create a
   fresh CPython 3.13 environment and use `uv pip sync --offline --no-index --require-hashes`
   with `--find-links <wheelhouse> <wheelhouse>/requirements-wheelhouse.txt`, then
   `uv pip check` for that environment. Set `UV_PROJECT_ENVIRONMENT` to the absolute
   path of that isolated environment when invoking the existing Cockpit lifecycle CLI
   later, after separate operational authorization. This installs actual prebuilt
   artifacts rather than re-resolving or rebuilding packages. The wheelhouse README
   carries its exact command.

The attached rehearsal is Linux x86_64, CPython 3.13.5, uv 0.13.15: two new isolated
environments produced the same 149 installed distributions, with public registry hashes
in a 165-record universal resolution. The second sync used a warmed local cache
(`--offline`). A separate 149-wheel Linux wheelhouse was built and installed with an initially empty uv
cache, no index, offline mode and wheel-level hashes; installed package versions matched
the first two installations. The wheelhouse artifact digest is in the manifest. This is not a
self-contained operating-system image, an attested build-toolchain lock, macOS acceptance,
production deployment, formal L4 certification, or business-value evidence. Passive
no-lifespan BFF tests returned health HTTP 200 and 49/49 route-load observations; service
health is separate. The macOS arm64 wheel-tag exercise was static only.

Do not manually modify the lock or its manifest to make a stale or incomplete bundle pass.
Re-resolve against the new pinned sources, review dependency provenance and run the
platform-specific acceptance checks before updating the versioned release candidate.

## Reviewed Cockpit static UI refresh

The current source lock advances only Cockpit to the reviewed static resource delivery fix. The dependency metadata and the universal resolution were re-checked offline; the universal lock and third-party requirements did not change. The updated Linux wheelhouse retains the 148 other exact hash-verified wheels and rebuilds the Cockpit wheel from its new fixed source. A fresh empty-cache, no-index, hash-constrained install reproduced the same 149 distribution names and versions; the installed BFF loaded 49/49 routers and returned all 111 independently rebuilt static UI files byte-identically without starting application lifespan. Prior online and warm-cache evidence remains historical; the new cold-wheel evidence binds the current source lock. This is not a full runtime, Mac installation, operating system image or production release certificate.
