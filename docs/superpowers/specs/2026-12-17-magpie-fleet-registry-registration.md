---
schema_version: specification/v1
spec_version: 1.0.0
title: Magpie Fleet workspace registry registration
bet_id: BET-Y3H2-T6-33
status: accepted
lifecycle: contract
owner: governance-agent
last-reviewed: 2026-12-17
---
# Magpie Fleet workspace registry registration

## Goal

Register `magpie-fleet` as a first-class workspace deployment/control utility without granting it ownership of Magpie runtime, MCP, provider, gateway-key, or OMLXC placement configuration.

## Scope

- Add `magpie-fleet` to `docs/project-registry.yaml` with layer X, Python stdlib-first stack, Python >=3.13, no submodule, and role limited to portable host overlays, secret-free preflight and rollback-aware deployment planning.
- Add `magpie-fleet` to `docs/layer-contract.yaml` layer X because the package hosts deployment tooling that reads multiple subsystem registries but writes only allowlisted local state. Document this as an isolated orchestration utility, not a replacement for Magpie or OMLXC.
- Create the project package/readme/schema/tests under `projects/magpie-fleet/` strictly within BET-Y3H2-T6-32 surfaces.

## Non-goals

- No provider/MCP/gateway-key/agent configuration change.
- No OMLXC TOML edit, model load/unload, remote node authorization or runtime deployment.
- No network listener, credentials, subscription sessions, usage logs, machine-private paths, or default gateway-key reuse.
- No cross-project runtime writes; deployment apply remains unimplemented in this registration phase.

## Acceptance

1. Project registry and layer-contract entries exist, are schema/lint valid, and describe no runtime ownership.
2. The layer is X and does not create a new dependency exception or dependency-rule change.
3. `magpie-fleet` project skeleton is registered without adding submodules.
4. Only this BET's declared write surfaces change and all prior workflow candidate constraints remain intact.
5. No secret values appear in changed files, staged diffs, or tests.
6. A clean-worktree verification reports registry and package discoverable; no Magpie or OMLXC production files change.
