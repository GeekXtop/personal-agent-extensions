"""Contract tests for scripts/update-sources.py::regen_binance_manifest against a synthetic repo tree.

The fixture reproduces the frontmatter shapes observed in the live
binance-skills-hub clone (indented ``version:`` inside the YAML block);
the skill name/description are invented so the tests do not depend on
upstream content. Regression origin: upstream bumped a skill's version
but ``.zcode-plugin/plugin.json`` was only created-when-missing, so the
stale plugin manifest made ``plugins update`` falsely report
"already up to date" (2026-11-10, binance-agentic-wallet 1.14.0→1.15.0).
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPT = SKILL_DIR / "scripts" / "update-sources.py"

_spec = importlib.util.spec_from_file_location("update_sources", SCRIPT)
update_sources = importlib.util.module_from_spec(_spec)
sys.modules["update_sources"] = update_sources
_spec.loader.exec_module(update_sources)

SKILL_MD = """---
name: test-skill
description: |
  A synthetic skill description line for the fixture.
metadata:
  version: '1.15.0'
---

Body text.
"""


class RegenBinanceManifestTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)
        skill = self.repo / "skills" / "binance-web3" / "test-skill"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(SKILL_MD, encoding="utf-8")

    def plugin_json(self) -> Path:
        return self.repo / "skills" / "binance-web3" / "test-skill" / ".zcode-plugin" / "plugin.json"

    def test_creates_missing_plugin_json_with_version(self):
        update_sources.regen_binance_manifest(self.repo)
        created = json.loads(self.plugin_json().read_text(encoding="utf-8"))
        self.assertEqual(created["name"], "test-skill")
        self.assertEqual(created["version"], "1.15.0")
        self.assertEqual(created["skills"], ["./"])

    def test_syncs_stale_plugin_json_version(self):
        self.plugin_json().parent.mkdir(parents=True)
        self.plugin_json().write_text(
            json.dumps({"name": "test-skill", "version": "1.14.0", "skills": ["./"]}, indent=2) + "\n",
            encoding="utf-8",
        )
        update_sources.regen_binance_manifest(self.repo)
        synced = json.loads(self.plugin_json().read_text(encoding="utf-8"))
        self.assertEqual(synced["version"], "1.15.0")
        self.assertEqual(synced["name"], "test-skill")
        self.assertEqual(synced["skills"], ["./"])

    def test_keeps_plugin_json_when_version_matches(self):
        self.plugin_json().parent.mkdir(parents=True)
        original = '{"name": "test-skill", "version": "1.15.0", "skills": ["./"]}\n'
        self.plugin_json().write_text(original, encoding="utf-8")
        update_sources.regen_binance_manifest(self.repo)
        self.assertEqual(self.plugin_json().read_text(encoding="utf-8"), original)

    def test_rebuilds_corrupt_plugin_json(self):
        self.plugin_json().parent.mkdir(parents=True)
        self.plugin_json().write_text("{ not valid json", encoding="utf-8")
        update_sources.regen_binance_manifest(self.repo)  # 不得让整个脚本崩掉
        rebuilt = json.loads(self.plugin_json().read_text(encoding="utf-8"))
        self.assertEqual(rebuilt["version"], "1.15.0")
        self.assertEqual(rebuilt["skills"], ["./"])


class SyncUpstreamRemoteTest(unittest.TestCase):
    def _git(self, cwd: Path, *args: str) -> str:
        res = subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        return res.stdout.strip()

    def test_repos_include_antigravity_mcp_entries(self):
        self.assertIn("byob", update_sources.REPOS)
        self.assertIn("deepseek-web-plugin", update_sources.REPOS)

    def test_sync_upstream_supports_non_origin_remote(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bare = root / "remote.git"
            seed = root / "seed"
            local = root / "local"

            subprocess.run(["git", "init", "--bare", "--initial-branch=main", str(bare)], check=True, capture_output=True)
            subprocess.run(["git", "clone", str(bare), str(seed)], check=True, capture_output=True)
            (seed / "README.md").write_text("v1\n", encoding="utf-8")
            self._git(seed, "add", "README.md")
            self._git(seed, "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", "init")
            self._git(seed, "push", "-u", "origin", "main")

            subprocess.run(["git", "clone", "-o", "upstream", str(bare), str(local)], check=True, capture_output=True)

            (seed / "README.md").write_text("v2\n", encoding="utf-8")
            self._git(seed, "add", "README.md")
            self._git(seed, "-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", "upstream update")
            self._git(seed, "push", "origin", "main")
            expected_head = self._git(seed, "rev-parse", "HEAD")

            self.assertTrue(update_sources.sync_upstream("byob", local))
            self.assertEqual(self._git(local, "rev-parse", "HEAD"), expected_head)


class CheckAntigravityTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.config_dir = self.root / "config"
        self.config_dir.mkdir()
        self.plugin_dir = self.root / "plugins-mount"
        self.plugin_dir.mkdir()
        self.skill_dir = self.root / "skills-mount"
        self.skill_dir.mkdir()
        self.exe_file = self.root / "runner.exe"
        self.exe_file.write_text("exe", encoding="utf-8")
        self.script_file = self.root / "server.ts"
        self.script_file.write_text("console.log('ok')\n", encoding="utf-8")

        (self.config_dir / "plugins.json").write_text(
            json.dumps({"entries": [{"path": self.plugin_dir.as_posix()}]}),
            encoding="utf-8",
        )
        (self.config_dir / "skills.json").write_text(
            json.dumps({"entries": [{"path": self.skill_dir.as_posix()}]}),
            encoding="utf-8",
        )
        (self.config_dir / "mcp_config.json").write_text(
            json.dumps(
                {
                    "mcpServers": {
                        "local-tool": {
                            "command": str(self.exe_file),
                            "args": [str(self.script_file), "--stdio"],
                        },
                        "remote-tool": {
                            "serverUrl": "https://example.com/mcp",
                        },
                    }
                }
            ),
            encoding="utf-8",
        )

    def test_passes_when_all_paths_exist_and_is_readonly(self):
        before_listing = sorted(p.relative_to(self.config_dir).as_posix() for p in self.config_dir.rglob("*"))
        before_bytes = {
            p.relative_to(self.config_dir).as_posix(): p.read_bytes()
            for p in self.config_dir.rglob("*")
            if p.is_file()
        }

        self.assertTrue(update_sources.check_antigravity(config_dir=self.config_dir, csrf_token=None))

        after_listing = sorted(p.relative_to(self.config_dir).as_posix() for p in self.config_dir.rglob("*"))
        after_bytes = {
            p.relative_to(self.config_dir).as_posix(): p.read_bytes()
            for p in self.config_dir.rglob("*")
            if p.is_file()
        }
        self.assertEqual(after_listing, before_listing)
        self.assertEqual(after_bytes, before_bytes)

    def test_fails_when_plugin_or_skill_path_missing(self):
        missing = (self.root / "does-not-exist").as_posix()
        with self.subTest("missing plugin path"):
            (self.config_dir / "plugins.json").write_text(
                json.dumps({"entries": [{"path": missing}]}),
                encoding="utf-8",
            )
            self.assertFalse(update_sources.check_antigravity(config_dir=self.config_dir, csrf_token=None))

        (self.config_dir / "plugins.json").write_text(
            json.dumps({"entries": [{"path": self.plugin_dir.as_posix()}]}),
            encoding="utf-8",
        )
        with self.subTest("missing skill path"):
            (self.config_dir / "skills.json").write_text(
                json.dumps({"entries": [{"path": missing}]}),
                encoding="utf-8",
            )
            self.assertFalse(update_sources.check_antigravity(config_dir=self.config_dir, csrf_token=None))

    def test_fails_when_mcp_local_entry_missing(self):
        with self.subTest("missing mcp command"):
            (self.config_dir / "mcp_config.json").write_text(
                json.dumps(
                    {
                        "mcpServers": {
                            "broken": {"command": str(self.root / "missing.exe"), "args": []},
                            "remote": {"url": "https://example.com/mcp"},
                        }
                    }
                ),
                encoding="utf-8",
            )
            self.assertFalse(update_sources.check_antigravity(config_dir=self.config_dir, csrf_token=None))

        with self.subTest("missing mcp script arg"):
            (self.config_dir / "mcp_config.json").write_text(
                json.dumps(
                    {
                        "mcpServers": {
                            "broken-arg": {
                                "command": str(self.exe_file),
                                "args": [str(self.root / "missing-server.ts")],
                            },
                            "remote": {"serverUrl": "https://example.com/mcp"},
                        }
                    }
                ),
                encoding="utf-8",
            )
            self.assertFalse(update_sources.check_antigravity(config_dir=self.config_dir, csrf_token=None))

    def test_skips_cleanly_when_config_dir_absent(self):
        self.assertTrue(update_sources.check_antigravity(config_dir=self.root / "absent-config", csrf_token=None))


class SyncGembridgeTest(unittest.TestCase):
    def test_skips_cleanly_when_gateway_env_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / "missing-gateway.env"
            self.assertTrue(update_sources.sync_gembridge_curated(env_file=env_file))

    def test_syncs_curated_skills_when_gateway_env_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "personal-agent-extensions"
            skill_dir = repo / "skills" / "workflow-governance"
            skill_dir.mkdir(parents=True)
            (skill_dir / "SKILL.md").write_text(
                "---\nname: workflow-governance\ndescription: test\n---\n",
                encoding="utf-8",
            )
            skills_json = root / "skills.json"
            skills_json.write_text(json.dumps({"entries": []}), encoding="utf-8")
            curated = root / "curated-skills"
            env_file = root / "gateway.env"
            env_file.write_text(
                f"TASK_GATEWAY_TOKEN=FAKE\nTASK_GATEWAY_WORKSPACE_ROOT={root}\n",
                encoding="utf-8",
            )
            ok = update_sources.sync_gembridge_curated(
                env_file=env_file,
                extra_args=[
                    "--repo-root", str(repo),
                    "--skills-json", str(skills_json),
                    "--curated-dir", str(curated),
                ],
            )
            self.assertTrue(ok)
            self.assertIn("TASK_GATEWAY_TOKEN=FAKE\n", env_file.read_text(encoding="utf-8"))
            self.assertTrue((curated / "workflow-governance" / "SKILL.md").is_file())


if __name__ == "__main__":
    unittest.main()
