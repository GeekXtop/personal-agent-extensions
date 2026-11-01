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
    render_antigravity,
    render_dsh_entries,
    render_zcode,
    resolve_placeholders,
)

FAKE_SECRETS = {"CONTEXT7_API_KEY": "ctx7sk-FAKE"}


class TestRenderZcode(unittest.TestCase):
    def test_stdio_and_http_shapes_exact(self):
        r = render_zcode(CANON, FAKE_SECRETS)
        self.assertEqual(
            r["byob"],
            {
                "type": "stdio",
                "command": "E:\\dev\\tsx.exe",
                "args": ["E:\\dev\\byob-mcp.ts"],
                "env": {"BYOB_ALLOW_EVAL": "1"},
            },
        )
        self.assertEqual(
            r["context7"],
            {
                "type": "http",
                "url": "https://mcp.context7.com/mcp",
                "headers": {"Authorization": "Bearer ctx7sk-FAKE"},
            },
        )

    def test_target_filtering(self):
        only_zcode = canonical(
            servers={
                "solo": {"type": "http", "url": "https://x", "targets": ["zcode"]}
            }
        )
        r = render_zcode(only_zcode, FAKE_SECRETS)
        self.assertEqual(set(r), {"solo"})


class TestRenderAntigravity(unittest.TestCase):
    def test_stdio_has_no_type_key_http_uses_url(self):
        r = render_antigravity(CANON, FAKE_SECRETS)
        self.assertEqual(
            r,
            {
                "mcpServers": {
                    "byob": {
                        "command": "E:\\dev\\tsx.exe",
                        "args": ["E:\\dev\\byob-mcp.ts"],
                        "env": {"BYOB_ALLOW_EVAL": "1"},
                    },
                    "context7": {
                        "url": "https://mcp.context7.com/mcp",
                        "headers": {"Authorization": "Bearer ctx7sk-FAKE"},
                    },
                }
            },
        )

    def test_target_filtering(self):
        only_agy = canonical(
            servers={
                "solo": {"type": "http", "url": "https://x", "targets": ["antigravity"]}
            }
        )
        self.assertEqual(set(render_antigravity(only_agy, FAKE_SECRETS)["mcpServers"]), {"solo"})


class TestRenderDshEntries(unittest.TestCase):
    def test_byob_block_exact_text(self):
        lines = render_dsh_entries(CANON, FAKE_SECRETS, "dsh-web")
        self.assertEqual(lines[:9], [
            "    - id: mcp-byob",
            "      name: '@deepseek-ai/dsh-mcp-client'",
            "      config:",
            "        transport: stdio",
            "        serverName: byob",
            "        command: 'E:\\dev\\tsx.exe'",
            "        args: [ 'E:\\dev\\byob-mcp.ts' ]",
            "        env:",
            "          BYOB_ALLOW_EVAL: '1'",
        ])

    def test_context7_block_exact_text(self):
        lines = render_dsh_entries(CANON, FAKE_SECRETS, "dsh-web")
        self.assertEqual(lines[9:], [
            "    - id: mcp-context7",
            "      name: '@deepseek-ai/dsh-mcp-client'",
            "      config:",
            "        transport: streamable-http",
            "        serverName: context7",
            "        url: https://mcp.context7.com/mcp",
            "        headers:",
            "          Authorization: 'Bearer ctx7sk-FAKE'",
        ])

    def test_target_filtering_per_profile(self):
        ctx_only_web = canonical(
            servers={
                "context7": {
                    "type": "http",
                    "url": "https://mcp.context7.com/mcp",
                    "targets": ["dsh-web"],
                }
            }
        )
        web = render_dsh_entries(ctx_only_web, FAKE_SECRETS, "dsh-web")
        desktop = render_dsh_entries(ctx_only_web, FAKE_SECRETS, "dsh-desktop")
        self.assertIn("id: mcp-context7", "\n".join(web))
        self.assertEqual(desktop, [])


def write_canonical(tmp: Path, raw) -> Path:
    (tmp / "mcp.json").write_text(json.dumps(raw), encoding="utf-8")
    return tmp


def canonical(**overrides) -> dict:
    servers = overrides.pop("servers", None)
    if servers is None:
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
    return {"servers": servers, **overrides}


CANON = canonical()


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
