# Magpie Fleet Candidate Plan

> **For agentic workers:** Follow the bound project-doc-change workflow and the project TDD tests. Every future write needs an exact path claim.

**Goal:** Deliver a secret-free Magpie Fleet project skeleton with deterministic manifest validation and read-only doctor/plan/verify commands.

**Architecture:** Keep portable public fleet contract and per-host overlays separate. Treat provider sign-in, gateway authorization, live MCP state and OMLXC placements as local facts; static host declarations never assert remote authorization or schedulability. No apply/deploy or runtime service mutation is part of this BET.

**Tech Stack:** Python >=3.13, stdlib-first, PyYAML, pytest, JSON Schema draft 2020-12.

## Global Constraints

- Do not store or print provider keys, gateway keys, sign-ins, usage history, raw logs, private home paths or real machine hostnames.
- No changes to production Magpie, MCP, provider or OMLXC configuration.
- Unknown, stale, unauthorized or catalog-mismatched backends stay unknown/unavailable.
- No model load/unload, remote ACL change, gateway-key issuance, network listener or second-host deployment.
- The current candidate is design/bootstrap only; follow-up execution needs a separately approved BET.

---

## File Structure

- `projects/magpie-fleet/pyproject.toml`: dependency-minimal package metadata and CLI entry point.
- `projects/magpie-fleet/schemas/fleet-v1.schema.json`: strict public manifest shape.
- `projects/magpie-fleet/fleet.yaml`: sanitized example manifest; no production host identifiers.
- `projects/magpie-fleet/hosts/mbp-example.yaml`: generic overlay example; only symbolic keychain refs.
- `projects/magpie-fleet/src/magpie_fleet/manifest.py`: parse, strict-field checks, secret/path scanning and redacted summaries.
- `projects/magpie-fleet/src/magpie_fleet/doctor.py`: read-only host/provider summaries; never infers remote auth or capacity.
- `projects/magpie-fleet/src/magpie_fleet/cli.py`: doctor/plan/verify CLI only.
- `projects/magpie-fleet/tests/`: positive and negative schema/security/read-only behavior.
- `.gitignore`: excludes real host overlays, secrets, state, logs, snapshots, and virtualenvs.

## Acceptance Sequence

1. Tests for missing/invalid manifest, unknown/secret fields, private host paths, duplicate host IDs, authorization/schedulability unknown state, read-only plan and redaction.
2. A deterministic YAML and JSON-Schema validation of the example manifest.
3. Live local doctor emits only endpoint host classes; `plan` has empty changes/write set; `verify` reports degraded until runtime application and fresh authorized backend inventory are independently proven.
4. Secret/private-path scan of every project file returns no finding.
5. Tests and lint pass; BET lint may retain only documented pre-existing ledger errors, and BET-Y3H2-T6-32/33 must add none.
6. Snapshots of Magpie provider/library and OMLXC TOML remain byte-identical.
7. Workflow verify/closeout confirms exact claimed write surfaces; no claim of deployed or multi-host-ready service.

## Stop Conditions

Stop before any apply/deploy, credential handling, remote authorization, OMLXC mutation or model load. Stop and report if any command would need a real host secret, unredacted endpoint or unclaimed path.
