"""Contract tests for scripts/zcode_sessions.py against a synthetic ZCode store.

The fixture reproduces the JSON field shapes observed in the live ZCode store
(``~/.zcode/cli/db/db.sqlite``); the row payloads are invented so the tests do
not depend on the user's real session history.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPT = SKILL_DIR / "scripts" / "zcode_sessions.py"

MAIN = "sess_11111111-1111-1111-1111-111111111111"
CHILD = "sess_22222222-2222-2222-2222-222222222222"
ARCHIVED = "sess_33333333-3333-3333-3333-333333333333"
# ZCode 0.17.0 minted session_<32 hex> for interactive sessions; < 0.17.0 used sess_<uuid>.
NEW_MAIN = "session_9f2c1a7b3d4e5f60718293a4b5c6d7e8"

CREATED_MS = 1790600003286  # 2026-09-28 12:53:23 UTC
UPDATED_MS = 1790600300000

SCHEMA = """
CREATE TABLE session (
  id text primary key, project_id text not null, workspace_id text, parent_id text,
  slug text not null, directory text not null, path text, title text not null, version text not null,
  share_url text, summary_additions integer, summary_deletions integer, summary_files integer,
  summary_diffs text, revert text, permission text,
  time_created integer not null, time_updated integer not null,
  time_compacting integer, time_archived integer,
  task_type text not null default 'interactive',
  title_source text not null default 'first_input',
  title_message_id text, time_title_updated integer, trace_id text
);
CREATE TABLE message (
  id text primary key, session_id text not null references session(id) on delete cascade,
  time_created integer not null, time_updated integer not null, data text not null, sequence integer
);
CREATE TABLE part (
  id text primary key, message_id text not null references message(id) on delete cascade,
  session_id text not null, time_created integer not null, time_updated integer not null,
  data text not null, sequence integer
);
"""


def message(role: str, created_ms: int, *, origin: str, ui: str = "visible",
            model: str | None = None, tokens: dict | None = None, turn: str = "turn_a") -> str:
    """Build one message.data payload using the live store's field names."""
    data: dict = {
        "role": role,
        "time": {"created": created_ms},
        "agent": "zcode-agent",
        "semantics": {
            "origin": origin,
            "kind": "user_prompt" if role == "user" else "assistant_response",
            "uiVisibility": ui,
            "providerVisibility": ui,
            "transcriptVisibility": ui,
        },
        "anchor": {"turnId": turn},
    }
    if model is not None:
        data["modelId"] = model
        data["providerId"] = "account:test-plan"
        data["mode"] = "yolo"
    if tokens is not None:
        data["tokens"] = tokens
    return json.dumps(data, ensure_ascii=False)


def part(kind: str, **fields) -> str:
    return json.dumps({"type": kind, **fields}, ensure_ascii=False)


def build_store(path: Path) -> None:
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    con.executemany(
        "INSERT INTO session (id, project_id, parent_id, slug, directory, title, version,"
        " time_created, time_updated, time_archived, task_type) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        [
            (MAIN, "proj_demo", None, MAIN, r"C:\work\demo", "多会话重复启动项", "0.16.9",
             CREATED_MS, UPDATED_MS, None, "interactive"),
            (CHILD, "proj_demo", MAIN, CHILD, r"C:\work\demo", "子代理：扫描调用点", "0.16.9",
             CREATED_MS + 1000, UPDATED_MS + 1000, None, "subagent_child"),
            (ARCHIVED, "proj_demo", None, ARCHIVED, r"C:\work\demo", "已归档的旧会话", "0.16.9",
             CREATED_MS - 10_000, UPDATED_MS - 10_000, UPDATED_MS, "interactive"),
            (NEW_MAIN, "proj_demo", None, NEW_MAIN, r"C:\work\demo", "0.17.0 新 id 形态的会话", "0.17.0",
             CREATED_MS + 5000, UPDATED_MS + 5000, None, "interactive"),
        ],
    )

    rows = []
    # Turn 1: an injected (hidden) system message must not reach the transcript.
    rows.append(("m0", 0, message("assistant", CREATED_MS - 20, origin="system", ui="hidden"), [
        (0, part("text", text="MARKER_HIDDEN_SYSTEM")),
    ]))
    rows.append(("m1", 1, message("user", CREATED_MS, origin="real_user"), [
        (0, part("text", text="MARKER_USER_ALPHA 同一项目多个会话各自重启")),
    ]))
    rows.append(("m2", 2, message(
        "assistant", CREATED_MS + 10, origin="agent_runtime", model="GLM-5.3-Flash",
        tokens={"total": 67069, "input": 64911, "output": 2158, "reasoning": 0},
    ), [
        (0, part("step-start")),
        (1, part("reasoning", text="MARKER_REASONING_BETA 会话之间不共享记忆")),
        (2, part("tool", callID="call_ok", tool="Bash", state={
            "status": "completed",
            "input": {"command": "ls -la /tmp", "description": "list"},
            "output": "line-one\nline-two\nline-three",
        })),
        (3, part("text", text="MARKER_ANSWER_GAMMA 写进项目提示词")),
        (4, part("tool", callID="call_bad", tool="Edit", state={
            "status": "error",
            "input": {"file_path": r"E:\work\README.md"},
            "error": "MARKER_TOOLERR_DELTA file changed since read",
        })),
        (5, part("step-finish", reason="stop")),
    ]))
    rows.append(("m3", 3, message("user", CREATED_MS + 20, origin="real_user"), [
        (0, part("text", text="MARKER_FOLLOWUP 每个项目都要写脚本吗")),
    ]))
    rows.append(("m4", 4, message("assistant", CREATED_MS + 30, origin="system"), [
        (0, part("timeline", timelineType="model_change", display="separator", status="completed",
                 fromModelSelection={"label": "account:test-plan/GLM-5.3"},
                 toModelSelection={"label": "account:test-plan/GLM-5.4"})),
    ]))

    for mid, seq, data, parts in rows:
        con.execute(
            "INSERT INTO message (id, session_id, time_created, time_updated, data, sequence)"
            " VALUES (?,?,?,?,?,?)",
            (mid, MAIN, CREATED_MS, CREATED_MS, data, seq),
        )
        con.executemany(
            "INSERT INTO part (id, message_id, session_id, time_created, time_updated, data, sequence)"
            " VALUES (?,?,?,?,?,?,?)",
            [(f"{mid}_p{i}", mid, MAIN, CREATED_MS, CREATED_MS, p, i) for i, p in parts],
        )
    con.execute(
        "INSERT INTO message (id, session_id, time_created, time_updated, data, sequence)"
        " VALUES (?,?,?,?,?,?)",
        ("n1", NEW_MAIN, CREATED_MS, CREATED_MS, message("user", CREATED_MS, origin="real_user"), 0),
    )
    con.execute(
        "INSERT INTO part (id, message_id, session_id, time_created, time_updated, data, sequence)"
        " VALUES (?,?,?,?,?,?,?)",
        ("n1_p0", "n1", NEW_MAIN, CREATED_MS, CREATED_MS,
         part("text", text="MARKER_NEW_ID 0.17.0 的会话 id 以 session_ 开头"), 0),
    )
    con.commit()
    con.close()


class ZcodeSessionsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.db = Path(cls._tmp.name) / "db.sqlite"
        build_store(cls.db)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def run_script(self, *args: str) -> str:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--db", str(self.db), "--utc", *args],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, f"exit={proc.returncode}\nstderr={proc.stderr}")
        return proc.stdout

    # --- list -------------------------------------------------------------
    def test_list_hides_subagents_and_archived(self) -> None:
        out = self.run_script("list")
        self.assertIn(MAIN, out)
        self.assertIn("多会话重复启动项", out)
        self.assertNotIn(CHILD, out, "subagent children must stay out of the default list")
        self.assertNotIn(ARCHIVED, out, "archived sessions must stay out of the default list")

    def test_list_all_includes_children_and_archived(self) -> None:
        out = self.run_script("list", "--all")
        self.assertIn(CHILD, out)
        self.assertIn(ARCHIVED, out)

    def test_list_json_is_machine_readable(self) -> None:
        payload = json.loads(self.run_script("list", "--json"))
        self.assertEqual([row["id"] for row in payload], [NEW_MAIN, MAIN])

    # --- show -------------------------------------------------------------
    def test_show_accepts_id_prefix_and_orders_the_transcript(self) -> None:
        out = self.run_script("show", "sess_11111111")
        self.assertIn("MARKER_USER_ALPHA", out)
        self.assertIn("MARKER_ANSWER_GAMMA", out)
        self.assertLess(out.index("MARKER_USER_ALPHA"), out.index("MARKER_ANSWER_GAMMA"))
        self.assertLess(out.index("MARKER_ANSWER_GAMMA"), out.index("MARKER_FOLLOWUP"))

    def test_show_accepts_017_session_prefixed_prefix(self) -> None:
        out = self.run_script("show", "session_9f2c1a7b")
        self.assertIn("MARKER_NEW_ID", out)

    def test_show_accepts_full_017_id(self) -> None:
        out = self.run_script("show", NEW_MAIN)
        self.assertIn("MARKER_NEW_ID", out)

    def test_show_hides_hidden_and_reasoning_by_default(self) -> None:
        out = self.run_script("show", MAIN)
        self.assertNotIn("MARKER_HIDDEN_SYSTEM", out)
        self.assertNotIn("MARKER_REASONING_BETA", out)

    def test_show_reasoning_flag_reveals_thinking(self) -> None:
        out = self.run_script("show", MAIN, "--reasoning")
        self.assertIn("MARKER_REASONING_BETA", out)
        self.assertNotIn("MARKER_HIDDEN_SYSTEM", out)

    def test_show_renders_tool_summary_with_name_and_failure(self) -> None:
        out = self.run_script("show", MAIN)
        self.assertIn("Bash", out)
        self.assertIn("MARKER_TOOLERR_DELTA", out, "tool failures must survive the summary tier")
        self.assertNotIn("line-one", out, "tool output stays out of the summary tier")

    def test_show_tools_flag_expands_input_and_output(self) -> None:
        out = self.run_script("show", MAIN, "--tools")
        self.assertIn("ls -la /tmp", out)
        self.assertIn("line-one", out)

    def test_show_full_reveals_hidden_messages(self) -> None:
        out = self.run_script("show", MAIN, "--full")
        self.assertIn("MARKER_HIDDEN_SYSTEM", out)

    def test_separator_only_message_opens_no_role_header(self) -> None:
        lines = self.run_script("show", MAIN).splitlines()
        idx = next(i for i, line in enumerate(lines) if line.startswith("--- 模型切换"))
        preceding = [line for line in lines[:idx] if line.strip()]
        self.assertFalse(
            preceding[-1].startswith("**助手**"),
            "a model-change separator must not open an assistant block",
        )

    def test_show_reports_missing_session(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--db", str(self.db), "show", "sess_deadbeef"],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("sess_deadbeef", proc.stderr)

    # --- find -------------------------------------------------------------
    def test_find_matches_message_text(self) -> None:
        out = self.run_script("find", "MARKER_ANSWER_GAMMA")
        self.assertIn(MAIN, out)

    def test_find_matches_title(self) -> None:
        out = self.run_script("find", "重复启动项")
        self.assertIn(MAIN, out)

    # --- invariants -------------------------------------------------------
    def test_transcript_timestamps_are_rendered_from_milliseconds(self) -> None:
        out = self.run_script("show", MAIN)
        self.assertIn("2026-09-28", out)

    def test_store_is_never_mutated(self) -> None:
        before = hashlib.sha256(self.db.read_bytes()).hexdigest()
        listing_before = sorted(p.name for p in self.db.parent.iterdir())
        self.run_script("list", "--all")
        self.run_script("show", MAIN, "--full", "--tools", "--reasoning")
        self.run_script("find", "MARKER")
        self.assertEqual(before, hashlib.sha256(self.db.read_bytes()).hexdigest())
        self.assertEqual(listing_before, sorted(p.name for p in self.db.parent.iterdir()))

    def test_missing_database_fails_loudly(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--db", os.path.join(self.db.parent, "nope.sqlite"), "list"],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("nope.sqlite", proc.stderr)


if __name__ == "__main__":
    unittest.main()
