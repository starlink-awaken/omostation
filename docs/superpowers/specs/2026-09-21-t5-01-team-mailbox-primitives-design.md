---
schema_version: specification/v1
spec_version: 1.0.0
title: team-mailbox plugin scaffold and mailbox send-receive primitives
bet_id: BET-Y2Q2-T5-01
status: accepted
lifecycle: spec
owner: governance-team
created: '2026-09-21'
last-reviewed: '2026-09-21'
implementation_authorized: true
value_indicator_policy: false
risk_level: L2
human_gate: false
type: ssot
---

# team-mailbox plugin scaffold and mailbox send-receive primitives

## Problem

Parallel agents coordinating through ad-hoc files have no shared mailbox
primitive: no single send/receive path, no plugin entry point, and no
registration in the operator's opencode configuration. Coordination state
scatters across worktrees and cannot be addressed uniformly.

## Change

Create the plugin directory `~/.config/opencode/plugin/team-mailbox/` with a
plugin entry module and a file-backed queue implementing `send`, `receive`,
and `list` primitives. Each message is one JSON file keyed by
`<mailbox>/<timestamp>-<sender>.json` with schema `{to, from, subject, body,
sent_at}`. Register the plugin in `~/.config/opencode/opencode.json` under
the `plugin` list as `team-mailbox`. Cover the round trip with `bun test`
cases: send-then-receive, empty-mailbox receive, and malformed-file skip.

## Acceptance

- `test -d ~/.config/opencode/plugin/team-mailbox` exits 0.
- `cd ~/.config/opencode/plugin/team-mailbox && bun test` exits 0.
- `grep -c "team-mailbox" ~/.config/opencode/opencode.json` reports >= 1.

## Non-goals

- Durable delivery semantics (retries, dead-letter) belong to BET-Y2Q2-T5-02.
- Multi-agent orchestration protocols (fork-join) belong to BET-Y2Q2-T5-03.

## Implementation (BET-Y2Q2-T5-01, 2026-09-22)

Files (user config, not repo): `~/.config/opencode/plugin/team-mailbox/`

- `mailbox.ts` — `send`/`receive`/`list` + `mailboxRoot()` + `sanitizeName`.
  Filename `<epoch>-<sender>-<rand6>.json`; atomic tmp+rename write;
  fail-closed schema validation (non-empty to/from/subject/body, valid
  sent_at, length caps); malformed disk files skipped; `receive` deletes
  by tracked filename. Restart persistence = plain files under
  `./mailbox` (override `TEAM_MAILBOX_ROOT`).
- `index.ts` — registers `team_send` / `team_inbox` / `team_read` via
  `ctx.tool.transform` + `editor.add` (V2 convention, cf. session-tools);
  fail-soft error strings, never throw.
- `mailbox.test.ts` — 9 cases, 31 expects, all pass.

Deviations from Change section: random suffix added (same-ms collision),
sender sanitized (traversal), `sent_at` must parse (fail-closed); tool
names fixed as `team_send`/`team_inbox`/`team_read`.

Verification 2026-09-22: `bun test` 9 pass 0 fail; tool smoke
send→inbox→read across two processes (restart persistence OK, consume
empties queue, malformed input returns error strings);
`opencode2 plugin list` shows `team-mailbox (active)`;
all three Acceptance commands exit 0 / report >= 1.
