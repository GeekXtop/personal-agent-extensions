#!/usr/bin/env python3
"""selftest.py — 用临时目录里的合成会话数据自测 dsh_sessions 核心路径。

不触碰真实数据（SESSIONS_ROOT 被指向临时目录）。运行方式：

  uv run --with zstandard --no-project python scripts/selftest.py

覆盖评审点名的三类缺陷场景（v3 会话可见性、前缀撞车、中文子串）加上
截断文件容错、isError/图片/占位标题渲染、timestamps、FTS 转义。
"""

import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path

import zstandard

sys.dont_write_bytecode = True  # keep __pycache__ out of the skill dir
sys.path.insert(0, str(Path(__file__).resolve().parent))
import dsh_sessions as ds  # noqa: E402

FAILURES = []


def check(name, cond, detail=""):
    mark = "PASS" if cond else "FAIL"
    suffix = f" — {detail}" if detail and not cond else ""
    print(f"  [{mark}] {name}{suffix}")
    if not cond:
        FAILURES.append(name)


def rec(rtype, seq, data, t=1700000000000):
    return {"type": rtype, "seq": seq, "time": t, "data": data}


def write_session(group, sid, records, version=4, truncate=False):
    d = Path(group) / sid
    d.mkdir(parents=True)
    buf = "\n".join(json.dumps(r, ensure_ascii=False) for r in records)
    blob = zstandard.ZstdCompressor().compress(buf.encode("utf-8"))
    if truncate:
        blob = blob[: len(blob) // 2]
    (d / f"session.v{version}.jsonl.zstd").write_bytes(blob)


def main():
    tmp = tempfile.mkdtemp(prefix="dsh-selftest-")
    ds.SESSIONS_ROOT = Path(tmp)
    g1 = Path(tmp) / "projA"

    s_alpha = [
        rec("session", 0, {"id": "session-aaaa1111", "createdAt": 1700000000000, "cwd": "X:/y"}),
        rec("session/title", 1, {"title": "X:/y"}, 1700000001000),  # 占位标题（cwd 形态）
        rec("user/message", 2, {"content": [
            {"type": "text", "text": "看看缓存策略"},
            {"type": "image", "source": {}},
        ]}, 1700000002000),
        rec("tool/call", 3, {"name": "Bash", "arguments": "{}", "callId": "c1"}, 1700000003000),
        rec("tool/result", 4, {"message": {"source": {"callId": "c1"}, "content": [
            {"type": "tool-result", "toolCallId": "c1", "content": [{"type": "text", "text": "boom"}], "isError": True},
        ]}}, 1700000004000),
        rec("session/title", 5, {"title": "真标题甲"}, 1700000005000),
    ]
    s_beta = [
        rec("session", 0, {"id": "session-bbbb2222", "createdAt": 1700000000000, "cwd": "X:/y"}),
        rec("session/title", 1, {"title": "三号会话"}),
        rec("user/message", 2, {"content": [{"type": "text", "text": "v3 会话可见吗"}]}),
    ]
    s_c1 = [rec("session", 0, {"id": "session-cccc3333-1111", "createdAt": 1, "cwd": "X"}),
            rec("session/title", 1, {"title": "撞车一"})]
    s_c2 = [rec("session", 0, {"id": "session-cccc3333-2222", "createdAt": 2, "cwd": "X"}),
            rec("session/title", 1, {"title": "撞车二"})]
    s_trunc = [
        rec("session", 0, {"id": "session-dddd4444", "createdAt": 3, "cwd": "X"}),
        rec("user/message", 1, {"content": [{"type": "text", "text": "半截内容 缓存"}]}),
    ]

    write_session(g1, "session-aaaa1111-0000-0000-0000-000000000001", s_alpha)
    write_session(g1, "session-bbbb2222-0000-0000-0000-000000000002", s_beta, version=3)
    write_session(g1, "session-cccc3333-1111-0000-0000-000000000003", s_c1)
    write_session(g1, "session-cccc3333-2222-0000-0000-000000000004", s_c2)
    write_session(g1, "session-dddd4444-0000-0000-0000-000000000005", s_trunc, truncate=True)

    print("== 版本回退与可见性 ==")
    ids = {d.name for _, d, _ in ds.session_dirs()}
    check("5 个会话全部列出", len(ids) == 5, str(sorted(ids)))
    check("v3-only 会话可见", any("bbbb2222" in i for i in ids))

    print("== resolve_session / 前缀 ==")
    d, zst = ds.resolve_session("bbbb2222")
    check("唯一前缀定位到 v3 会话", "bbbb2222" in d.name)
    try:
        ds.resolve_session("cccc3333")
        check("撞车前缀列出候选", False, "未触发 SystemExit")
    except SystemExit as e:
        check("撞车前缀列出候选", "命中 2 个" in str(e), str(e))

    print("== scan_sessions / 中文子串与截断容错 ==")
    hits, unreadable = ds.scan_sessions(["缓存"], limit=10)
    hit_ids = {sid for _, sid, _, _ in hits}
    check("中文子串命中", any("aaaa1111" in i for i in hit_ids), str(hit_ids))
    check("截断文件计入不可读而非崩溃", unreadable == 1, f"unreadable={unreadable}")
    hits2, _ = ds.scan_sessions(["缓存", "策略"], limit=10)
    check("多词 AND 收窄", all("aaaa1111" in sid for _, sid, _, _ in hits2))

    print("== peek_meta / 标题与损坏标记 ==")
    zst_alpha = next(z for _, d, z in ds.session_dirs() if "aaaa1111" in d.name)
    _, t = ds.peek_meta(zst_alpha)
    check("标题取最后一个事件（跳过占位）", t == "真标题甲", repr(t))
    zst_trunc = next(z for _, d, z in ds.session_dirs() if "dddd4444" in d.name)
    h2, _ = ds.peek_meta(zst_trunc)
    check("截断文件标记 _unreadable 而非抛出", h2.get("_unreadable") is True, json.dumps(h2, ensure_ascii=False)[:100])

    print("== cmd_list / 输出含标题与告警 ==")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        ds.cmd_list(type("A", (), {"all": True, "limit": 10, "json": False})())
    out_text = buf.getvalue()
    check("list 不因截断文件崩溃", "dddd4444" in out_text)
    check("list 标注不可读文件", "文件不可读" in out_text)
    check("list 显示真标题", "真标题甲" in out_text)

    print("== render_record / isError、图片、timestamps ==")
    out, stats = [], {"title": None, "calls": {}, "count": 0}
    opts = type("O", (), {"tools": True, "reasoning": True, "full": False, "timestamps": True})()
    for r in s_alpha:
        if r["type"] in ds.INTERESTING:
            ds.render_record(r, out, opts, stats)
    text = "\n".join(out)
    check("图片块渲染为 [图片]", "[图片]" in text)
    check("失败工具结果标记 [错误]", "[错误]" in text)
    check("工具结果正文从内层 content 提取", "boom" in text)
    check("消息带时间戳", "【用户 · " in text)
    check("标题收进 stats（最后一次）", stats["title"] == "真标题甲", repr(stats["title"]))

    print("== fts_match_query / FTS5 转义 ==")
    check("连字符整词加引号（FTS5 短语查询）", ds.fts_match_query("dsh-session") == '"dsh-session"', ds.fts_match_query("dsh-session"))
    check("引号转义", ds.fts_match_query('a"b') == '"a""b"', ds.fts_match_query('a"b'))
    check("C++ 不触发语法错误", ds.fts_match_query("C++") == '"C++"', ds.fts_match_query("C++"))
    check("空输入返回 None", ds.fts_match_query("   ") is None)

    print()
    if FAILURES:
        print(f"自测失败 {len(FAILURES)} 项：{'、'.join(FAILURES)}")
        sys.exit(1)
    print("全部通过。")


if __name__ == "__main__":
    main()
