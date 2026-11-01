---
name: antigravity-session
description: Use when asked what happened in an Antigravity / AGY session, when handed an Antigravity conversation UUID (such as 53391fb2-cea7-454c-8250-662a6c85dfb4 or its 8-char prefix), when asked to search or review previous Antigravity conversations, or when inspecting Antigravity's transcripts, tool calls, and model reasoning. Covers ~/.gemini/antigravity/ (conversation_summaries.db and brain/<id>/transcript.jsonl). NOT for ZCode or DSH sessions.
---

# Antigravity Session Reader

## 概述

Antigravity 会话数据采用分层存储：
1. **元数据与全文索引**：存放在 SQLite 数据库 `~/.gemini/antigravity/conversation_summaries.db`（`conversation_summaries` 主表与 `conversations_fts` FTS5 表）。
2. **逐字交互日志**：存放在 `~/.gemini/antigravity/brain/<conversation-id>/.system_generated/logs/transcript.jsonl`（包含 `USER_INPUT`、`PLANNER_RESPONSE`、工具调用与思考链）。

**核心原则：全程只读。** SQLite 库一律经 `mode=ro` URI 打开，保证与运行中的 Antigravity 进程互不干扰；纯 Python 标准库实现，零外部依赖。

## 速查

从本技能基目录运行（脚本锚定 `scripts/antigravity_sessions.py`）：

```bash
S=scripts/antigravity_sessions.py
uv run --no-project python $S list --limit 20          # 查看最新主会话
uv run --no-project python $S list --all                # 查看全部会话
uv run --no-project python $S find 关键词               # 快速 FTS 全文搜索（标题 + 消息体）
uv run --no-project python $S find 关键词 --scan        # 深度扫描磁盘 transcript.jsonl 原文
uv run --no-project python $S show 53391fb2             # 前缀即可匹配
uv run --no-project python $S show 53391fb2 --tools     # 展开工具入参及执行结果
uv run --no-project python $S show 53391fb2 --reasoning # 展开思考链（Thinking）
uv run --no-project python $S show 53391fb2 --full      # 包含系统通知与未截断原始数据
uv run --no-project python $S show 53391fb2 --export out.md # 导出为结构化 Markdown
```

默认层级为 **正文 + 单行工具摘要**；`--tools` 展开工具参数与返回详情（超 4000 字符自动截断）；`list` 与 `find` 支持 `--json` 输出结构化数据。

## 数据模型

| 存储路径 / 表名 | 内容与作用 |
|---|---|
| `~/.gemini/antigravity/conversation_summaries.db` | 会话元数据主库（含 ID、标题、修改时间、步数、状态等） |
| `conversations_fts` | SQLite FTS5 虚表，索引标题、用户提问与 Agent 回复 |
| `brain/<id>/.system_generated/logs/transcript.jsonl` | 逐字记录事件流（`USER_INPUT`、`PLANNER_RESPONSE`、`GENERIC`） |
| `brain/<id>/.system_generated/logs/transcript_full.jsonl` | 未截断的完整事件记录（当 transcript 字段截断时作为备用） |

## 陷阱与注意事项

1. **库文件是热的**：Antigravity 运行时会持续写入 DB，连接时必须使用只读模式（`?mode=ro`），严禁以读写模式独占连接。
2. **前缀冲突**：如果给出的 UUID 前缀匹配到多个候选会话，脚本会以退出码 1 报错并列出候选会话清单供用户选择更长的前缀。
