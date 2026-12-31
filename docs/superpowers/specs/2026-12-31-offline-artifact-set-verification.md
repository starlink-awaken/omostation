---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: One-command offline release artifact-set verification
bet_id: BET-Y2Q4-T10-469
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-31
---
# One-command offline release artifact-set verification

Provide a bounded, explicit offline transport helper for the reviewed minimal source-object archive, complete wheelhouse ZIP and static UI ZIP. Each outer SHA256, the expected root Git pin, and the independently reviewed UI manifest digest are required inputs. Verify the archive identities and constrained regular-file member sets before creating a new canonical destination; restore source only via the existing local Git object transport, check the wheelhouse outer digest against the resulting committed dependency manifest, and delegate full dependency/UI verification and optional dependency-lock staging to the native release dependency authority. Extraction is restricted to fresh child directories; do not follow archive links or replace prior directories. Leave partial work isolated on failure, with no aggregate success receipt and no automatic cleanup or retry. An artifact-set result is not a runtime/release certification and does not install anything.

Require hermetic success, digest/member mismatch, collision and committed binding tests, plus real three-archive verification on the exact release candidate. A Linux wheelhouse verified for bytes may still be unsuitable on a different host; actual ABI/platform compatibility is separately reported by the existing dependency verifier. No automatic platform switching, network fetch, build, dependency installation, service lifecycle or dispatch.

## KOS precedent

KOS CLI was unavailable in this isolated environment. Repository-local precedents: [T462 native local source transport](2026-12-31-local-source-object-transport.md), [T465 release composition](2026-12-31-passive-coverage-release-rebind.md), and [T467 static UI artifact binding](2026-12-31-ui-artifact-binding-verification.md). The helper is orchestration of existing engineering authorities, not a new source, dependency, or operational authority.
