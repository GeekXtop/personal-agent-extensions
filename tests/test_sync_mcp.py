"""Contract tests for scripts/sync_mcp.py against synthetic fixtures.

All fixtures are synthetic (fake paths, fake key ``ctx7sk-FAKE``); no test
reads the user's live harness configs or any real API key.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]

from scripts.sync_mcp import (  # noqa: E402
    DSH_BEGIN,
    DSH_END,
    SyncError,
    apply_antigravity,
    apply_dsh,
    apply_gembridge,
    apply_zcode,
    atomic_write,
    load_canonical,
    load_secrets,
    main,
    render_antigravity,
    render_dsh_entries,
    render_gembridge,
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

    def test_non_dict_root_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "mcp.json"
            p.write_text("[]", encoding="utf-8")
            with self.assertRaisesRegex(SyncError, "JSON object"):
                load_canonical(Path(td))

    def test_non_dict_entry_rejected(self):
        bad = canonical(servers={"byob": "invalid"})
        with tempfile.TemporaryDirectory() as td, self.assertRaisesRegex(SyncError, "byob"):
            load_canonical(write_canonical(Path(td), bad))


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
    def test_repo_source_has_managed_servers_with_placeholders(self):
        canon = load_canonical(REPO)
        self.assertEqual(set(canon["servers"]), {"byob", "context7", "cloudflare", "deepseek-web"})
        ctx = canon["servers"]["context7"]
        self.assertEqual(ctx["type"], "http")
        self.assertEqual(ctx["url"], "https://mcp.context7.com/mcp")
        self.assertEqual(ctx["headers"]["Authorization"], "Bearer ${CONTEXT7_API_KEY}")
        cf = canon["servers"]["cloudflare"]
        self.assertEqual(cf["type"], "http")
        self.assertEqual(cf["url"], "https://mcp.cloudflare.com/mcp")
        self.assertEqual(cf["headers"]["Authorization"], "Bearer ${CLOUDFLARE_API_TOKEN}")
        byob = canon["servers"]["byob"]
        self.assertEqual(byob["type"], "stdio")
        self.assertIn("tsx.exe", byob["command"])
        self.assertEqual(
            byob["targets"], ["zcode", "dsh-web", "dsh-desktop", "antigravity"]
        )
        self.assertEqual(
            ctx["targets"], ["zcode", "dsh-web", "dsh-desktop", "antigravity", "gembridge"]
        )
        self.assertEqual(cf["targets"], byob["targets"])
        dsw = canon["servers"]["deepseek-web"]
        self.assertEqual(dsw["type"], "stdio")
        self.assertEqual(dsw["command"], "node")
        self.assertEqual(dsw["env"], {"DEEPSEEK_API_KEY": "${DEEPSEEK_API_KEY}"})
        self.assertEqual(dsw["targets"], ["antigravity", "gembridge"])
        self.assertNotIn("gembridge", byob["targets"])
        self.assertNotIn("gembridge", cf["targets"])


class TestRenderGembridge(unittest.TestCase):
    def test_http_and_stdio_shapes_with_catalog_mode(self):
        canon_gb = canonical(
            servers={
                "context7": {
                    "type": "http",
                    "url": "https://mcp.context7.com/mcp",
                    "headers": {"Authorization": "Bearer ${CONTEXT7_API_KEY}"},
                    "targets": ["gembridge"],
                },
                "deepseek-web": {
                    "type": "stdio",
                    "command": "node",
                    "args": ["E:\\dev\\server.mjs"],
                    "env": {"DEEPSEEK_API_KEY": "${DEEPSEEK_API_KEY}"},
                    "targets": ["gembridge"],
                },
                "byob": {
                    "type": "stdio",
                    "command": "E:\\dev\\tsx.exe",
                    "args": ["E:\\dev\\byob-mcp.ts"],
                    "targets": ["antigravity"],
                },
            }
        )
        r = render_gembridge(canon_gb, {**FAKE_SECRETS, "DEEPSEEK_API_KEY": "ds-FAKE"})
        self.assertEqual(
            r,
            {
                "servers": {
                    "context7": {
                        "transport": "http",
                        "url": "https://mcp.context7.com/mcp",
                        "headers": {"Authorization": "Bearer ctx7sk-FAKE"},
                        "enabled": True,
                        "mode": "catalog",
                    },
                    "deepseek-web": {
                        "transport": "stdio",
                        "command": "node",
                        "args": ["E:\\dev\\server.mjs"],
                        "env": {"DEEPSEEK_API_KEY": "ds-FAKE"},
                        "enabled": True,
                        "mode": "catalog",
                    },
                }
            },
        )


class TestApplyGembridge(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.td = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def test_creates_from_empty_preserves_runtime_fields_and_unmanaged(self):
        path = self.td / "mcp_hub.json"
        rendered = {
            "servers": {
                "context7": {
                    "transport": "http",
                    "url": "https://mcp.context7.com/mcp",
                    "headers": {"Authorization": "Bearer ctx7sk-FAKE"},
                    "enabled": True,
                    "mode": "catalog",
                }
            }
        }
        managed = {"context7", "deepseek-web"}

        # Check mode does not create file
        diff = apply_gembridge(path, rendered, managed, write=False)
        self.assertIn("set context7", diff)
        self.assertFalse(path.exists())

        # Write creates file
        apply_gembridge(path, rendered, managed, write=True)
        doc = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(doc["servers"]["context7"]["mode"], "catalog")

        # Add runtime fields & unmanaged server + deselected managed server
        doc["servers"]["context7"]["cached_tools"] = [{"name": "resolve-library-id"}]
        doc["servers"]["context7"]["cached_tools_updated_at"] = 123456.0
        doc["servers"]["context7"]["read_only"] = True
        doc["servers"]["deepseek-web"] = {"transport": "stdio", "command": "node", "args": [], "env": {}, "enabled": True, "mode": "catalog"}
        doc["servers"]["local-custom"] = {"transport": "stdio", "command": "py", "args": [], "env": {}, "enabled": True, "mode": "direct"}
        path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")

        # Re-apply removes deselected deepseek-web, preserves cached_tools/read_only and local-custom
        diff2 = apply_gembridge(path, rendered, managed, write=True)
        self.assertIn("remove deepseek-web (deselected)", diff2)
        self.assertNotIn("set context7", diff2)
        after = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(after["servers"]["context7"]["cached_tools"], [{"name": "resolve-library-id"}])
        self.assertEqual(after["servers"]["context7"]["cached_tools_updated_at"], 123456.0)
        self.assertTrue(after["servers"]["context7"]["read_only"])
        self.assertNotIn("deepseek-web", after["servers"])
        self.assertIn("local-custom", after["servers"])

        # Subsequent check is zero-drift
        self.assertEqual(apply_gembridge(path, rendered, managed, write=False), "")

    def test_transport_switch_cleans_mutually_exclusive_keys(self):
        path = self.td / "mcp_hub.json"
        path.write_text(
            json.dumps(
                {
                    "servers": {
                        "demo": {
                            "transport": "http",
                            "url": "https://old.example/mcp",
                            "headers": {"Authorization": "Bearer OLD"},
                            "enabled": True,
                            "mode": "catalog",
                            "cached_tools": [{"name": "t1"}],
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        rendered = {
            "servers": {
                "demo": {
                    "transport": "stdio",
                    "command": "node",
                    "args": ["srv.js"],
                    "env": {"K": "V"},
                    "enabled": True,
                    "mode": "catalog",
                }
            }
        }
        apply_gembridge(path, rendered, {"demo"}, write=True)
        demo = json.loads(path.read_text(encoding="utf-8"))["servers"]["demo"]
        self.assertEqual(demo["transport"], "stdio")
        self.assertEqual(demo["command"], "node")
        self.assertNotIn("url", demo)
        self.assertNotIn("headers", demo)
        self.assertEqual(demo["cached_tools"], [{"name": "t1"}])


class TestAtomicWrite(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.td = Path(self._td.name)
        self.path = self.td / "cfg.json"
        self.path.write_text('{"old": true}\n', encoding="utf-8", newline="")

    def tearDown(self):
        self._td.cleanup()

    def test_writes_new_content_and_backup(self):
        atomic_write(self.path, '{"new": true}\n')
        self.assertEqual(self.path.read_text(encoding="utf-8"), '{"new": true}\n')
        backup = self.path.with_suffix(self.path.suffix + ".bak-mcp-sync")
        self.assertEqual(backup.read_text(encoding="utf-8"), '{"old": true}\n')

    def test_leaves_no_partial_on_replace_failure(self):
        with mock.patch("scripts.sync_mcp.os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                atomic_write(self.path, '{"new": true}\n')
        self.assertEqual(self.path.read_text(encoding="utf-8"), '{"old": true}\n')
        self.assertEqual(list(self.td.glob("*.tmp-mcp-sync")), [])

    def test_lf_endings_enforced(self):
        atomic_write(self.path, '{"a": "x"}\n')
        self.assertNotIn(b"\r", self.path.read_bytes())


def zcode_fixture() -> dict:
    return {
        "plugins": {"enabledPlugins": {"x@y": True}},
        "mcp": {
            "servers": {
                "reqable-mcp": {"type": "stdio", "command": "npx", "args": ["-y", "reqable-mcp-server"]},
                "byob": {"type": "stdio", "command": "OLD", "args": [], "env": {}},
                "context7": {"type": "http", "url": "https://old/mcp"},
            }
        },
    }


class TestApplyZcode(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.td = Path(self._td.name)
        self.path = self.td / "config.json"
        self.fixture = zcode_fixture()
        self.path.write_text(json.dumps(self.fixture, indent=2, ensure_ascii=False) + "\n",
                             encoding="utf-8", newline="")

    def tearDown(self):
        self._td.cleanup()

    def test_check_mode_reports_without_writing(self):
        rendered = render_zcode(CANON, FAKE_SECRETS)
        summary = apply_zcode(self.path, rendered, {"byob", "context7"}, write=False)
        self.assertIn("byob", summary)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), self.fixture)

    def test_write_updates_managed_preserves_unmanaged_and_style(self):
        rendered = render_zcode(CANON, FAKE_SECRETS)
        apply_zcode(self.path, rendered, {"byob", "context7"}, write=True)
        out = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(out["plugins"], self.fixture["plugins"])
        self.assertEqual(out["mcp"]["servers"]["reqable-mcp"],
                         self.fixture["mcp"]["servers"]["reqable-mcp"])
        self.assertEqual(out["mcp"]["servers"]["byob"]["command"], "E:\\dev\\tsx.exe")
        self.assertEqual(out["mcp"]["servers"]["context7"]["headers"]["Authorization"],
                         "Bearer ctx7sk-FAKE")
        raw = self.path.read_text(encoding="utf-8")
        self.assertTrue(raw.endswith("}\n"))
        self.assertNotIn("\r", raw)

    def test_removal_of_deselected_server(self):
        # context7 移出 zcode targets → rendered 不含它，managed 仍在 → 键被删
        canon = canonical(
            servers={
                "byob": CANON["servers"]["byob"],
                "context7": {**CANON["servers"]["context7"], "targets": ["dsh-web"]},
            }
        )
        rendered = render_zcode(canon, FAKE_SECRETS)
        apply_zcode(self.path, rendered, {"byob", "context7"}, write=True)
        out = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertNotIn("context7", out["mcp"]["servers"])
        self.assertIn("byob", out["mcp"]["servers"])
        self.assertIn("reqable-mcp", out["mcp"]["servers"])

    def test_unmanaged_names_never_touched(self):
        rendered = render_zcode(CANON, FAKE_SECRETS)
        apply_zcode(self.path, rendered, {"byob", "context7"}, write=True)
        out = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertIn("reqable-mcp", out["mcp"]["servers"])


class TestApplyAntigravity(unittest.TestCase):
    def test_empty_file_becomes_valid_map(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "mcp_config.json"
            path.write_text("", encoding="utf-8")
            rendered = render_antigravity(CANON, FAKE_SECRETS)
            summary = apply_antigravity(path, rendered, {"byob", "context7"}, write=True)
            self.assertTrue(summary)
            out = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(out["mcpServers"]["context7"]["url"], "https://mcp.context7.com/mcp")
            self.assertNotIn("type", out["mcpServers"]["byob"])

    def test_removal_and_preserve_unmanaged(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "mcp_config.json"
            path.write_text(json.dumps({"mcpServers": {
                "legacy": {"url": "https://keep"},
                "context7": {"url": "https://old"},
            }}), encoding="utf-8")
            canon = canonical(servers={"context7": {**CANON["servers"]["context7"],
                                                    "targets": ["zcode"]}})
            rendered = render_antigravity(canon, FAKE_SECRETS)
            apply_antigravity(path, rendered, {"context7"}, write=True)
            out = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(set(out["mcpServers"]), {"legacy"})


def dsh_fixture_lines() -> list[str]:
    return [
        "# patch header",
        "- insert:",
        "    # -- MCP 客户端 --",
        "    - id: mcp-context7",
        "      name: '@deepseek-ai/dsh-mcp-client'",
        "      config:",
        "        transport: streamable-http",
        "        serverName: context7",
        "        url: https://old.example/mcp",
        "        headers:",
        "          Authorization: 'Bearer OLDFORGERY'",
        "    # -- BYOB --",
        "    - id: mcp-byob",
        "      name: '@deepseek-ai/dsh-mcp-client'",
        "      config:",
        "        transport: stdio",
        "        serverName: byob",
        "        command: 'E:\\old\\tsx.exe'",
        "        args: [ 'E:\\old\\byob-mcp.ts' ]",
        "        env:",
        "          BYOB_ALLOW_EVAL: '1'",
        "    # -- Playwright --",
        "    - id: mcp-playwright",
        "      name: '@deepseek-ai/dsh-mcp-client'",
        "      config:",
        "        transport: stdio",
        "        serverName: playwright",
        "        command: npx",
        "        args: [ '-y', '@playwright/mcp@latest', '--isolated' ]",
    ]


def write_dsh_fixture(td: Path, lines: list[str], *, crlf=False, bom=False) -> Path:
    path = td / "cordis.patch.yml"
    data = ("\n".join(lines) + "\n").encode("utf-8")
    if crlf:
        data = data.replace(b"\n", b"\r\n")
    if bom:
        data = b"\xef\xbb\xbf" + data
    path.write_bytes(data)
    return path


DSH_MANAGED = {"byob", "context7"}
DSH_LINES = render_dsh_entries(CANON, FAKE_SECRETS, "dsh-web")


class TestApplyDsh(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.td = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def test_first_run_replaces_handwritten_and_keeps_unmanaged(self):
        path = write_dsh_fixture(self.td, dsh_fixture_lines())
        summary = apply_dsh(path, DSH_LINES, DSH_MANAGED, write=True)
        self.assertTrue(summary)
        text = path.read_text(encoding="utf-8")
        begin, end = text.index(DSH_BEGIN), text.index(DSH_END)
        block = text[begin:end]
        self.assertIn("command: 'E:\\dev\\tsx.exe'", block)
        self.assertIn("id: mcp-byob", block)
        self.assertIn("id: mcp-context7", block)
        self.assertNotIn("https://old.example", text)
        self.assertNotIn("E:\\old\\tsx.exe", text)
        self.assertNotIn("OLDFORGERY", text)
        # 旧条目的紧邻注释一并清除；非受管注释与条目原样保留
        self.assertNotIn("-- MCP 客户端 --", text)
        self.assertNotIn("# -- BYOB --", text)
        self.assertIn("# -- Playwright --", text)
        self.assertIn("    - id: mcp-playwright", text)
        self.assertIn("'@playwright/mcp@latest'", text)

    def test_check_mode_does_not_write(self):
        path = write_dsh_fixture(self.td, dsh_fixture_lines())
        before = path.read_bytes()
        summary = apply_dsh(path, DSH_LINES, DSH_MANAGED, write=False)
        self.assertTrue(summary)
        self.assertEqual(path.read_bytes(), before)

    def test_idempotent_second_run_is_noop(self):
        path = write_dsh_fixture(self.td, dsh_fixture_lines())
        apply_dsh(path, DSH_LINES, DSH_MANAGED, write=True)
        first = path.read_bytes()
        summary = apply_dsh(path, DSH_LINES, DSH_MANAGED, write=True)
        self.assertEqual(summary, "")
        self.assertEqual(path.read_bytes(), first)

    def test_sweep_stray_outside_markers(self):
        lines = dsh_fixture_lines() + [
            "    # -- BYOB stray 复制 --",
            "    - id: mcp-byob",
            "      name: '@deepseek-ai/dsh-mcp-client'",
            "      config:",
            "        command: 'E:\\stray\\tsx.exe'",
        ]
        path = write_dsh_fixture(self.td, lines)
        apply_dsh(path, DSH_LINES, DSH_MANAGED, write=True)
        text = path.read_text(encoding="utf-8")
        self.assertNotIn("E:\\stray\\tsx.exe", text)
        self.assertNotIn("BYOB stray", text)
        self.assertEqual(text.count("- id: mcp-byob"), 1)

    def test_lf_output_no_bom_even_from_crlf_bom_input(self):
        path = write_dsh_fixture(self.td, dsh_fixture_lines(), crlf=True, bom=True)
        apply_dsh(path, DSH_LINES, DSH_MANAGED, write=True)
        raw = path.read_bytes()
        self.assertNotIn(b"\r", raw)
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        self.assertIn(b"\n    - id: mcp-playwright", raw)

    def test_corrupted_markers_raise(self):
        # begin 无 end
        lines = dsh_fixture_lines() + [DSH_BEGIN]
        path = write_dsh_fixture(self.td, lines)
        with self.assertRaisesRegex(SyncError, "marker"):
            apply_dsh(path, DSH_LINES, DSH_MANAGED, write=True)
        # end 先于 begin
        lines2 = dsh_fixture_lines()[:2] + [DSH_END, DSH_BEGIN] + dsh_fixture_lines()[2:]
        path2 = write_dsh_fixture(self.td, lines2)
        with self.assertRaisesRegex(SyncError, "marker"):
            apply_dsh(path2, DSH_LINES, DSH_MANAGED, write=True)
        # 重复 begin（合法块之外多出一个 begin）
        lines3 = dsh_fixture_lines() + [DSH_BEGIN, DSH_END, DSH_BEGIN]
        path3 = write_dsh_fixture(self.td, lines3)
        with self.assertRaisesRegex(SyncError, "marker"):
            apply_dsh(path3, DSH_LINES, DSH_MANAGED, write=True)

    def test_corrupted_markers_block_write_untouched(self):
        lines = dsh_fixture_lines() + [DSH_BEGIN]
        path = write_dsh_fixture(self.td, lines)
        before = path.read_bytes()
        with self.assertRaises(SyncError):
            apply_dsh(path, DSH_LINES, DSH_MANAGED, write=True)
        self.assertEqual(path.read_bytes(), before)

    def test_normalizes_crlf_bom_only_drift(self):
        # 先同步一次，再从外部把文件改回 CRLF（逻辑内容不变）→ 必须重写为 LF 并报变更
        path = write_dsh_fixture(self.td, dsh_fixture_lines())
        apply_dsh(path, DSH_LINES, DSH_MANAGED, write=True)
        synced = path.read_bytes()
        path.write_bytes(synced.replace(b"\n", b"\r\n"))
        summary = apply_dsh(path, DSH_LINES, DSH_MANAGED, write=True)
        self.assertTrue(summary, "CRLF-only drift must be reported, not up-to-date")
        self.assertNotIn(b"\r", path.read_bytes())


class TestAtomicWriteFreshDir(unittest.TestCase):
    def test_creates_missing_parent_dirs(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "deep" / "nested" / "new" / "mcp_config.json"
            atomic_write(path, '{"mcpServers": {}}\n')
            self.assertEqual(path.read_text(encoding="utf-8"), '{"mcpServers": {}}\n')


class TestConsoleEntry(unittest.TestCase):
    def test_script_help_runs_as_console_command(self):
        import subprocess
        import sys
        proc = subprocess.run(
            [sys.executable, str(REPO / "scripts" / "sync_mcp.py"), "--help"],
            capture_output=True, text=True,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("usage:", proc.stdout)


class TestMainCli(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.td = Path(self._td.name)
        self.paths = {
            "zcode": self.td / "config.json",
            "dsh-web": self.td / "web.yml",
            "dsh-desktop": self.td / "desktop.yml",
            "antigravity": self.td / "mcp_config.json",
            "gembridge": self.td / "mcp_hub.json",
        }
        self.paths["zcode"].write_text(
            json.dumps(zcode_fixture(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8", newline="")
        self.paths["dsh-web"].write_text("\n".join(dsh_fixture_lines()) + "\n",
                                         encoding="utf-8", newline="")
        self.paths["dsh-desktop"].write_text("\n".join(dsh_fixture_lines()) + "\n",
                                             encoding="utf-8", newline="")
        self.paths["antigravity"].write_text("", encoding="utf-8")
        self.paths["gembridge"].write_text("", encoding="utf-8")
        # 合成 canonical，避免 CLI 测试读到仓库根真实 mcp.json（真实路径会污染断言）
        cli_canon = canonical()
        cli_canon["servers"]["context7"]["targets"] = [
            "zcode", "dsh-web", "dsh-desktop", "antigravity", "gembridge"
        ]
        (self.td / "mcp.json").write_text(json.dumps(cli_canon), encoding="utf-8")

    def tearDown(self):
        self._td.cleanup()

    def run_main(self, *argv, secrets="MISSING"):
        out_buf, err_buf = io.StringIO(), io.StringIO()
        kwargs = {"paths": self.paths}
        if secrets != "MISSING":
            kwargs["secrets"] = secrets
        with mock.patch.dict(os.environ, {}, clear=True):
            with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
                code = main(["--repo-root", str(self.td), *argv], **kwargs)
        return code, out_buf.getvalue() + err_buf.getvalue()

    def test_check_reports_diff_exit_1(self):
        code, out = self.run_main(secrets=FAKE_SECRETS)
        self.assertEqual(code, 1)
        for target in ("zcode", "dsh-web", "dsh-desktop", "antigravity", "gembridge"):
            self.assertIn(target, out)

    def test_write_then_check_converges(self):
        code, out = self.run_main("--write", secrets=FAKE_SECRETS)
        self.assertEqual(code, 0, out)
        code, out = self.run_main(secrets=FAKE_SECRETS)
        self.assertEqual(code, 0, out)
        self.assertIn("up to date", out)
        # 落盘内容抽查：zcode 受管更新、DSH marker 块、antigravity 有效 JSON、gembridge catalog 模式
        zc = json.loads(self.paths["zcode"].read_text(encoding="utf-8"))
        self.assertEqual(zc["mcp"]["servers"]["byob"]["command"], "E:\\dev\\tsx.exe")
        web = self.paths["dsh-web"].read_text(encoding="utf-8")
        self.assertIn(DSH_BEGIN, web)
        self.assertIn("id: mcp-playwright", web)
        agy = json.loads(self.paths["antigravity"].read_text(encoding="utf-8"))
        self.assertEqual(agy["mcpServers"]["context7"]["headers"]["Authorization"],
                         "Bearer ctx7sk-FAKE")
        gb = json.loads(self.paths["gembridge"].read_text(encoding="utf-8"))
        self.assertEqual(gb["servers"]["context7"]["mode"], "catalog")
        self.assertNotIn("byob", gb["servers"])

    def test_write_blocked_by_missing_secret(self):
        before = {k: p.read_bytes() for k, p in self.paths.items()}
        code, out = self.run_main("--write", secrets={})
        self.assertEqual(code, 2)
        self.assertIn("CONTEXT7_API_KEY", out)
        self.assertEqual({k: p.read_bytes() for k, p in self.paths.items()}, before)

    def test_write_blocked_by_missing_secret_does_not_leak_placeholder(self):
        self.run_main("--write", secrets={})
        for p in self.paths.values():
            self.assertNotIn(b"${CONTEXT7_API_KEY}", p.read_bytes())

    def test_write_preflight_blocks_partial_application(self):
        # dsh-web 不可读（文件被删）→ 预检失败 → zcode/antigravity 不得先被写入
        self.paths["dsh-web"].unlink()
        before = {k: p.read_bytes() for k, p in self.paths.items() if p.exists()}
        code, out = self.run_main("--write", secrets=FAKE_SECRETS)
        self.assertEqual(code, 2)
        after = {k: p.read_bytes() for k, p in self.paths.items() if p.exists()}
        self.assertEqual(after, before, "no target may change when preflight fails")


if __name__ == "__main__":
    unittest.main()
