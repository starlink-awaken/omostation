---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Detached declared-source preflight coverage
bet_id: BET-Y2Q4-T10-415
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-30
---
# Detached declared-source preflight coverage

The existing GaC preflight reports uninitialized Gitlinks via git submodule status. A detached declaration layout may have no tracked Gitlinks despite declared required source repositories. In a root-only checkout, an empty Gitlink report is not evidence of source presence; a cached directory is not a verified repository. Observe the existing declarations and checkout identity through the read-only source verifier, distinguish missing or uncertain observation from observed topology, and keep release and runtime verification separate.

Scope: bin/gac/gac-local-gate.py, its preflight regression tests, this specification and the existing BET ledger. Preserve the current gate execution, hard/soft failure, timeout, and skip classification; no new execution, suppression or scheduler behavior. The prior main timeout remains an observed failure even if a retry succeeds with incomplete coverage.

Acceptance: fixed disposable fixtures cover absent declared repository, cache-only directory, real local checkout with declared identity, Gitlink versus detached declaration, invalid metadata or unavailable observation (never an empty pass), and a genuine hard failure remains blocking. Actual root-only readback reports detached input coverage without claiming release pin, runtime, production or formal L4. Use exact repository CI and independent merge tree verification. No actual host, provider, task, runtime or production modification.
