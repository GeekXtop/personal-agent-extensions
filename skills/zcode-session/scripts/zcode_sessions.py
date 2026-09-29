#!/usr/bin/env python3
"""Read ZCode session transcripts out of ZCode's SQLite store, read-only.

ZCode keeps every session in one SQLite file (``~/.zcode/cli/db/db.sqlite`` by
default, override with ``--db`` or ``ZCODE_DB``). A session's transcript is the
``part`` rows of its ``message`` rows, each a JSON document discriminated by
``type``. This reader opens the file through a ``mode=ro`` URI so a running
ZCode process keeps owning it, and renders the transcript at three noise
levels: summary (default), ``--tools``, ``--reasoning``, ``--full``.

Companion to skills/zcode-session/SKILL.md, which documents the field map.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

# Parts that carry no content of their own; they only mark step boundaries.
STEP_TYPES = {"step-start", "step-finish"}

# Input keys that identify a tool call better than the raw JSON blob does.
TOOL_HINTS = ("command", "file_path", "path", "pattern", "description", "prompt", "url")


def default_db() -> Path:
    """Return the store location: ``ZCODE_DB`` when set, else ZCode's own path."""
    override = os.environ.get("ZCODE_DB")
    if override:
        return Path(override)
    return Path.home() / ".zcode" / "cli" / "db" / "db.sqlite"


def connect(db: Path) -> sqlite3.Connection:
    """Open ``db`` read-only. Raises SystemExit when it is missing or not a store."""
    if not db.is_file():
        raise SystemExit(f"zcode store not found: {db} (pass --db or set ZCODE_DB)")
    uri = "file:" + urllib.parse.quote(db.as_posix(), safe="/:") + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    con.row_factory = sqlite3.Row
    try:
        con.execute("SELECT 1 FROM session LIMIT 1")
    except sqlite3.OperationalError as exc:
        con.close()
        raise SystemExit(f"{db} is not a zcode session store: {exc}") from exc
    return con


def load(raw: str | None) -> dict:
    """Parse a stored JSON document; unreadable rows degrade to an empty document."""
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def fmt_time(ms: Any, utc: bool) -> str:
    """Render a millisecond epoch stamp in local time, or UTC with ``utc``."""
    if not isinstance(ms, (int, float)) or ms <= 0:
        return "?"
    moment = datetime.fromtimestamp(ms / 1000, tz=timezone.utc)
    if not utc:
        moment = moment.astimezone()
    return moment.strftime("%Y-%m-%d %H:%M:%S")


def one_line(text: Any, width: int) -> str:
    """Collapse ``text`` to a single whitespace-normalized line of at most ``width``."""
    flat = " ".join(str(text).split())
    return flat if len(flat) <= width else flat[: width - 1] + "…"


def human_bytes(count: int) -> str:
    """Render a byte count compactly."""
    if count < 1024:
        return f"{count} B"
    if count < 1024 * 1024:
        return f"{count / 1024:.1f} KB"
    return f"{count / (1024 * 1024):.1f} MB"


# --- session lookup ---------------------------------------------------------


def resolve_session(con: sqlite3.Connection, token: str) -> sqlite3.Row:
    """Resolve a full session id or an unambiguous id prefix."""
    rows = con.execute(
        "SELECT * FROM session WHERE id = ? OR id LIKE ? || '%' ORDER BY time_updated DESC",
        (token, token),
    ).fetchall()
    if not rows:
        raise SystemExit(f"no zcode session matches {token!r}")
    exact = [row for row in rows if row["id"] == token]
    if len(exact) == 1:
        return exact[0]
    if len(rows) > 1:
        listed = ", ".join(row["id"] for row in rows[:8])
        raise SystemExit(f"ambiguous session prefix {token!r} matches {len(rows)}: {listed}")
    return rows[0]


def subagent_counts(con: sqlite3.Connection, session_id: str) -> int:
    """Count sessions whose parent is ``session_id``."""
    return con.execute(
        "SELECT count(*) FROM session WHERE parent_id = ?", (session_id,)
    ).fetchone()[0]


# --- rendering --------------------------------------------------------------


def tool_summary(part: dict, width: int) -> str:
    """One line naming a tool call, its target, and its outcome."""
    state = part.get("state") or {}
    status = state.get("status") or "unknown"
    payload = state.get("input") or {}
    hint = ""
    if isinstance(payload, dict):
        for key in TOOL_HINTS:
            if payload.get(key):
                hint = one_line(payload[key], width)
                break
    name = part.get("tool") or "?"
    line = f"  ▸ {name}"
    if hint:
        line += f" · {hint}"
    if status == "completed":
        output = state.get("output")
        size = len(output) if isinstance(output, str) else 0
        line += f" · ok{'' if not size else f' · {human_bytes(size)}'}"
    elif status in {"error", "pending", "running"}:
        detail = state.get("error") or (state.get("metadata") or {}).get("modelContent") or ""
        line += f" · {status}"
        if detail:
            line += f"：{one_line(detail, width * 2)}"
    else:
        line += f" · {status}"
    return line


def tool_detail(part: dict, max_chars: int) -> list[str]:
    """Indented input/output block for ``--tools``."""
    state = part.get("state") or {}
    lines = []
    payload = state.get("input")
    if payload is not None:
        lines.append("    in  : " + one_line(json.dumps(payload, ensure_ascii=False), max_chars))
    output = state.get("output")
    if isinstance(output, str) and output:
        body = output if len(output) <= max_chars else output[:max_chars]
        rows = body.splitlines() or [""]
        lines.append("    out : " + rows[0])
        lines.extend("          " + row for row in rows[1:])
        if len(body) < len(output):
            lines.append(f"          … 截断（共 {human_bytes(len(output))}）")
    if state.get("error"):
        lines.append("    err : " + one_line(state["error"], max_chars))
    return lines


def timeline_line(part: dict) -> str | None:
    """Separator text for a timeline part."""
    kind = part.get("timelineType")
    if kind == "model_change":
        before = (part.get("fromModelSelection") or {}).get("label")
        after = (part.get("toModelSelection") or {}).get("label")
        return f"--- 模型切换：{before or '?'} → {after or '?'} ---"
    if kind == "session_fork":
        return f"--- 会话分叉自 {part.get('parentSessionId') or '?'} ---"
    if kind:
        return f"--- {kind} ---"
    return None


def render_part(part: dict, args: argparse.Namespace) -> list[str]:
    """Render one part at the requested noise level."""
    kind = part.get("type")
    if kind == "text":
        return [str(part.get("text") or "").strip()]
    if kind == "reasoning":
        return ["  〔思考〕" + one_line(part.get("text"), 400)] if args.reasoning else []
    if kind == "tool":
        lines = [tool_summary(part, 60)]
        if args.tools:
            lines.extend(tool_detail(part, args.max_chars))
        return lines
    if kind == "timeline":
        line = timeline_line(part)
        return [line] if line else []
    if kind == "compaction":
        trigger = part.get("trigger") or part.get("auto") and "auto" or "manual"
        return [f"--- 上下文压缩（{trigger}/{part.get('compactReason') or '?'}）---"]
    if kind == "file":
        return [f"  [附件] {part.get('filename') or '?'}（{part.get('mime') or '?'}）"]
    if kind in STEP_TYPES:
        return [f"  -- {kind} --"] if args.full else []
    if kind:
        return [f"  [{kind}]"]
    return []


def message_rows(con: sqlite3.Connection, session_id: str) -> list[sqlite3.Row]:
    """Message rows of a session in transcript order, each with its parts loaded."""
    return con.execute(
        """
        SELECT m.id AS mid, COALESCE(m.sequence, 0) AS mseq, m.time_created AS mtime,
               m.data AS mdata, p.sequence AS pseq, p.data AS pdata
        FROM message m
        LEFT JOIN part p ON p.message_id = m.id
        WHERE m.session_id = ?
        ORDER BY COALESCE(m.sequence, 0), m.time_created, COALESCE(p.sequence, 0)
        """,
        (session_id,),
    ).fetchall()


def render_transcript(con: sqlite3.Connection, session: sqlite3.Row, args: argparse.Namespace) -> str:
    """Render the whole stored session at the requested noise level."""
    out = [f"# {session['title']}", ""]
    kind = session["task_type"]
    if session["parent_id"]:
        kind += f"，父会话 {session['parent_id']}"
    children = subagent_counts(con, session["id"])
    if children:
        kind += f"，子会话 {children}"
    out.append(f"- 会话：{session['id']}（{kind}）")
    out.append(f"- 目录：{session['directory']}")
    out.append(f"- 时间：{fmt_time(session['time_created'], args.utc)} → "
               f"{fmt_time(session['time_updated'], args.utc)}")
    if session["time_archived"]:
        out.append(f"- 归档于：{fmt_time(session['time_archived'], args.utc)}")
    out.append("")

    models: list[str] = []
    totals = {"input": 0, "output": 0, "total": 0}
    blocks: list[list[str]] = []
    hidden = 0

    for row in message_rows(con, session["id"]):
        data = load(row["mdata"])
        if not blocks or blocks[-1][0] != row["mid"]:
            blocks.append([row["mid"], row["mseq"], data, []])
        part = load(row["pdata"]) if row["pdata"] else None
        if part:
            blocks[-1][3].append(part)

    turns = 0
    for _, _, data, parts in blocks:
        semantics = data.get("semantics") or {}
        if semantics.get("uiVisibility") == "hidden" and not args.full:
            hidden += 1
            continue
        role = data.get("role")
        if role == "user":
            turns += 1
        model = data.get("modelId")
        if role == "assistant" and model and model not in models:
            models.append(model)
        tokens = data.get("tokens") or {}
        for key in totals:
            value = tokens.get(key)
            if isinstance(value, int):
                totals[key] += value

        body = [line for part in parts for line in render_part(part, args) if line]
        if not body:
            continue
        # A message holding only separators (model switch, compaction) is a divider,
        # not a speaker; a role header above it would attribute it to the assistant.
        if all(line.startswith("---") for line in body):
            out.extend(body)
            out.append("")
            continue
        header = "**用户**" if role == "user" else "**助手**"
        if role == "assistant" and model:
            header += f" · {model}"
        header += f" · {fmt_time((data.get('time') or {}).get('created'), args.utc)}"
        out.extend([header, ""])
        out.extend(body)
        out.append("")

    summary = [f"- 轮次：{turns}；消息 {len(blocks)} 条" + (f"（隐藏 {hidden} 条未显示）" if hidden else "")]
    if models:
        summary.append("- 模型：" + "、".join(models))
    if totals["total"] or totals["input"]:
        summary.append(f"- 用量：输入 {totals['input']:,} / 输出 {totals['output']:,} / "
                       f"合计 {totals['total']:,}")
    out[3:3] = summary
    return "\n".join(out).rstrip() + "\n"


# --- commands ---------------------------------------------------------------


def session_line(row: sqlite3.Row, args: argparse.Namespace) -> str:
    """One listing row: time, id, type, title, directory."""
    tags = []
    if row["task_type"] != "interactive":
        tags.append(row["task_type"])
    if row["time_archived"]:
        tags.append("archived")
    tag = f" [{', '.join(tags)}]" if tags else ""
    return (f"{fmt_time(row['time_updated'], args.utc)}  {row['id']}{tag}  "
            f"{row['title']}\n    {row['directory']}")


def session_dict(row: sqlite3.Row, args: argparse.Namespace) -> dict:
    """JSON projection of a session row."""
    return {
        "id": row["id"],
        "title": row["title"],
        "task_type": row["task_type"],
        "parent_id": row["parent_id"],
        "directory": row["directory"],
        "updated": fmt_time(row["time_updated"], args.utc),
        "created": fmt_time(row["time_created"], args.utc),
        "archived": bool(row["time_archived"]),
    }


def cmd_list(con: sqlite3.Connection, args: argparse.Namespace) -> None:
    """List recent sessions, main sessions only unless ``--all``."""
    where, params = [], []
    if not args.all:
        where.append("parent_id IS NULL")
        where.append("time_archived IS NULL")
    if args.project:
        where.append("(title LIKE ? OR directory LIKE ? OR id LIKE ?)")
        params.extend([f"%{args.project}%"] * 3)
    sql = "SELECT * FROM session"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY time_updated DESC LIMIT ?"
    rows = con.execute(sql, (*params, args.limit)).fetchall()
    if args.json:
        print(json.dumps([session_dict(row, args) for row in rows], ensure_ascii=False, indent=2))
        return
    for row in rows:
        print(session_line(row, args))


def cmd_find(con: sqlite3.Connection, args: argparse.Namespace) -> None:
    """Find sessions whose title or visible transcript text matches a keyword."""
    like = f"%{args.keyword}%"
    rows = con.execute(
        """
        SELECT s.*, (
          SELECT count(*) FROM part p
          WHERE p.session_id = s.id
            AND json_extract(p.data, '$.type') = 'text'
            AND json_extract(p.data, '$.text') LIKE ?
        ) AS hits
        FROM session s
        WHERE s.title LIKE ?
           OR EXISTS (
             SELECT 1 FROM part p
             WHERE p.session_id = s.id
               AND json_extract(p.data, '$.type') = 'text'
               AND json_extract(p.data, '$.text') LIKE ?
           )
        ORDER BY s.time_updated DESC
        LIMIT ?
        """,
        (like, like, like, args.limit),
    ).fetchall()
    if args.json:
        payload = [{**session_dict(row, args), "hits": row["hits"]} for row in rows]
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    if not rows:
        print(f"没有匹配 {args.keyword!r} 的会话")
        return
    for row in rows:
        print(session_line(row, args))
        if row["hits"]:
            print(f"    正文命中 {row['hits']} 段")


def cmd_show(con: sqlite3.Connection, args: argparse.Namespace) -> None:
    """Print one session's transcript."""
    session = resolve_session(con, args.session)
    text = render_transcript(con, session, args)
    if args.export:
        target = Path(args.export)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
        print(f"已导出 {session['id']} → {target}")
        return
    print(text, end="")


def build_parser() -> argparse.ArgumentParser:
    """Assemble the CLI; global flags work before or after the subcommand."""
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--db", default=argparse.SUPPRESS,
                        help="zcode SQLite store (default: %%USERPROFILE%%/.zcode/cli/db/db.sqlite)")
    common.add_argument("--utc", action="store_true", default=argparse.SUPPRESS,
                        help="render timestamps in UTC instead of local time")

    parser = argparse.ArgumentParser(
        prog="zcode_sessions.py", parents=[common],
        description="Read-only reader for ZCode's session store.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", parents=[common], help="recent sessions")
    p_list.add_argument("--limit", type=int, default=30)
    p_list.add_argument("--all", action="store_true", help="include subagents and archived")
    p_list.add_argument("--project", help="filter by title/directory/id substring")
    p_list.add_argument("--json", action="store_true")
    p_list.set_defaults(func=cmd_list)

    p_find = sub.add_parser("find", parents=[common], help="search titles and transcript text")
    p_find.add_argument("keyword")
    p_find.add_argument("--limit", type=int, default=20)
    p_find.add_argument("--json", action="store_true")
    p_find.set_defaults(func=cmd_find)

    p_show = sub.add_parser("show", parents=[common], help="print one transcript")
    p_show.add_argument("session", help="full session id or an unambiguous prefix")
    p_show.add_argument("--tools", action="store_true", help="expand tool input and output")
    p_show.add_argument("--reasoning", action="store_true", help="include thinking parts")
    p_show.add_argument("--full", action="store_true",
                        help="everything: tools, reasoning, and hidden messages")
    p_show.add_argument("--max-chars", type=int, default=2000, help="tool output budget")
    p_show.add_argument("--export", metavar="PATH", help="write the transcript to PATH instead")
    p_show.set_defaults(func=cmd_show)

    return parser


def main(argv: Iterable[str] | None = None) -> int:
    """Entry point; returns a process exit code."""
    # ZCode transcripts are UTF-8 regardless of the console code page.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass

    args = build_parser().parse_args(list(argv) if argv is not None else None)
    if getattr(args, "full", False):
        args.tools = True
        args.reasoning = True
    args.db = Path(getattr(args, "db", None) or default_db())
    args.utc = bool(getattr(args, "utc", False))

    con = connect(args.db)
    try:
        args.func(con, args)
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
