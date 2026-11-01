#!/usr/bin/env python3
"""Read Antigravity session transcripts and metadata out of local store, read-only.

Antigravity keeps session metadata and FTS index in:
  ~/.gemini/antigravity/conversation_summaries.db
and full JSONL transcripts in:
  ~/.gemini/antigravity/brain/<conversation-id>/.system_generated/logs/transcript.jsonl

This reader opens SQLite with `mode=ro` URI so a running Antigravity process
can continue writing without lock conflicts.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import urllib.parse
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ARG_SUMMARY_CHARS = 100
TOOL_OUTPUT_CHARS = 4000


def default_data_dir() -> Path:
    override = os.environ.get("ANTIGRAVITY_DATA_DIR")
    if override:
        return Path(override)
    return Path.home() / ".gemini" / "antigravity"


def connect_db(data_dir: Path) -> sqlite3.Connection:
    db_file = data_dir / "conversation_summaries.db"
    if not db_file.is_file():
        raise SystemExit(f"Antigravity 会话库未找到: {db_file} (可通过 --data-dir 或 ANTIGRAVITY_DATA_DIR 指定)")
    uri = "file:" + urllib.parse.quote(db_file.as_posix(), safe="/:") + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    con.row_factory = sqlite3.Row
    return con


def format_time(ts_raw: Optional[str]) -> str:
    if not ts_raw:
        return "-"
    # Handle ISO-8601 strings like "2026-11-01 18:51:07.4921792+00:00" or "2026-11-01T18:00:00Z"
    clean = ts_raw.replace("Z", "+00:00").split(".")[0]
    return clean[:16]


def resolve_session_id(con: sqlite3.Connection, query: str) -> str:
    """Resolve full session UUID from query (prefix or full ID)."""
    cursor = con.cursor()
    # Exact match
    row = cursor.execute(
        "SELECT conversation_id FROM conversation_summaries WHERE conversation_id = ?",
        (query,),
    ).fetchone()
    if row:
        return row["conversation_id"]

    # Prefix match
    rows = cursor.execute(
        "SELECT conversation_id, title FROM conversation_summaries WHERE conversation_id LIKE ? LIMIT 5",
        (query + "%",),
    ).fetchall()
    if not rows:
        sys.stderr.write(f"错误: 未找到匹配会话 '{query}'\n")
        sys.exit(1)
    if len(rows) > 1:
        sys.stderr.write(f"错误: 会话前缀 '{query}' 匹配了多个候选:\n")
        for r in rows:
            sys.stderr.write(f"  · {r['conversation_id']}  {r['title'] or ''}\n")
        sys.exit(1)
    return rows[0]["conversation_id"]


def cmd_list(args: argparse.Namespace) -> None:
    con = connect_db(args.data_dir)
    cursor = con.cursor()

    query = """
    SELECT conversation_id, title, step_count, last_modified_time, status
    FROM conversation_summaries
    ORDER BY last_modified_time DESC
    """
    params: List[Any] = []
    if not args.all:
        query += " LIMIT ?"
        params.append(args.limit)

    rows = cursor.execute(query, params).fetchall()
    con.close()

    if args.json:
        out = [dict(r) for r in rows]
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return

    if not rows:
        print("未找到会话记录。")
        return

    header = f"{'ID':<10} {'修改时间':<17} {'步数':<6} {'状态':<14} {'标题'}"
    print(header)
    print("-" * 80)
    for r in rows:
        cid_short = r["conversation_id"][:8]
        mtime = format_time(r["last_modified_time"])
        steps = str(r["step_count"] or 0)
        status = (r["status"] or "").replace("CASCADE_RUN_STATUS_", "").lower()
        title = (r["title"] or "无标题").replace("\n", " ").strip()
        if len(title) > 42:
            title = title[:39] + "..."
        print(f"{cid_short:<10} {mtime:<17} {steps:<6} {status:<14} {title}")


def cmd_find(args: argparse.Namespace) -> None:
    q = args.query
    con = connect_db(args.data_dir)
    matches: List[Dict[str, Any]] = []

    if not args.scan:
        # Fast path: FTS5 query with fallback to LIKE
        try:
            cur = con.cursor()
            fts_rows = cur.execute(
                """
                SELECT cs.conversation_id, cs.title, cs.step_count, cs.last_modified_time, cs.status
                FROM conversations_fts fts
                JOIN conversation_summaries cs ON fts.conversation_id = cs.conversation_id
                WHERE conversations_fts MATCH ?
                GROUP BY cs.conversation_id
                ORDER BY cs.last_modified_time DESC
                LIMIT 50
                """,
                (q,),
            ).fetchall()
            for r in fts_rows:
                matches.append(dict(r))
        except sqlite3.OperationalError:
            pass

        if not matches:
            cur = con.cursor()
            like_rows = cur.execute(
                """
                SELECT conversation_id, title, step_count, last_modified_time, status
                FROM conversation_summaries
                WHERE title LIKE ? OR preview LIKE ?
                ORDER BY last_modified_time DESC
                LIMIT 50
                """,
                (f"%{q}%", f"%{q}%"),
            ).fetchall()
            for r in like_rows:
                matches.append(dict(r))
    else:
        # Scan files on disk
        brain_dir = args.data_dir / "brain"
        if brain_dir.is_dir():
            for cdir in brain_dir.iterdir():
                if not cdir.is_dir():
                    continue
                cid = cdir.name
                tfile = cdir / ".system_generated" / "logs" / "transcript.jsonl"
                if not tfile.is_file():
                    continue
                try:
                    text = tfile.read_text(encoding="utf-8", errors="replace")
                    if q.lower() in text.lower():
                        # Fetch meta
                        row = con.execute(
                            "SELECT conversation_id, title, step_count, last_modified_time, status FROM conversation_summaries WHERE conversation_id = ?",
                            (cid,),
                        ).fetchone()
                        if row:
                            matches.append(dict(row))
                        else:
                            matches.append({
                                "conversation_id": cid,
                                "title": "未知标题",
                                "step_count": 0,
                                "last_modified_time": "-",
                                "status": "unknown",
                            })
                except Exception:
                    continue

    con.close()

    if args.json:
        print(json.dumps(matches, ensure_ascii=False, indent=2))
        return

    if not matches:
        print(f"未找到与 '{q}' 相关的会话。")
        return

    print(f"找到 {len(matches)} 个匹配会话:")
    print(f"{'ID':<10} {'修改时间':<17} {'步数':<6} {'标题'}")
    print("-" * 70)
    for r in matches:
        cid_short = r["conversation_id"][:8]
        mtime = format_time(r["last_modified_time"])
        steps = str(r.get("step_count") or 0)
        title = (r.get("title") or "无标题").replace("\n", " ").strip()
        print(f"{cid_short:<10} {mtime:<17} {steps:<6} {title}")


def format_tool_call(tool: Dict[str, Any], result: Optional[str], opts: argparse.Namespace) -> str:
    name = tool.get("name", "unknown")
    args = tool.get("args") or tool.get("arguments") or {}
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except Exception:
            pass

    # Build one-line summary
    arg_summary = ""
    if isinstance(args, dict):
        for key in ("CommandLine", "toolSummary", "Path", "query", "Prompt", "Message"):
            if key in args:
                val = str(args[key]).replace("\n", " ")
                if len(val) > ARG_SUMMARY_CHARS:
                    val = val[:ARG_SUMMARY_CHARS] + "..."
                arg_summary = f"{key}: {val}"
                break
        if not arg_summary and args:
            raw = json.dumps(args, ensure_ascii=False)
            if len(raw) > ARG_SUMMARY_CHARS:
                raw = raw[:ARG_SUMMARY_CHARS] + "..."
            arg_summary = raw

    if not opts.tools:
        return f"  🔧 {name}({arg_summary})\n"

    # Expanded format for --tools
    lines = [f"  🔧 Tool Call: {name}"]
    if isinstance(args, dict) and args:
        lines.append("     Arguments:")
        for k, v in args.items():
            lines.append(f"       {k}: {json.dumps(v, ensure_ascii=False)}")
    if result is not None:
        lines.append("     Result:")
        res_str = str(result)
        if len(res_str) > TOOL_OUTPUT_CHARS and not getattr(opts, "full", False):
            res_str = res_str[:TOOL_OUTPUT_CHARS] + f"\n... [已截断，共 {len(result)} 字符]"
        for l in res_str.splitlines():
            lines.append(f"       {l}")
    return "\n".join(lines) + "\n"


def render_transcript(events: List[Dict[str, Any]], title: str, cid: str, opts: argparse.Namespace) -> str:
    out: List[str] = []
    out.append(f"# Conversation: {title or 'Untitled'}")
    out.append(f"- **ID**: `{cid}`")
    out.append(f"- **Total Steps**: {len(events)}\n")
    out.append("---\n")

    i = 0
    while i < len(events):
        ev = events[i]
        ev_type = ev.get("type")
        source = ev.get("source")
        ts = f" *({format_time(ev.get('created_at'))})*" if opts.timestamps else ""

        if ev_type == "USER_INPUT":
            content = ev.get("content") or ""
            # Strip outer <USER_REQUEST> if standard
            if content.startswith("<USER_REQUEST>\n") and content.endswith("\n</USER_REQUEST>"):
                content = content[len("<USER_REQUEST>\n"):-len("\n</USER_REQUEST>")]
            out.append(f"### 👤 User{ts}\n\n{content}\n")
            i += 1
            continue

        if ev_type == "PLANNER_RESPONSE":
            thinking = ev.get("thinking")
            if thinking and (opts.reasoning or opts.full):
                out.append(f"> 💭 **Thinking**{ts}\n>\n")
                for tl in thinking.splitlines():
                    out.append(f"> {tl}\n")
                out.append("\n")

            tool_calls = ev.get("tool_calls") or []
            content = ev.get("content")

            # Collect tool results from following GENERIC events
            if tool_calls:
                for tc in tool_calls:
                    # Look ahead for GENERIC tool output
                    tool_res: Optional[str] = None
                    if i + 1 < len(events) and events[i + 1].get("type") == "GENERIC":
                        tool_res = events[i + 1].get("content")
                        i += 1
                    out.append(format_tool_call(tc, tool_res, opts))

            if content:
                out.append(f"### 🤖 Assistant{ts}\n\n{content}\n")

            i += 1
            continue

        if ev_type == "SYSTEM_MESSAGE" and (opts.full or opts.timestamps):
            out.append(f"> ⚙️ **System**{ts}: {ev.get('content')}\n")
            i += 1
            continue

        if ev_type == "GENERIC" and opts.full:
            out.append(f"> 📄 **Generic**: {ev.get('content')}\n")
            i += 1
            continue

        i += 1

    return "\n".join(out)


def cmd_show(args: argparse.Namespace) -> None:
    con = connect_db(args.data_dir)
    cid = resolve_session_id(con, args.id)
    summary = con.execute(
        "SELECT title, last_modified_time FROM conversation_summaries WHERE conversation_id = ?",
        (cid,),
    ).fetchone()
    title = summary["title"] if summary else "Untitled"
    con.close()

    logs_dir = args.data_dir / "brain" / cid / ".system_generated" / "logs"
    tfile = logs_dir / "transcript.jsonl"
    if not tfile.is_file():
        # Check full
        tfile = logs_dir / "transcript_full.jsonl"

    if not tfile.is_file():
        sys.stderr.write(f"错误: 会话逐字记录文件不存在: {tfile}\n")
        sys.exit(1)

    events: List[Dict[str, Any]] = []
    with open(tfile, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue

    rendered = render_transcript(events, title, cid, args)

    if args.export:
        out_path = Path(args.export)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered, encoding="utf-8")
        print(f"已导出到: {out_path}")
    else:
        print(rendered)


def main() -> None:
    parser = argparse.ArgumentParser(description="Antigravity 会话只读读取器")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=default_data_dir(),
        help="Antigravity 数据存储目录 (默认: ~/.gemini/antigravity)",
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    # list
    p_list = sub.add_parser("list", help="列出最近会话")
    p_list.add_argument("--limit", type=int, default=20, help="最多显示条数 (默认 20)")
    p_list.add_argument("--all", action="store_true", help="显示全部会话")
    p_list.add_argument("--json", action="store_true", help="JSON 格式输出")
    p_list.set_defaults(func=cmd_list)

    # find
    p_find = sub.add_parser("find", help="按关键词搜索会话 (FTS 全文搜索)")
    p_find.add_argument("query", help="搜索词")
    p_find.add_argument("--scan", action="store_true", help="全量扫描各会话 transcript 文本")
    p_find.add_argument("--json", action="store_true", help="JSON 格式输出")
    p_find.set_defaults(func=cmd_find)

    # show
    p_show = sub.add_parser("show", help="渲染指定会话逐字记录")
    p_show.add_argument("id", help="会话 ID 或前缀 (如 5339)")
    p_show.add_argument("--tools", action="store_true", help="展开工具参数与执行输出")
    p_show.add_argument("--reasoning", action="store_true", help="显示模型思考链过程")
    p_show.add_argument("--full", action="store_true", help="包含系统消息与未截断原始数据")
    p_show.add_argument("--timestamps", action="store_true", help="逐条显示时间戳")
    p_show.add_argument("--export", type=Path, help="导出为 Markdown 文件路径")
    p_show.set_defaults(func=cmd_show)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
