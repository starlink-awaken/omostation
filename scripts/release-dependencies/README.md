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
5. For the separately delivered, already-extracted static Cockpit UI artifact, add
   `--ui-artifact <absolute-ui-artifact-directory> --ui-manifest-sha256 <reviewed-sha256>`.
   Obtain the expected SHA256 from the separate reviewed delivery receipt, not from the
   extracted artifact itself. The verifier checks the artifact manifest's exact source
   lock, UI Git pin and tree, Bun lock and package manifest, complete `dist/` file list,
   sizes and hashes. A stale UI from a different release blocks before dependency
   staging, even if its own hashes are valid. No extraction, build, browser execution or
   service lifecycle occurs. The resulting `ui_artifact_verified` is an artifact-byte
   and source-binding statement, not proof of build reproducibility or runtime readiness.
6. From the isolated bundle workspace, the operator may run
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

## Release source refresh discipline

The exact current Cockpit and Cockpit UI pins and their source-bound dependency evidence belong to `../release-source-lock.json` and `cockpit-manifest.json`. A reviewed source update may reuse unchanged wheels only after hash and resolution verification, rebuild the changed local source wheel, and repeat the isolated cold-install and passive BFF/UI acceptance checks. Prior online and warm-cache evidence remains historical; new cold-wheel evidence binds the current source lock. This is not a full runtime, Mac installation, operating system image or production release certificate.

## One-command three-archive verification

From the trusted checked-out release tooling, use this optional offline transport helper
with separately reviewed SHA256 values and root commit, not values inferred solely from
the downloaded files:

```bash
python3 -I scripts/verify_cockpit_offline_release.py \
  --source-archive /absolute/source-objects.tar.gz --source-sha <sha256> \
  --root-pin <root-git-sha> \
  --wheelhouse-archive /absolute/wheelhouse.zip --wheelhouse-sha <sha256> \
  --ui-archive /absolute/static-ui.zip --ui-sha <sha256> \
  --ui-manifest-sha <reviewed-manifest-sha256> \
  --destination /absolute/new-isolated-directory
```

Use an unused destination whose parent exists. It restores `source/` using the existing
source authority and extracts only the expected regular members into `wheelhouse/` and
`ui/`. The wheelhouse ZIP digest is additionally bound to the restored root manifest;
the existing dependency/UI verifier checks the extracted artifacts. `--stage` is an
optional explicit request to write only the exact ignored dependency lock into `source/`.
A failed invocation may leave an isolated partial destination; do not reuse it. An
`ARTIFACTS_VERIFIED` result is source/artifact evidence, not installation or operational
readiness. Read the reported platform compatibility before installing the wheelhouse on
an appropriately isolated, matching CPython/Linux environment.

## Passive post-install smoke evidence

After completing an explicitly approved isolated offline installation, run the
read-only smoke checker with the new virtualenv's Python interpreter and a new
separate destination (not inside the source, artifacts or virtualenv):

```bash
/absolute/new-venv/bin/python -I scripts/verify_cockpit_passive_install.py \
  --bundle /absolute/verified-artifact-set/source \
  --wheelhouse /absolute/verified-artifact-set/wheelhouse \
  --ui-artifact /absolute/verified-artifact-set/ui \
  --ui-manifest-sha256 <reviewed-manifest-sha256> \
  --destination /absolute/new-passive-smoke
```

It reuses the artifact verifier; verifies the actual installed package set and
origin; imports the BFF under fresh isolated state, home and config; fences
external socket/process calls via Python audit events (not an OS sandbox); and performs in-memory HTTP probes on the
installed app and reviewed built UI without application lifespan. The result
`PASSIVE_INSTALL_VERIFIED` is actual installed-artifact and passive route evidence,
not service runtime, availability, worker, backup/recovery or L4 certification.
It never installs, launches or dispatches; a failure should be investigated in a
new isolated destination.
