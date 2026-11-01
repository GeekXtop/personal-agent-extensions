"""Contract tests for scripts/sync_mcp.py against synthetic fixtures.

All fixtures are synthetic (fake paths, fake key ``ctx7sk-FAKE``); no test
reads the user's live harness configs or any real API key.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]

from scripts.sync_mcp import (  # noqa: E402
    SyncError,
    load_canonical,
    load_secrets,
    resolve_placeholders,
)

FAKE_SECRETS = {"CONTEXT7_API_KEY": "ctx7sk-FAKE"}


def write_canonical(tmp: Path, raw) -> Path:
    (tmp / "mcp.json").write_text(json.dumps(raw), encoding="utf-8")
    return tmp


def canonical(**overrides) -> dict:
    servers = {
        "byob": {
            "type": "stdio",
            "command": "E:\\dev\\tsx.exe",
            "args": ["E:\\dev\\byob-mcp.ts"],
            "env": {"BYOB_ALLOW_EVAL": "1"},
            "targets": ["zcode", "dsh-web", "dsh-desktop", "antigravity"],
        },
        "context7": {
            "type": "http",
            "url": "https://mcp.context7.com/mcp",
            "headers": {"Authorization": "Bearer ${CONTEXT7_API_KEY}"},
            "targets": ["zcode", "dsh-web", "dsh-desktop", "antigravity"],
        },
    }
    servers.update(overrides.pop("servers", {}))
    return {"servers": servers, **overrides}


class TestResolvePlaceholders(unittest.TestCase):
    def test_replaces_from_secrets(self):
        out = resolve_placeholders({"h": "Bearer ${CONTEXT7_API_KEY}"}, FAKE_SECRETS)
        self.assertEqual(out, {"h": "Bearer ctx7sk-FAKE"})

    def test_env_overrides_secrets_file(self):
        with mock.patch.dict(os.environ, {"CONTEXT7_API_KEY": "from-env"}):
            out = resolve_placeholders({"h": "Bearer ${CONTEXT7_API_KEY}"}, FAKE_SECRETS)
        self.assertEqual(out, {"h": "Bearer from-env"})

    def test_missing_placeholder_errors_and_lists_all(self):
        with self.assertRaisesRegex(SyncError, "A_KEY.*B_KEY|B_KEY.*A_KEY"):
            resolve_placeholders({"a": "${A_KEY}", "b": "${B_KEY}"}, {})

    def test_recurses_into_nested_structures(self):
        out = resolve_placeholders(
            {"a": ["${CONTEXT7_API_KEY}"], "b": {"c": "${CONTEXT7_API_KEY}"}}, FAKE_SECRETS
        )
        self.assertEqual(out, {"a": ["ctx7sk-FAKE"], "b": {"c": "ctx7sk-FAKE"}})

    def test_non_string_values_pass_through(self):
        self.assertEqual(resolve_placeholders({"n": 1, "b": True, "z": None}, FAKE_SECRETS),
                         {"n": 1, "b": True, "z": None})


class TestLoadCanonical(unittest.TestCase):
    def test_valid_canonical_loads(self):
        with tempfile.TemporaryDirectory() as td:
            canon = load_canonical(write_canonical(Path(td), canonical()))
        self.assertEqual(set(canon["servers"]), {"byob", "context7"})

    def test_bad_name_rejected(self):
        bad = canonical(servers={"Bad_Name": canonical()["servers"]["byob"]})
        with tempfile.TemporaryDirectory() as td, self.assertRaisesRegex(SyncError, "Bad_Name"):
            load_canonical(write_canonical(Path(td), bad))

    def test_bad_type_rejected(self):
        bad = canonical(servers={"ws-thing": {"type": "ws", "url": "https://x", "targets": ["zcode"]}})
        with tempfile.TemporaryDirectory() as td, self.assertRaisesRegex(SyncError, "ws-thing"):
            load_canonical(write_canonical(Path(td), bad))

    def test_bad_target_rejected(self):
        bad = canonical(servers={"rogue": {"type": "http", "url": "https://x", "targets": ["cc"]}})
        with tempfile.TemporaryDirectory() as td, self.assertRaisesRegex(SyncError, "rogue"):
            load_canonical(write_canonical(Path(td), bad))

    def test_stdio_requires_command_http_requires_url(self):
        bad = canonical(servers={"broken": {"type": "stdio", "targets": ["zcode"]}})
        with tempfile.TemporaryDirectory() as td, self.assertRaisesRegex(SyncError, "broken"):
            load_canonical(write_canonical(Path(td), bad))

    def test_missing_file_errors(self):
        with tempfile.TemporaryDirectory() as td, self.assertRaisesRegex(SyncError, "mcp.json"):
            load_canonical(Path(td))


class TestLoadSecrets(unittest.TestCase):
    def test_missing_file_returns_empty(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(load_secrets(Path(td) / "absent.json"), {})

    def test_reads_json_object(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "secrets.json"
            p.write_text(json.dumps(FAKE_SECRETS), encoding="utf-8")
            self.assertEqual(load_secrets(p), FAKE_SECRETS)

    def test_non_object_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "secrets.json"
            p.write_text("[]", encoding="utf-8")
            with self.assertRaisesRegex(SyncError, "JSON object"):
                load_secrets(p)


class TestRepoMcpJsonContract(unittest.TestCase):
    def test_repo_source_has_byob_and_context7_with_placeholder(self):
        canon = load_canonical(REPO)
        self.assertEqual(set(canon["servers"]), {"byob", "context7"})
        ctx = canon["servers"]["context7"]
        self.assertEqual(ctx["type"], "http")
        self.assertEqual(ctx["url"], "https://mcp.context7.com/mcp")
        self.assertEqual(ctx["headers"]["Authorization"], "Bearer ${CONTEXT7_API_KEY}")
        byob = canon["servers"]["byob"]
        self.assertEqual(byob["type"], "stdio")
        self.assertIn("tsx.exe", byob["command"])
        self.assertEqual(
            byob["targets"], ["zcode", "dsh-web", "dsh-desktop", "antigravity"]
        )
        self.assertEqual(ctx["targets"], byob["targets"])


if __name__ == "__main__":
    unittest.main()
