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


if __name__ == "__main__":
    unittest.main()
