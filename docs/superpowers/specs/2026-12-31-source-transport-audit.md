---
type: ssot
schema_version: specification/v1
spec_version: 1.0.0
title: Source transport archive structural audit
bet_id: BET-Y2Q4-T10-457
status: accepted
lifecycle: contract
owner: governance-team
last-reviewed: 2026-12-31
---
# Source transport archive structural audit

The source release materializer emits a source-only receipt and exact pin map. Provide a read-only structural audit of a separately transported POSIX tar.gz with an operator-provided expected digest and root SHA. Bind its ready and receipt files to the exact manifest and full declared source scope; reject noncanonical/duplicate names, unsupported hardlinks or special entries, non-directory ancestors, aliases on case-insensitive or Unicode-normalizing filesystems, over-limit inputs and invalid receipt declarations. Record tracked site-bound/external and internal links only as aggregate counts, never dereference or extract them. A structural transport receipt is not Git identity verification, a safe extraction guarantee, deployment, or operational proof. Real earlier transport inspection: 22,466 members, 34 symbolic links (30 external or site-bound), no name alias or non-directory ancestor. The 18 fixture tests and registry registration must run unmodified in CI. Document the independent source verification after restoration and do not follow unsafe or site-bound links automatically.

This engineering-only pending specification does not represent Creator L4 authorization.
