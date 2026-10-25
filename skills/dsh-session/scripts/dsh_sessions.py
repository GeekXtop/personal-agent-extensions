#!/usr/bin/env python3
"""dsh_sessions.py — read DSH (DeepSeek Harness) session transcripts. Read-only.

Store layout (measured 2026-10-15):
  ~/.dsh/sessions/<cwd-munged>/<session-id>/session.vN.jsonl.zstd
      one zstd-compressed JSONL per session; first record is a `session`
      header, every later record is an event {type, seq, time, data}.
      N = 4, 3, 2 with identical record schema — use the highest present
      (on real data most older sessions are v3-only).
  ~/.dsh/session-query.db
      archived-session index with an FTS5 table (persisted_docs). Coverage
      is best-effort and NOT continuously maintained (measured: the index
      stalled at an old date while most v4 sessions were absent). Negative
      results are never authoritative; use list / find --scan for the full
      set.
"""

import argparse
import io
import json
import sqlite3
import sys
import time
from pathlib import Path

try:
    import zstandard
except ImportError:
    sys.exit(
        "缺少 zstandard 依赖。请按技能说明运行：\n"
        "  uv run --with zstandard --no-project python scripts/dsh_sessions.py ..."
    )

SESSIONS_ROOT = Path.home() / ".dsh" / "sessions"
QUERY_DB = Path.home() / ".dsh" / "session-query.db"

# Record types rendered in the default tier; everything else is telemetry
# (turn/start, step/*, request/*, session-log-*, approval/policy, ...) and is
# only counted, never printed.
INTERESTING = {
    "session",
    "session/title",
    "user/message",
    "assistant/message",
    "tool/call",
    "tool/result",
}

ARG_SUMMARY_CHARS = 120
TOOL_OUTPUT_CHARS = 4000


def fmt_time(ms):
    if not ms:
        return "?"
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ms / 1000))


def ts_tag(rec, opts):
    return f" · {fmt_time(rec.get('time'))}" if getattr(opts, "timestamps", False) else ""


def read_text(zst_path):
    """Whole-file decompress across frames, raising on truncated tails.

    DSH appends to session files, so one file is many zstd frames —
    decompress() would silently return only the first frame (measured:
    204 bytes of a 1MB transcript), and stream_reader silently returns
    whatever it can on an incomplete tail. Walking decompressobj() frame
    by frame raises ZstdError when a frame does not complete.
    """
    with open(zst_path, "rb") as f:
        blob = f.read()
    dctx = zstandard.ZstdDecompressor()
    parts = []
    data = blob
    while data:
        dobj = dctx.decompressobj()
        out = dobj.decompress(data)
        if not dobj.eof:
            raise zstandard.ZstdError("truncated frame at byte %d" % (len(blob) - len(data)))
        parts.append(out)
        data = dobj.unused_data
    return b"".join(parts).decode("utf-8", errors="replace")


def iter_records(zst_path):
    for line in read_text(zst_path).splitlines():
        line = line.strip()
        if line:
            yield json.loads(line)


def block_text(blocks):
    parts = []
    if isinstance(blocks, str):
        return blocks
    for b in blocks or []:
        if not isinstance(b, dict):
            continue
        if isinstance(b.get("text"), str):
            parts.append(b["text"])
        elif b.get("type") == "image":
            parts.append("[图片]")
        elif b.get("type") == "tool-result" and isinstance(b.get("content"), list):
            parts.append(block_text(b["content"]))
    return "\n".join(parts)


def session_dirs():
    """All session directories under ~/.dsh/sessions, newest file first."""
    out = []
    if not SESSIONS_ROOT.is_dir():
        return out
    for group in SESSIONS_ROOT.iterdir():
        if not group.is_dir():
            continue
        for d in group.glob("session-*"):
            if d.is_dir():
                for ver in (4, 3, 2):
                    zst = d / f"session.v{ver}.jsonl.zstd"
                    if zst.is_file():
                        out.append((zst.stat().st_mtime, d, zst))
                        break
    out.sort(reverse=True)
    return out


def peek_meta(zst_path):
    """Header + last session/title event, validated against truncation.

    Full decompress is cheap (measured: all 77 transcripts in <1s), and the
    first title event can be a placeholder (cwd, raw input) that a later
    event replaces with the real title, so take the last to match `show`.
    Sets header["_unreadable"] when frame validation fails (DSH still
    writing, or corrupted).
    """
    header, title = {}, None
    try:
        for i, line in enumerate(read_text(zst_path).splitlines()):
            if i == 0:
                try:
                    header = json.loads(line)
                except ValueError:
                    pass
            elif '"session/title"' in line:
                try:
                    title = (json.loads(line).get("data") or {}).get("title") or title
                except ValueError:
                    pass
    except (zstandard.ZstdError, OSError):
        header["_unreadable"] = True
    return header, title


def resolve_session(prefix):
    """Accept `session-<uuid>`, a bare uuid, or any unique prefix of either."""
    needle = prefix.strip().strip("\"'")
    if needle.startswith("sess_"):  # zcode-style id handed in by mistake
        sys.exit(f"'{prefix}' 是 ZCode 会话 id（sess_ 前缀）。DSH 会话 id 形如 session-<uuid>，请用 zcode-session 技能查 ZCode 会话。")
    if needle.startswith("session-"):
        needle = needle[len("session-"):]
    if not needle:
        sys.exit("空的会话 id")
    hits = []
    for _, d, zst in session_dirs():
        uuid_part = d.name[len("session-"):]
        if d.name == f"session-{needle}" or uuid_part.startswith(needle):
            hits.append((d, zst))
    if not hits:
        sys.exit(f"在 {SESSIONS_ROOT} 下找不到前缀为 '{prefix}' 的会话。先用 list 查看现有会话。")
    if len(hits) > 1:
        lines = [f"  session-{d.name[len('session-'):]}" for d, _ in hits[:10]]
        sys.exit("前缀不唯一，命中 {} 个会话：\n{}".format(len(hits), "\n".join(lines)))
    return hits[0]


def open_db_ro():
    if not QUERY_DB.is_file():
        return None
    # Path.as_uri() percent-encodes; sqlite accepts it on Windows.
    try:
        return sqlite3.connect(f"{QUERY_DB.as_uri()}?mode=ro", uri=True)
    except sqlite3.Error:
        return None


def cmd_list(args):
    rows = []
    for mtime, d, zst in session_dirs():
        header, title = peek_meta(zst)
        rows.append(
            {
                "id": d.name,
                "created": header.get("createdAt"),
                "cwd": header.get("cwd", "?"),
                "title": title,
                "unreadable": bool(header.get("_unreadable")),
                "dir": str(d.parent.name),
                "mtime": mtime,
            }
        )
        if not args.all and len(rows) >= args.limit:
            break
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    if not rows:
        print(f"{SESSIONS_ROOT} 下没有会话")
        return
    scope = "全部" if args.all else f"最近 {len(rows)}"
    print(f"DSH 会话（{scope}，按最后写入排序；新会话一定在此可见）:\n")
    for r in rows:
        warn = " · ⚠ 文件不可读（正在写入或损坏）" if r["unreadable"] else ""
        print(
            f"{r['id']}\n"
            f"    {r['title'] or '(无标题)'}{warn}\n"
            f"    最后写入 {fmt_time(r['mtime'] * 1000)} · 创建 {fmt_time(r['created'])} · cwd={r['cwd']}"
        )
    if not args.all:
        print("\n(--all 查看全部；find --scan 按内容搜索全部会话文件)")


def scan_sessions(terms, limit):
    """Case-insensitive substring search over every session file (AND).

    CJK text is stored literally in the JSONL (measured), so scanning the
    raw lines finds substrings the FTS tokenizer cannot. session_dirs()
    is already newest-first, so the first `limit` hits are the newest.
    Returns (hits, unreadable_count); unreadable files are skipped.
    """
    hits = []
    unreadable = 0
    for mtime, d, zst in session_dirs():
        title, snip = None, None
        try:
            text = read_text(zst)
        except (zstandard.ZstdError, OSError):
            unreadable += 1
            continue
        for line in text.splitlines():
            if '"session/title"' in line:
                try:
                    title = (json.loads(line).get("data") or {}).get("title") or title
                except ValueError:
                    pass
            low = line.casefold()
            if snip is None and all(t in low for t in terms):
                pos = min(p for p in (low.find(t) for t in terms) if p >= 0)
                snip = line[max(0, pos - 60):pos + 80].replace("\\n", " ").strip()
        if snip is not None:
            hits.append((mtime, d.name, title, snip))
            if len(hits) >= limit:
                break
    return hits, unreadable


def fts_match_query(query):
    """Quote each whitespace-separated term and join with AND.

    Raw input handed to MATCH breaks on FTS5 syntax chars (`-` `+` `:` `*`),
    so every term must be wrapped in double quotes ("" escapes a quote).
    """
    terms = [w.replace('"', '""') for w in query.split()]
    if not terms:
        return None
    return " AND ".join(f'"{t}"' for t in terms)


def cmd_find(args):
    terms = [t.casefold() for t in args.query.split()]
    if not terms:
        sys.exit("空的搜索词")
    if getattr(args, "scan", False):
        hits, unreadable = scan_sessions(terms, args.limit)
        if args.json:
            print(json.dumps(
                [{"id": sid, "time": mtime * 1000, "title": title, "snippet": snip}
                 for mtime, sid, title, snip in hits],
                ensure_ascii=False, indent=2))
            return
        if not hits:
            print(f"扫描全部会话文件后没有匹配 '{args.query}' 的内容。")
        else:
            print(f"子串扫描全部会话文件，命中 {len(hits)} 个（按最后写入排序）：\n")
            for mtime, sid, title, snip in hits:
                print(f"{sid}\n    {fmt_time(mtime * 1000)} · {title or '(无标题)'}\n    … {snip} …")
        if unreadable:
            print(f"\n（{unreadable} 个正文文件不可读，已跳过）")
        return
    db = open_db_ro()
    if db is None:
        sys.exit(f"找不到或打不开 {QUERY_DB}。可用 find --scan 直接扫会话文件，或 list + show 逐个读。")
    match = fts_match_query(args.query)
    try:
        rows = db.execute(
            "SELECT session_id, type, time, snippet(persisted_docs, 0, '[', ']', ' … ', 14) "
            "FROM persisted_docs WHERE persisted_docs MATCH ? "
            "ORDER BY time DESC LIMIT ?",
            (match, args.limit),
        ).fetchall()
    except sqlite3.Error as e:
        sys.exit(f"FTS 检索失败：{e}")
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2, default=str))
        return
    if not rows:
        print(
            f"归档索引中没有匹配 '{args.query}' 的内容。\n"
            "注意：索引不保证收录所有会话（实测并非持续更新），阴性结果不可信。\n"
            "用 find --scan 扫全部会话文件，或用 list 找到 id 后直接 show。"
        )
        return
    print(f"在归档索引中命中 {len(rows)} 条（索引只含已归档会话，可能漏掉最新的）：\n")
    for sid, rtype, ts, snip in rows:
        print(f"{sid}\n    {fmt_time(ts)} [{rtype}] {snip}")


def render_record(rec, out, opts, stats):
    rtype = rec.get("type", "")
    data = rec.get("data") or {}

    if rtype == "session/title":
        title = data.get("title")
        if title:
            stats["title"] = title
        return
    if rtype == "user/message":
        kind = (data.get("source") or {}).get("kind", "user")
        text = block_text(data.get("content")).strip()
        if not text:
            return
        if kind == "user":
            out.append(f"\n【用户{ts_tag(rec, opts)}】\n{text}\n")
        elif opts.full:
            out.append(f"\n【注入 · {kind}{ts_tag(rec, opts)}】\n{text}\n")
        return
    if rtype == "assistant/message":
        for b in data.get("message", {}).get("content") or []:
            btype = b.get("type")
            text = b.get("text", "")
            if btype == "text" and text.strip():
                out.append(f"\n【助手{ts_tag(rec, opts)}】\n{text}\n")
            elif btype == "reasoning" and text.strip() and opts.reasoning:
                out.append(f"\n【思考{ts_tag(rec, opts)}】\n{text}\n")
        return
    if rtype == "tool/call":
        name = data.get("name", "?")
        raw_args = data.get("arguments", "")
        try:
            args_pretty = json.dumps(json.loads(raw_args), ensure_ascii=False)
        except (TypeError, ValueError):
            args_pretty = str(raw_args)
        if opts.tools:
            out.append(f"\n  → 工具 {name}{ts_tag(rec, opts)}\n     参数: {args_pretty}")
        else:
            summary = args_pretty[:ARG_SUMMARY_CHARS] + ("…" if len(args_pretty) > ARG_SUMMARY_CHARS else "")
            out.append(f"  · {name}({summary})")
        stats["calls"][data.get("callId")] = name
        return
    if rtype == "tool/result":
        if not opts.tools:
            return
        msg = data.get("message") or {}
        call_id = msg.get("toolCallId") or (msg.get("source") or {}).get("callId")
        name = stats["calls"].get(call_id, call_id or "?")
        blocks = msg.get("content") or []
        is_err = any(isinstance(b, dict) and b.get("isError") for b in blocks)
        body = block_text(blocks) or json.dumps(blocks, ensure_ascii=False)
        body = body.strip()
        if len(body) > TOOL_OUTPUT_CHARS:
            body = body[:TOOL_OUTPUT_CHARS] + f" …[截断，全长 {len(body)} 字符]"
        flag = "[错误] " if is_err else ""
        out.append(f"  ← {flag}{name} 结果{ts_tag(rec, opts)}:\n     {body.replace(chr(10), chr(10) + '     ')}\n")
        return


def cmd_show(args):
    d, zst = resolve_session(args.session)
    out = []
    stats = {"title": None, "calls": {}, "count": 0}
    header = {}
    truncated = False
    try:
        for rec in iter_records(zst):
            stats["count"] += 1
            if rec.get("type") == "session":
                header = rec
            elif rec.get("type") in INTERESTING:
                render_record(rec, out, args, stats)
    except (zstandard.ZstdError, OSError):
        truncated = True  # DSH may still be writing; keep the readable part
    meta = (
        f"== DSH 会话 {d.name} ==\n"
        f"标题: {stats['title'] or '(无)'}\n"
        f"cwd: {header.get('cwd', '?')}    创建: {fmt_time(header.get('createdAt'))}\n"
        f"记录总数: {stats['count']}    层级: {args.tier_label}\n"
    )
    if truncated:
        meta += "⚠ 正文文件末尾不可读（正在写入或已损坏），以上为可读部分\n"
    text = meta + "\n" + "\n".join(out)
    if args.export:
        Path(args.export).write_text(text, encoding="utf-8")
        print(f"已导出到 {args.export}（{stats['count']} 条记录）")
    else:
        print(text)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="只读查看 DSH 会话记录")
    sub = p.add_subparsers(dest="cmd", required=True)

    lp = sub.add_parser("list", help="列出会话（直接读文件系统，含最新会话）")
    lp.add_argument("--limit", type=int, default=20)
    lp.add_argument("--all", action="store_true", help="列出全部，不限条数")
    lp.add_argument("--json", action="store_true")
    lp.set_defaults(func=cmd_list)

    fp = sub.add_parser("find", help="搜索会话内容：默认走归档索引（快，收录不保证），--scan 扫全部会话文件（慢，完备）")
    fp.add_argument("query")
    fp.add_argument("--scan", action="store_true", help="跳过索引，流式扫描全部会话文件做子串匹配（含新会话与中文子串）")
    fp.add_argument("--limit", type=int, default=30)
    fp.add_argument("--json", action="store_true")
    fp.set_defaults(func=cmd_find)

    sp = sub.add_parser("show", help="读取一个会话（id 前缀即可，如 82dec3ad）")
    sp.add_argument("session")
    sp.add_argument("--tools", action="store_true", help="展开工具的完整参数与输出")
    sp.add_argument("--reasoning", action="store_true", help="显示助手思考块")
    sp.add_argument("--full", action="store_true", help="额外显示注入消息（agent-instructions/runtime-context 等）")
    sp.add_argument("--timestamps", action="store_true", help="每条消息与工具调用标注时间")
    sp.add_argument("--export", help="导出为 Markdown 文件")
    sp.set_defaults(func=cmd_show, tier_label="正文+工具摘要")

    def apply_tier(args):
        args.tools = getattr(args, "tools", False)
        args.reasoning = getattr(args, "reasoning", False)
        args.full = getattr(args, "full", False)
        tiers = [t for t, on in (("工具", args.tools), ("思考", args.reasoning), ("注入消息", args.full)) if on]
        args.tier_label = "正文+" + "+".join(tiers) if tiers else "正文+工具摘要"

    args = p.parse_args()
    apply_tier(args)
    args.func(args)


if __name__ == "__main__":
    main()
