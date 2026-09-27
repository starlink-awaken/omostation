---
schema: md/v1
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-09-27
type: ephemeral
schema_version: specification/v1
spec_version: 1.0.0
title: Protect accepted specification bytes during bulk frontmatter patching
bet_id: BET-Y2Q4-T10-208
---

# BET-Y2Q4-T10-208 — Protect accepted specification bytes during bulk frontmatter patching

## Goal

Make `bin/ssot/frontmatter-coverage.py --apply` fail closed before writing anything whenever its planned frontmatter patch would change a file bound by any BET's `accepted_specifications` in `docs/plans/3y-bet-ledger.yaml`. Preserve exact bytes and existing digest bindings.

## Non-goals

- Do not rewrite, refresh, or weaken accepted-spec digests or ledger bindings.
- Do not change frontmatter on already accepted specification files as an alternative to protecting them.
- Do not alter BET-Y2Q4-T9-01's status, accepted digest, or existing retro conclusion.
- Do not change the coverage scan's field semantics or ordinary unbound-file patch behavior beyond what's necessary for preflight protection.

## Contract

1. Resolve every `accepted_specifications[].spec_ref` in the ledger to a repository-local file path; protect the canonical resolved path, independent of BET status.
2. In `--apply`, compute the complete patch plan before the first write. If any accepted-bound file would change, return a non-zero result naming the protected paths and make zero writes to every file in the run.
3. If the ledger is missing, unreadable, malformed, or contains an invalid accepted-spec reference, `--apply` fails closed without writing any file. Dry-run coverage remains available and must not write.
4. Successful apply may patch only unbound files, preserving existing patch semantics. Output identifies any protection refusal and its paths.

## Done when

- An accepted-bound file that is missing required fields is listed as protected and byte-identical after a refused apply.
- In a mixed batch containing both a protected file and an unbound patch candidate, refusal happens before any write; both files remain byte-identical.
- Missing/malformed binding ledger refuses apply and leaves all candidate files unchanged.
- Unbound files continue to patch successfully, and a second apply is idempotent apart from the existing documented `last-reviewed` refresh behavior.
- Targeted tests cover the above cases; the full relevant local governance gate passes or any pre-existing blocker is precisely reported.

## Verification

```bash
uv run --with pyyaml python -m pytest tests/bin/test_frontmatter_coverage.py -q
uv run --with pyyaml python bin/ssot/frontmatter-coverage.py --class docs --apply --json
make gac-local-gate
```

## Write surfaces

- `bin/ssot/frontmatter-coverage.py`
- `tests/bin/test_frontmatter_coverage.py`
- `docs/plans/3y-bet-ledger.yaml` (registration only; no status or binding mutation after acceptance)
- `docs/superpowers/specs/2026-09-27-frontmatter-accepted-spec-digest-guard.md` (this accepted contract)
- `docs/operations/workflow-waiver-2026-09-27-frontmatter-accepted-spec-guard.md` (one-time registration evidence)

## Circuit breaker

Stop before writing if ledger binding semantics are ambiguous, a bound path resolves outside the repository, the complete plan cannot be computed, or any verification indicates an accepted digest or T9-01 state changed. Do not attempt to repair or rebind an existing accepted spec under this BET.
