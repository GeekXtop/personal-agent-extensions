---
name: dsh-session
description: Use when asked what happened in a DSH (DeepSeek Harness) session, when handed a `session-<uuid>` id such as session-82dec3ad-be93-4e9c-9ef5-6f7247ed0933, when asked to quote or search what a DSH agent did or concluded earlier, or when reading DSH transcripts, tool calls, and session titles. Covers DSH's store at ~/.dsh/sessions (zstd JSONL) and ~/.dsh/session-query.db. NOT for ZCode sessions (sess_... ids belong to the zcode-session skill).
---

# DSH Session Reader

## Overview

DSH（DeepSeek Harness）把每个会话存为一个 zstd 压缩的 JSONL 文件，按启动时的工作目录分组。这是实测过的存储布局，不需要重新探索：

- `~/.dsh/sessions/<cwd 编码目录>/<session-id>/session.vN.jsonl.zstd` — 会话正文，N = 4/3/2，取目录里实际存在的最高版本（实测约半数旧会话是 v3-only，脚本按 v4→v3→v2 回退）。首行是 `type:"session"` 头（id/createdAt/cwd），其后每行一条事件 `{type, seq, time, data}`；三个版本的记录结构相同。
- `~/.dsh/session-query.db` — 已归档会话的索引 + FTS5 全文表（`persisted_docs`）。**收录不保证、也不持续更新**（实测索引曾停在旧日期，多数现存会话不在库里）。所以 `list`/`show` 永远直接读文件；跨会话搜索时 DB 只是快速路径，`find --scan` 才是完备路径。

**核心原则：全程只读。** DB 用 `?mode=ro` 打开；zstd 依赖由 uv 临时提供，脚本不用装进环境。

## Quick Reference

从本技能目录运行：

```bash
cd "C:/Users/Wilbu/.zcode/skills/dsh-session"   # 技能基目录；若与宿主注入的 Base directory 不一致，以后者为准
S=scripts/dsh_sessions.py
uv run --with zstandard --no-project python $S list --limit 20   # 最新会话（含未归档的）
uv run --with zstandard --no-project python $S list --all        # 全部
uv run --with zstandard --no-project python $S find 关键词        # 归档索引搜索（快，收录不保证）
uv run --with zstandard --no-project python $S find 关键词 --scan # 扫全部会话文件（完备：含新会话、中文子串）
uv run --with zstandard --no-project python $S show 82dec3ad     # id 前缀即可，session- 可省
uv run --with zstandard --no-project python $S show 82dec3ad --tools --reasoning
uv run --with zstandard --no-project python $S show 82dec3ad --full
uv run --with zstandard --no-project python $S show 82dec3ad --timestamps  # 每条消息与工具调用标注时间
uv run --with zstandard --no-project python $S show 82dec3ad --export out.md
uv run --with zstandard --no-project python scripts/selftest.py   # 合成数据自测；改过脚本后必跑
```

层级：默认 **正文+工具摘要**（对话全文，每个工具调用一行摘要）；`--tools` 展开工具的完整参数与输出（单条输出超 4000 字符截断，失败调用带 `[错误]` 标记）；`--reasoning` 加思考块；`--full` 加被注入的消息；`--timestamps` 逐条标注时间。用户给出长 id、模糊 id 或带 `session-` 前缀都接受；前缀撞车会列出候选。`list` 输出带标题（取最后一个 `session/title`，首个常是 cwd/原文等占位值）；`list`/`find` 支持 `--json`。DSH 以追加方式写会话文件，文件可能含多个 zstd 帧；正在写入或损坏的文件在 `list` 中标注 ⚠，`find --scan` 跳过并在末尾计数。

## 记录类型图

| type | data 结构 | 处理 |
| --- | --- | --- |
| `session` | id, createdAt, cwd, agentPreset | 头部元数据 |
| `session/title` | title, source.kind | 取最后一次作为标题 |
| `user/message` | content[] 文本块 + **source.kind** | `kind:"user"` 是真人输入；`agent-instructions`/`runtime-context`/`skill-catalog`/`tool-jobs` 等是注入内容，默认隐藏，`--full` 显示 |
| `assistant/message` | message.content[] 块 | `type:"text"` 是正文，`type:"reasoning"` 是思考 |
| `tool/call` | name, arguments(JSON 字符串), callId | 摘要行或展开 |
| `tool/result` | message.toolCallId 关联调用, message.content | 仅 `--tools` |
| 其余（turn/*, step/*, request/*, session-log-* 等） | — | 遥测，只计数不渲染 |

## 注意

- `find`（DB 路径）的阴性结果**不可信**——索引不保证收录所有会话。判断"某话题有没有会话聊过"，用 `find 关键词 --scan`（扫全部会话文件，含未归档的新会话，中文子串可直接命中），或 `list` + 逐个 `show`。反向同样：`find` 命中的 id 若 `show` 报找不到，是正文文件已不在磁盘（DB 索引仍在），不要据此向用户报告"会话不存在"。
- `find` 的关键词按空白切词后逐词做 FTS5 转义，`-` `+` `:` 等语法字符和含引号输入都能安全处理。
- 会话正文里会出现用户配置、代码、密钥等敏感内容的原文；引用进当前对话时注意脱敏。
- `sess_` 前缀的 id 是 ZCode 会话，本技能会拒绝并提示改用 zcode-session。
