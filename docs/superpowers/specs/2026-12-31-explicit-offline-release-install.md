---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Explicit isolated Cockpit offline release installer
bet_id: BET-Y2Q4-T10-480
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2027-01-01
---
# Explicit isolated Cockpit offline release installer

Replace the operator's manual environment selection step with one explicit native
installer for a reviewed Linux x86_64 CPython 3.13 artifact set. Keep source,
dependency and UI verification with existing T469 authority, and consume the
existing T475 passive installed-release verifier after installation. Require a
reviewed root and UI manifest SHA and independently reviewed canonical Python/uv
executable hashes, a non-root operator, positive wheel tag compatibility and a
new canonical destination outside all input paths. Refuse missing/unknown
compatibility, an existing target, symlinks, inherited environment/index/config,
requirements URLs or includes, incomplete identity and malformed success evidence.
Create a new venv under the destination, require exact base/prefix identity,
install the hash-pinned wheel set via explicit uv offline/no-index/require-hashes,
check dependency consistency, and bind installed payload bytes to the verified
wheel members using the existing wheelhouse manifest, rather than name/version
or the installed RECORD alone. Check installed RECORD independently, require
complete coverage, and refuse missing, conflicting, unsafe, or unbound files.
Any documented installation transformation must be explicit and verified;
same-version but different wheel bytes must not pass. Confirm the canonical base
interpreter remains available and generated console entries retain the exact
new environment after temporary input cleanup. Do not move the venv.
Verify actual package/static HTTP in passive
smoke without lifespan. Store diagnostic logs and exclusive success or failure
receipt; never overwrite prior installation or publish incomplete success JSON.
Do not claim host, production, service runtime or business value readiness.

Require isolated synthetic contract tests and a real Linux CPython3.13/local uv
integration case using only a generated one-wheel disposable fixture, with
synthetic upstream/downstream test companions. Its CI must fail if skipped for
missing platform/prerequisites. Full exact 149-wheel release-candidate
installation via the wrapper remains distinct from prior T479 manual harness
proof and from synthetic CI. Do not activate a service, change network/VM/host
configuration, dispatch worker/task, load models, use real credentials, or claim
formal L4. On any failure retain isolated evidence, no automatic retry or removal.

## Precedent

[T469 verified three-archive set](2026-12-31-offline-artifact-set-verification.md)
and [T475 passive installed release](2026-12-31-passive-installed-release-smoke.md)
retain independent responsibilities. T479 accepted the exact #6312 native artifacts
on an isolated Ubuntu x86_64 guest via explicit shell steps, not this wrapper.
