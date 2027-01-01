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

The historical rehearsal of the prior source composition was Linux x86_64, CPython 3.13.5, uv 0.13.15: two new isolated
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

## T481 Kairon release composition

The candidate manifest binds Kairon's reviewed PDF extraction fix to its new
source pin. The other fifteen source pins remain unchanged. All four local Kairon
wheels were actually rebuilt from the new pin: three are byte-identical to the
prior wheels and the same-version KOS wheel has a different digest. The universal
dependency lock and hash-exported requirements remain byte-identical after
reviewed offline resolution; the unseeded resolver's unrelated version drift was
rejected. The existing static UI bytes are retained only after verification of
its unchanged source identity and new source-lock binding. These are not claims
of a new UI build or active runtime.

Use the canonical T480 offline installer against the newly reviewed source,
wheelhouse and UI identities. A same-version KOS wheel from the prior release
must fail the new wheelhouse manifest check. Record the actual scoped cold
installer, PDF regression and cleanup evidence in the T481 delivery report;
prior producer and installation observations are retained as history.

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

## Explicit offline installation

After artifact verification and before any separately authorized operational
activation, an unprivileged operator can install into a fresh, absolute canonical
folder. Review the selected Python and uv executable hashes from the trusted
upstream toolchain, not from an untrusted executable alone. Use the exact reviewed
source root and UI-manifest hash:

```bash
python3 -I scripts/install_cockpit_offline_release.py \
  --bundle /absolute/verified/source \
  --wheelhouse /absolute/verified/wheelhouse \
  --ui-artifact /absolute/verified/ui \
  --root-pin <reviewed-root-commit> \
  --ui-manifest-sha256 <reviewed-ui-manifest-sha256> \
  --python /absolute/reviewed/python3.13 --python-sha256 <reviewed-executable-sha256> \
  --uv /absolute/reviewed/uv --uv-sha256 <reviewed-executable-sha256> \
  --destination /absolute/new-install-directory
```

The native verifier must report matching actual platform wheel tags (not
`NOT_MEASURED`). The installer creates one explicit new venv and private cache in
the new destination, only accepts hash-pinned named requirements, uses offline uv
with no index, checks dependencies, and consumes the existing native passive
post-install checker. Before passive import, the installer reconciles all verified
wheel payload members to canonical installed-file destinations, checking both
original byte identity and installed RECORD hashes/coverage. Duplicate file
ownership (even with identical bytes) is rejected; shared directories alone are
not conflicts. Known uv-generated metadata, console entry scripts, and the
explicit wheel script interpreter rewrite have separate identity rules. The
reviewed Linux scheme and uv script format are accepted; other layouts fail
closed. The new venv is not moved and uses copy-mode installation. Its private
cache is detached for the final interpreter and full installed-file readback;
caller-owned artifacts are never removed. It publishes an exclusive
`receipt.json` only when those checks agree; failures keep a `failure.json` and logs in the new directory for
review. Do not reuse a partial destination or select it as active. This is
installation evidence, not a sandbox for untrusted wheel content, service
activation, availability, production, or formal L4 evidence.
