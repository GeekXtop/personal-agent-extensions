"""Contract tests for scripts/antigravity_sessions.py against a synthetic Antigravity store.

The fixture reproduces the SQLite schema and JSONL event shapes observed in the
live Antigravity store (~/.gemini/antigravity/); all row payloads are synthetic
so the tests do not depend on the user's live session history.
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPT = SKILL_DIR / "scripts" / "antigravity_sessions.py"

MAIN_ID = "53391fb2-cea7-454c-8250-662a6c85dfb4"
SECOND_ID = "5a1d6bad-dcce-4787-923f-2e85a7590503"
THIRD_ID = "3ff9cbdb-c829-4a1d-b4e1-14cbac5189b7"

SCHEMA = """
CREATE TABLE conversation_summaries (
    conversation_id TEXT PRIMARY KEY,
    title TEXT,
    preview TEXT,
    step_count INTEGER,
    last_modified_time TEXT,
    workspace_uris TEXT,
    status TEXT,
    source TEXT,
    project_id TEXT,
    agent_name TEXT,
    parent_conversation_id TEXT,
    nesting_depth INTEGER,
    battle_id TEXT,
    winning_conversation_id TEXT,
    not_fully_idle INTEGER,
    killed INTEGER,
    last_user_input_time TEXT,
    last_user_input_step_index INTEGER,
    app_data_dir TEXT,
    raw_summary TEXT,
    group_id TEXT
);
CREATE VIRTUAL TABLE conversations_fts USING fts5(
    conversation_id,
    chunk_index,
    chunk_first_step,
    chunk_last_step,
    last_modified_time,
    step_count,
    last_step_created_at,
    archived,
    user_step_byte_offsets,
    agent_step_byte_offsets,
    title,
    workspace,
    project,
    user_body,
    agent_body
);
"""


def build_fixture(data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "conversation_summaries.db"
    con = sqlite3.connect(db_path)
    con.executescript(SCHEMA)

    # Insert summaries
    con.execute(
        """
        INSERT INTO conversation_summaries (
            conversation_id, title, preview, step_count, last_modified_time, status
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            MAIN_ID,
            "Adding Antigravity Support",
            "Adding Antigravity Support",
            282,
            "2026-11-01 18:51:07.4921792+00:00",
            "CASCADE_RUN_STATUS_RUNNING",
        ),
    )
    con.execute(
        """
        INSERT INTO conversation_summaries (
            conversation_id, title, preview, step_count, last_modified_time, status
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            SECOND_ID,
            "Folder Renaming and Plugin Integration",
            "Folder Renaming and Plugin Integration",
            26,
            "2026-11-01 17:55:03.4991541+00:00",
            "CASCADE_RUN_STATUS_IDLE",
        ),
    )
    con.execute(
        """
        INSERT INTO conversation_summaries (
            conversation_id, title, preview, step_count, last_modified_time, status
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            THIRD_ID,
            "Readme Docmap Design Review",
            "Readme Docmap Design Review",
            98,
            "2026-11-01 16:36:28.0968165+00:00",
            "CASCADE_RUN_STATUS_IDLE",
        ),
    )

    # Insert FTS index
    con.execute(
        """
        INSERT INTO conversations_fts (
            conversation_id, title, user_body, agent_body
        ) VALUES (?, ?, ?, ?)
        """,
        (
            MAIN_ID,
            "Adding Antigravity Support",
            "帮我看一下能给这个仓库添加antigravity支持吗",
            "完全可以，而且非常契合。",
        ),
    )
    con.execute(
        """
        INSERT INTO conversations_fts (
            conversation_id, title, user_body, agent_body
        ) VALUES (?, ?, ?, ?)
        """,
        (
            SECOND_ID,
            "Folder Renaming and Plugin Integration",
            "重命名目录并整合插件",
            "完成重命名并更新配置。",
        ),
    )
    con.commit()
    con.close()

    # Create synthetic transcript for MAIN_ID
    logs_dir = data_dir / "brain" / MAIN_ID / ".system_generated" / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    transcript_file = logs_dir / "transcript.jsonl"

    events = [
        {
            "step_index": 0,
            "source": "USER_EXPLICIT",
            "type": "USER_INPUT",
            "created_at": "2026-11-01T18:00:00Z",
            "content": "<USER_REQUEST>\n帮我看一下能给这个仓库添加antigravity支持吗？\n</USER_REQUEST>",
        },
        {
            "step_index": 1,
            "source": "MODEL",
            "type": "PLANNER_RESPONSE",
            "created_at": "2026-11-01T18:00:05Z",
            "thinking": "用户询问是否可以添加 Antigravity 支持，先检查目录。",
            "tool_calls": [
                {
                    "name": "run_command",
                    "args": {"CommandLine": "Get-ChildItem", "toolSummary": "List files"},
                }
            ],
            "content": None,
        },
        {
            "step_index": 2,
            "source": "MODEL",
            "type": "GENERIC",
            "created_at": "2026-11-01T18:00:06Z",
            "content": "Mode LastWriteTime Length Name\n---- ------------- ------ ----\nd---- package.json",
        },
        {
            "step_index": 3,
            "source": "MODEL",
            "type": "PLANNER_RESPONSE",
            "created_at": "2026-11-01T18:00:10Z",
            "content": "完全可以，而且非常契合。我们可以按以下步骤展开...",
        },
    ]

    with open(transcript_file, "w", encoding="utf-8") as f:
        for ev in events:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")


class TestAntigravitySessions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmp.name)
        build_fixture(self.data_dir)

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args: str) -> subprocess.CompletedProcess:
        cmd = [
            sys.executable,
            str(SCRIPT),
            "--data-dir",
            str(self.data_dir),
            *args,
        ]
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")

    def test_list(self):
        r = self.run_cli("list")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("53391fb2", r.stdout)
        self.assertIn("Adding Antigravity Support", r.stdout)
        self.assertIn("Folder Renaming", r.stdout)

    def test_list_json(self):
        r = self.run_cli("list", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertIsInstance(data, list)
        self.assertEqual(len(data), 3)
        self.assertEqual(data[0]["conversation_id"], MAIN_ID)

    def test_find_fts(self):
        r = self.run_cli("find", "Antigravity")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("53391fb2", r.stdout)
        self.assertIn("Adding Antigravity Support", r.stdout)
        self.assertNotIn("3ff9cbdb", r.stdout)

    def test_find_json(self):
        r = self.run_cli("find", "Plugin", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertIsInstance(data, list)
        self.assertTrue(any(d["conversation_id"] == SECOND_ID for d in data))

    def test_show_prefix(self):
        r = self.run_cli("show", "5339")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("帮我看一下能给这个仓库添加antigravity支持吗", r.stdout)
        self.assertIn("run_command", r.stdout)
        self.assertIn("完全可以，而且非常契合", r.stdout)
        # Default tier should NOT show raw thinking
        self.assertNotIn("用户询问是否可以添加", r.stdout)

    def test_show_reasoning(self):
        r = self.run_cli("show", "5339", "--reasoning")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("💭", r.stdout)
        self.assertIn("用户询问是否可以添加 Antigravity 支持", r.stdout)

    def test_show_tools(self):
        r = self.run_cli("show", "5339", "--tools")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Get-ChildItem", r.stdout)
        self.assertIn("Mode LastWriteTime", r.stdout)

    def test_show_export(self):
        export_file = self.data_dir / "out.md"
        r = self.run_cli("show", "5339", "--export", str(export_file))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(export_file.is_file())
        content = export_file.read_text(encoding="utf-8")
        self.assertIn("# Conversation: Adding Antigravity Support", content)
        self.assertIn("帮我看一下能给这个仓库添加antigravity支持吗", content)

    def test_unknown_id(self):
        r = self.run_cli("show", "nonexistent")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("未找到匹配会话", r.stderr)


if __name__ == "__main__":
    unittest.main()
