---
schema: bet-retro/v1
bet_id: BET-Y2Q2-T5-01
status: active
lifecycle: history
owner: governance-team
last-reviewed: 2026-09-22
type: ssot
---

# BET-Y2Q2-T5-01 retro — team-mailbox 插件骨架与 mailbox 收发原语

## What changed

- **`~/.config/opencode/plugin/team-mailbox/mailbox.ts`**（改写硬化）：
  `send`/`receive`/`list` + `mailboxRoot()` + `sanitizeName`；
  文件名 `<epoch>-<sender>-<rand6>.json`（随机后缀防同毫秒覆盖）；
  tmp+rename 原子写；fail-closed schema 校验（to/from/subject/body
  非空、sent_at 可解析、长度上限）；磁盘畸形文件跳过；
  `receive` 按实际文件名删除；sender 消毒防路径穿越。
- **`~/.config/opencode/plugin/team-mailbox/index.ts`**（改写）：
  注册 `team_send` / `team_inbox` / `team_read`（V2 约定
  `ctx.tool.transform` + `editor.add`，对标 session-tools）；
  fail-soft（返回错误串，不抛异常）。
- **`~/.config/opencode/plugin/team-mailbox/mailbox.test.ts`**（扩展到 9 例）：
  新增同毫秒不覆盖、非法输入 fail-closed（抛异常且零写入）、
  路径穿越消毒、重启持久化（纯磁盘重读）。
- **spec**：`docs/superpowers/specs/2026-09-21-t5-01-team-mailbox-primitives-design.md`
  追加 `## Implementation`（文件名后缀/消毒/sent_at 严格化三处偏离记录）。
- **注册**：`~/.config/opencode/opencode.json` 的 `plugin` 列表已含
  `team-mailbox`（本 BET 前已存在，复用不断言新建）。

## Verification

- `test -d ~/.config/opencode/plugin/team-mailbox` → 0.
- `bun test` → 9 pass / 0 fail / 31 expects.
- `grep -c team-mailbox ~/.config/opencode/opencode.json` → 1 (>= 1).
- `opencode2 plugin list` → `team-mailbox (active)`.
- 工具级 smoke（两进程模拟重启）：team_send→team_inbox→team_read
  往返 OK；重启后消息仍在；team_read 消费后队列为空且无残留文件；
  缺 body 的 send 与空 agent 的 inbox 返回错误串（fail-soft/closed）。

## Lessons

- 骨架 `setup(){}` 为空是静默缺失：工具注册必须用 V2 约定显式
  `editor.add`，否则插件 active 但无工具。
- 文件名派生自用户输入（sender）即注入面：消毒是必选项不是优化项。
- 同毫秒同 sender 覆盖在单线程 Bun 下仍可复现（连续两次 send），
  随机后缀是最小修复；真正的并发安全留给 T5-02。
