---
name: zcode-session
description: Use when asked what happened in a ZCode session, when handed a ZCode session id (`session_...` since 0.17.0, `sess_...` before it), when asked to quote or search what a ZCode agent concluded earlier, or when reading ZCode's stored transcripts, tool output, and token usage. Covers ZCode's SQLite store at ~/.zcode/cli/db/db.sqlite, not DSH sessions.
---

# ZCode Session Reader

## 概述

ZCode 把**所有**会话存进一个 SQLite 文件；正文 = 各 `message` 的 `part` 行（JSON，按 `type` 区分）。存储布局已实测，`scripts/zcode_sessions.py` 只读渲染，无需重新探索。

**核心原则：库是活的**（运行中的 ZCode 持续写入），一律经 `?mode=ro` 打开，绝不普通连接。

## 会话 id

两种形态同一库，前缀即可解析（按客户端显示原样粘贴）：

| 客户端版本 | 交互会话 | 子代理 |
|---|---|---|
| ≤ 0.16.9 | `sess_<uuid>` | `sess_subagent_agent_<uuid>` |
| ≥ 0.17.0 | `session_<32 hex>` | `sess_subagent_agent_<uuid>`（未变） |

0.17.0 只改了**交互**形态。ZCode 自带的 ReadSessionContext 校验 `^(?:current|sess_...)$`，**拒绝一切 0.17.0 id**——上游缺口，不是 id 非法；不要为了迁就正则去剥 `session_` 前缀，读库即可。

## 速查

从本技能基目录运行：

```bash
S=scripts/zcode_sessions.py
uv run --no-project python $S list --limit 20        # 最新主会话
uv run --no-project python $S list --all             # + 子代理 + 已归档
uv run --no-project python $S find 重复启动           # 搜标题 + 正文
uv run --no-project python $S show session_1a2b3c4d  # 前缀即可，两种形态都认
uv run --no-project python $S show session_1a2b3c4d --tools --reasoning
uv run --no-project python $S show session_1a2b3c4d --full   # + 隐藏注入消息
uv run --no-project python $S show session_1a2b3c4d --export out.md
```

默认层级 **正文 + 工具摘要**（对话全文 + 每个工具调用一行）；`--tools` 展开工具完整输入输出，`--reasoning` 加思考块，`--full` 再加隐藏注入消息；`list`/`find` 支持 `--json`。

## 存储地图

| 路径 | 内容 |
|---|---|
| `~/.zcode/cli/db/db.sqlite`（`--db` / `ZCODE_DB` 可覆盖） | 正文 + 度量；GB 量级、常开 WAL |
| `~/.zcode/cli/exec/<sess>/call_*.log` | 工具 stdout 落盘（库内 output 截断时来这查） |
| `~/.zcode/cli/rollout/model-io-<sess>.jsonl` | 活动会话的原始模型 IO，结束后不保留 |
| `~/.zcode/cli/agents/<sess>/agent_*` | 子代理落盘状态 |

21 张表分三组：正文（`session`/`message`/`part`）；运行记录（`session_entry`/`session_input`/`todo`/`session_target`/`permission`）；度量与工作流（`tool_usage`/`model_usage`/`turn_usage`/`dwf_*`/`workflow_*`/`session_task_link`）。

取正文的唯一查询：

```sql
SELECT m.sequence, m.data, p.sequence, p.data
FROM message m LEFT JOIN part p ON p.message_id = m.id
WHERE m.session_id = ?
ORDER BY COALESCE(m.sequence, 0), m.time_created, COALESCE(p.sequence, 0)
```

`part.data.type` 共九种，默认只有 `text` 与 `tool` 有价值，其余（`step-start`/`step-finish`/`reasoning`/`timeline`/`compaction`/`file` 等）按噪声跳过——全库中 `reasoning` 与 step 类各占约三成。

- `message.data`：`role`、`time.created`、`modelId`、`providerId`、`mode`、`tokens`、`semantics.origin`（`real_user`/`agent_runtime`/`system`）、`semantics.uiVisibility`（`visible`/`hidden`）。
- `part.data`：`text.text`；`tool.tool` + `tool.state.status`（`completed`/`error`/`running`/`pending`）+ `.state.input`/`.state.output`/`.state.error`；`timeline.timelineType`；`compaction.trigger`；`file.filename`。
- 时间戳是**毫秒**：`datetime(time_created/1000,'unixepoch','localtime')`。

## 陷阱

1. **绝不读写模式打开**——库是活的，普通 `sqlite3.connect()` 可能对别的进程持有的库跑 WAL 恢复。
2. **取「我那个会话」要过滤 `parent_id IS NULL`**——真实库里子代理会话数约为主会话的三倍（另有 `fork`、`selection_side_chat`）。
3. **`reasoning` 是体量大头**，除非问题关乎模型怎么决策，否则跳过。
4. **`find` 全表扫描 part**（20 万行级约 1.3 秒），单次可以，循环里浪费。
5. **标题事后重生成**，同一会话几分钟内可能换标题；按 id 或正文匹配，别按标题。
6. **隐藏消息携带注入上下文**（真实库约 55k 条里 8.6k），默认排除，`--full` 揭示。

## 逃生门

读库脚本不适用时，用 sqlite3 CLI + 同样的只读 URI 直接查：

```bash
sqlite3 "file:$HOME/.zcode/cli/db/db.sqlite?mode=ro" \
  "SELECT id, title, datetime(time_updated/1000,'unixepoch','localtime') FROM session ORDER BY time_updated DESC LIMIT 5"
```
