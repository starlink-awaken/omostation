---
schema_version: specification/v1
spec_version: 1.0.0
title: Magpie Fleet deployment and host-overlay design
bet_id: BET-Y3H2-T6-32
status: accepted
lifecycle: contract
owner: governance-agent
last-reviewed: 2026-12-17
---
# Magpie Fleet deployment and host-overlay design

## Goal

Establish a sanitized, reproducible project skeleton for deploying and checking vendor Magpie across multiple authorized machines, while keeping credentials, subscription sign-ins, runtime inventory and model placement authoritative on each host.

## Observed baseline

- Magpie is a signed, closed-source vendor application. This project must not fork, repackage, or replace its binaries.
- The current fleet library contains machine-affine provider URLs and MCP commands. Examples include loopback/Tailscale endpoints and commands under a user-specific home directory.
- Magpie WebDAV syncs selected provider/settings/profile/model data but explicitly leaves each machine's Library and sign-ins local. It is not a complete deployment package or a transaction coordinator.
- `magpie library sync` has timed out after sustained CPU use, while the runtime MCP hub has refreshed independently from the source library. Therefore source, applied client files, running hub tools and remote sync timestamps must be checked as separate states.
- OMLXC is a separate authority for local-compute inventory and placement. Its current doctor is degraded; only fresh, authorized, exact-catalog placements may be shown as schedulable.
- Current local gateway keys include broad model/MCP access. Fleet bootstrap must never reuse a full-access/default key for another host.

## Architecture

1. **Vendor runtime per host**: install and update the signed Magpie vendor application independently on each machine. The project records the supported version range and verifies it; it does not copy the application bundle.
2. **Portable public baseline**: version-controlled templates may contain non-secret model groups, MCP manifests, capability policy, service checks and deployment metadata. They must not contain sign-ins, provider keys, WebDAV credentials, gateway keys, raw usage history or user home paths.
3. **Per-host overlay**: a local, gitignored `host.yaml` binds stable host ID, OS/architecture, host-local binary paths, loopback endpoints, Tailscale names, enabled hardware, provider endpoint overrides and locally provisioned credential references. Unknown values fail closed rather than inherit another machine's address.
4. **Credentials**: each machine provisions its own provider sign-ins and secrets through vendor login/keychain or an explicitly documented local secret provider. Fleet tooling reads secret presence only; it never prints, exports, syncs or stores values.
5. **Optional gateway sharing**: only after explicit owner approval, use Tailscale plus TLS/mTLS and a unique gateway key per client host. Keys are least privilege: explicit model allowlist, MCP tool allowlist, quotas, concurrency and expiry. Revoke independently. No default/all-tools key is copied.
6. **OMLXC separation**: inventory reconciliation and model placement stay in OMLXC. Magpie Fleet may read `doctor`, node, catalog and placement receipts, but cannot authorize nodes, load/unload models or write OMLXC configuration in this BET.

## Project interfaces

- `fleet.yaml`: portable versioned deployment contract, schema-validated and secret-free.
- `hosts/<host-id>.example.yaml`: sanitized host overlay example; real `hosts/<host-id>.yaml` is gitignored and locally provisioned.
- `magpie-fleet doctor`: read-only checks for binary version, service role, loopback health, MCP command presence/HTTP reachability, current source-versus-applied-versus-runtime MCP inventory, provider URL host classification, OMLXC freshness/authorization and file permissions.
- `magpie-fleet plan --host <id>`: prints normalized redacted diff and explicit write set; no mutation.
- `magpie-fleet apply --host <id>`: future phase only. Requires current host identity match, backup, explicit local confirmation, exact path claims and atomic replacement; stops on unknown/unavailable source, secret detection, or stale backend inventory. It must support rollback to the pre-apply snapshot.
- `magpie-fleet verify --host <id>`: compares expected public baseline, host overlay, vendor-applied client state, live MCP `tools/list`, gateway health and authorized OMLXC placements. It reports each layer independently; it does not equate WebDAV success with local convergence.

## Security and privacy

- Redact credentials, sign-in tokens, headers, account email/IDs, private hostnames and local absolute paths from logs, receipts, diffs and telemetry.
- Never upload `library.json` or provider backups wholesale: prior local library inspection exposed hardcoded MCP credentials. The project accepts only allowlisted schema fields and rejects secret-like key names/values.
- Logs contain stable pseudonymous host ID, vendor version, status categories, timestamps and artifact checksums only.
- Host overlay and secret references are local-only, mode 0600; generated snapshots default 0600; directories default 0700.
- Remote nodes with stale inventory, failed auth, or mismatched model IDs remain unavailable; no auto-enrollment or automatic fallback-to-local occurs.

## Non-goals

- Replacing Magpie or creating a new inference/model router.
- Centralizing or synchronizing provider login sessions, subscription credentials, personal accounts or usage logs.
- Automatically provisioning cloud accounts, billing plans, remote authorization or Tailscale ACLs.
- Modifying Magpie provider/model/MCP production configuration in this BET.
- Editing OMLXC TOML, reconciling placements, authorizing remote nodes, or loading/unloading models.
- Issuing shared gateway keys, opening public network access, or deploying to any second host.
- Treating `library sync` or WebDAV as proof that all client processes consumed the new configuration.

## Candidate phase / acceptance

This BET candidate covers only project skeleton plus design and read-only doctor/plan contract. It is accepted when:

1. A new project directory is registered under `projects/magpie-fleet/` with a dependency-minimal manifest, README, schema and sanitized example overlays.
2. `fleet.yaml` and examples validate with a deterministic local command.
3. A secret scanner rejects synthetic API keys and accepts sanitized placeholders; negative controls prove both outcomes.
4. `doctor` and `plan` are read-only, deterministic on fixtures, disclose host-bound endpoints as redacted classifications, and do not mutate production config.
5. Tests prove stale/unapproved/mismatched OMLXC inventory is reported unavailable and never auto-authorized.
6. A failure-injection test proves apply is not part of this phase and no production state changes.
7. The Magpie MCP runtime state, service configuration and OMLXC configuration remain byte-identical to the pre-BET snapshots.
8. A second operator can reproduce validation in a clean checkout without any credential values.

## Protected invariants

- `test_loc` and unrelated tracked files do not decrease/change.
- No secret values or raw local usage/log content enter Git.
- No remote machine or provider account is modified.
- Candidate status remains `candidate`; no claim that multihost deployment or production readiness has been proven.
