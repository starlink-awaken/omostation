---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Portable product front door and Dashboard lifecycle
bet_id: BET-Y2Q4-T10-399
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-30
---
# Portable product front door and Dashboard lifecycle

Principal requested full productization, independent installation on other machines, interaction, observability, reliability and performance; preceding instruction authorizes commit/push/merge after verification. This is the first bounded product slice, not full deployment acceptance. Existing source-composition and native root/profile contracts remain authoritative. KOS CLI unavailable in isolated checkout; local ADR-0456 root separation, T398 source proof and ADR-0428 single human front door are precedents.

Exact root c9e5dca7257689ee989cc35627546d8fb5c51cc6, all declared child HEADs observed and pinned; source-only cold assembly completed for every declaration with zero path-source gaps. Existing root Quick Start incorrectly promises recursive submodule cloning despite no gitlinks. Existing shell dashboard launcher reports a sleeping PID as ready, ignores requested port for child, writes into code checkout and may signal unrelated/reused PID. Existing tiny tests intentionally substitute sleep; they are not functional acceptance. Preserve single Cockpit entry and source/runtime distinction.

Implement a portable loopback-only lifecycle behind existing Make/script entry. Start only with explicit source and installed dependencies (no automatic model/service/network downloads); lock one supervisor per state root; parameterized port forwarded to child; strict bounded local JSON health probe requiring `ok: true` and `service: cockpit-dashboard`; status returns structured state/port/elapsed health rather than PID green. Stop uses owned supervisor's token-matched request, never signals PID from a file. Fail closed on legacy PID files, malformed/stale state, wrong identity and bind conflicts. State/logs are separate from code via OMOSTATION_STATE_ROOT; status does not create directories. Cleanup and timeout bounded, no destructive operation, no service installation/launchd changes. Update human quick start to distinguish source materialization, dependency install, verified start/stop and runtime gaps; no unsupported full-product claim.

Acceptance: actual start, status, idempotence, configured port, stop, restart with an isolated HTTP fixture; negative arbitrary 200 HTML/JSON/wrong service, sleeping/no-health process, occupied port, legacy PID (never killed), missing uv, no source, malformed input and separate state root. New explicit required CI test path; real isolated Cockpit install and HTTP smoke if environment permits, report failures honestly. No production, external network exposure, model inference, T01/F4, worker clone acceptance, scheduler or second runtime control plane. Compare exact pre/post CI and preserve prior failures as visible debt. Scope limited to root shell wrapper, supporting library, existing tests, guidance and native governance registration.

Revision after actual headless browser readback: baseline `/panorama` returned HTTP 200 but blank desktop/mobile because committed `dist/index.html` referenced missing generated JS/CSS. The explicit product default must check bounded local build references and a typed HTTP response for the principal JS module, fail closed on missing assets, report `ui_assets_verified` independently of browser and backend/service acceptance. API-only is an explicit `COCKPIT_BACKEND_ONLY=1` mode. Document frozen Bun install/build. Place the lifecycle library under root `lib/` per its existing shared-library contract; keep the public shell entry and script quota unchanged. Do not raise quota or archive unrelated code.
