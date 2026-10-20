---
name: zcode-session
description: Use when asked what happened in a ZCode session, when handed a ZCode session id (`session_...` since 0.17.0, `sess_...` before it), when asked to quote or search what a ZCode agent concluded earlier, or when reading ZCode's stored transcripts, tool output, and token usage. Covers ZCode's SQLite store at ~/.zcode/cli/db/db.sqlite, not DSH sessions.
---

# ZCode Session Reader

## Overview

ZCode (the Z.ai / GLM desktop coding client) keeps **every** session in one SQLite
file. A transcript is the `part` rows of a session's `message` rows, each a JSON
document discriminated by `type`. Nothing about this needs rediscovering — the
store map below is measured, and `scripts/zcode_sessions.py` renders it read-only.

**Core principle:** the store is live (a running ZCode session writes to it
continuously), so it is opened through `?mode=ro` and never through a normal
connection.

## Session ids

Two id shapes share one store. Both resolve by prefix — paste the id exactly as
the client shows it:

| Client version | Interactive session | Subagent |
|---|---|---|
| ≤ 0.16.9 | `sess_<uuid>` | `sess_subagent_agent_<uuid>` |
| ≥ 0.17.0 | `session_<32 hex>` | `sess_subagent_agent_<uuid>` (unchanged) |

0.17.0 switched only the **interactive** shape, so `sess_*` still looks right on
subagent rows. ZCode's own `ReadSessionContext` tool still validates
`^(?:current|sess_[A-Za-z0-9._-]+)$` and therefore **rejects any 0.17.0 id** — an
upstream gap, not an invalid id. Do not strip `session_` to satisfy a `sess_*`
regex; read the store instead.

## Quick Reference

Run from this skill's base directory:

```bash
S=scripts/zcode_sessions.py
uv run --no-project python $S list --limit 20        # recent main sessions
uv run --no-project python $S list --all             # + subagents + archived
uv run --no-project python $S find 重复启动           # search titles + transcript text
uv run --no-project python $S show session_1a2b3c4d  # prefix is enough, either shape
uv run --no-project python $S show session_1a2b3c4d --tools --reasoning
uv run --no-project python $S show session_1a2b3c4d --full   # + hidden injected messages
uv run --no-project python $S show session_1a2b3c4d --export out.md
```

Default tier is **正文 + 工具摘要**: prose and one line per tool call. `--tools`
expands input/output, `--reasoning` adds thinking, `--full` adds both plus the
hidden injected messages. `--json` on `list`/`find` returns records.

## Store map

| Path | Contents |
|---|---|
| `~/.zcode/cli/db/db.sqlite` (override `--db` / `ZCODE_DB`) | 正文 + 度量；1 GB 量级、常开 WAL |
| `~/.zcode/cli/exec/<sess>/call_*.log` | 工具 stdout 落盘（库里的 output 被截断时来这里） |
| `~/.zcode/cli/rollout/model-io-<sess>.jsonl` | 活动会话的原始模型 IO，会话结束后不保留 |
| `~/.zcode/cli/agents/<sess>/agent_*` | 子代理会话的落盘状态 |

21 tables in three groups: 正文 (`session` / `message` / `part`); 运行记录
(`session_entry` / `session_input` / `todo` / `session_target` / `permission`);
度量与工作流 (`tool_usage` / `model_usage` / `turn_usage` / `dwf_*` /
`workflow_*` / `session_task_link`).

The only query needed for a transcript:

```sql
SELECT m.sequence, m.data, p.sequence, p.data
FROM message m LEFT JOIN part p ON p.message_id = m.id
WHERE m.session_id = ?
ORDER BY COALESCE(m.sequence, 0), m.time_created, COALESCE(p.sequence, 0)
```

`part.data.type` has exactly nine values, and the counts below are what a full
store looks like — everything but `text` and `tool` is noise by default:
`tool` 55020, `step-start` 47266, `step-finish` 46912, `text` 29494,
`reasoning` 29108, `timeline` 817, `compaction` 158, `file` 57.

- `message.data`: `role` (`user`/`assistant`), `time.created`, `modelId`,
  `providerId`, `mode`, `tokens`, `semantics.origin` (`real_user` /
  `agent_runtime` / `system`), `semantics.uiVisibility` (`visible`/`hidden`).
- `part.data`: `text.text`; `tool.tool` + `tool.state.status`
  (`completed`/`error`/`running`/`pending`) + `.state.input` + `.state.output`
  + `.state.error`; `timeline.timelineType` (`model_change`, `session_fork`, …);
  `compaction.trigger` / `.compactReason`; `file.filename` / `.mime`.
- Timestamps are **milliseconds**, e.g. `datetime(time_created/1000,'unixepoch','localtime')`.

## Pitfalls

1. **Never open it read-write.** The file is live; a plain `sqlite3.connect()`
   can run WAL recovery against a store another process owns.
2. **Filter `parent_id IS NULL`** for "the session I had". A real store held 148
   interactive sessions against **481** `subagent_child` ones (plus `fork`,
   `selection_side_chat`).
3. **`reasoning` is the token hog** (29k parts). Skip it unless the question is
   about how the model decided something.
4. **`find` scans every `part` row** (~1.3 s on a 208k-part store). Fine once,
   wasteful in a loop.
5. **Titles are regenerated after the fact**; the same session can be listed
   under two different titles minutes apart. Match on id or body text, not title.
6. **Hidden messages carry injected context** (8.6k of 55k in a real store).
   They are excluded by default; `--full` reveals them.

## When the reader does not fit

Query the store directly with the recipe above, using the `sqlite3` CLI and the
same read-only URI:

```bash
sqlite3 "file:$HOME/.zcode/cli/db/db.sqlite?mode=ro" \
  "SELECT id, title, datetime(time_updated/1000,'unixepoch','localtime') FROM session ORDER BY time_updated DESC LIMIT 5"
```
