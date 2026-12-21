# Magpie Fleet

Magpie Fleet is a host-local, secret-safe deployment preflight and planning layer around the signed Magpie vendor application. It does not fork Magpie, own provider routing, synchronize sign-ins, or write OMLXC/runtime configuration.

## Status

This project skeleton is a candidate design deliverable. The supported commands are read-only:

```sh
uv run --project projects/magpie-fleet magpie-fleet doctor --manifest projects/magpie-fleet/fleet.yaml --json
uv run --project projects/magpie-fleet magpie-fleet plan --manifest projects/magpie-fleet/fleet.yaml --json
uv run --project projects/magpie-fleet magpie-fleet verify --manifest projects/magpie-fleet/fleet.yaml --json
```

The example manifest contains pseudonymous host IDs and keychain references only. It is not a production host configuration. Real overlays belong in the ignored `hosts/*.yaml` paths, must be mode `0600`, and must not be copied to Git/WebDAV.

The doctor reports Magpie CLI presence, local-host match, provider endpoint classes, and unknown remote authorization. A static manifest never grants authorization or marks a backend schedulable. Plan returns an empty write-set; apply/deploy is not implemented in this phase.

## Safety boundary

- Magpie and OMLXC remain their respective runtime and compute-placement authorities.
- Remote provider, MCP, gateway-key, and OMLXC settings are never modified.
- Credentials are represented only as validated references, and are redacted from summaries.
- An unverified/stale/unauthorized backend remains `unknown` and unavailable.

## Development

```sh
uv sync --project projects/magpie-fleet --extra dev
uv run --project projects/magpie-fleet pytest projects/magpie-fleet/tests -q
```
