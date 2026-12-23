"""Contract tests for scripts/sync_gembridge.py against synthetic fixtures.

Never touches real Path.home().
"""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from scripts.sync_gembridge import (
    DEFAULT_EXCLUDES,
    SyncError,
    apply_gateway_env,
    discover_skill_roots,
    main,
)


def _mk_skill(skills_dir: Path, name: str) -> None:
    d = skills_dir / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(f"---\nname: {name}\ndescription: test\n---\n", encoding="utf-8")


class TestDiscoverSkillRoots(unittest.TestCase):
    def test_excludes_filters_empty_and_deduplicates_in_order(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = root / "personal-agent-extensions"
            _mk_skill(repo / "skills", "workflow-governance")

            sp = root / "superpowers" / "skills"
            _mk_skill(sp, "brainstorming")

            shadcn = root / "shadcn-ui" / "skills"
            _mk_skill(shadcn, "shadcn")

            cf = root / "cloudflare-skills" / "skills"
            _mk_skill(cf, "cf-cli")

            dv = root / "openai-plugins" / "plugins" / "build-web-data-visualization" / "skills"
            _mk_skill(dv, "d3-data-visualization")

            empty_dir = root / "empty-hub" / "skills"
            (empty_dir / "nested-only" / "deep").mkdir(parents=True, exist_ok=True)

            skills_json = root / "skills.json"
            skills_json.write_text(
                json.dumps(
                    {
                        "entries": [
                            {"path": str(repo / "skills")},  # duplicate
                            {"path": str(shadcn)},
                            {"path": str(cf)},
                            {"path": str(dv)},
                            {"path": str(empty_dir)},
                            {"path": str(root / "missing-skills")},
                        ]
                    }
                ),
                encoding="utf-8",
            )

            found = discover_skill_roots(repo, skills_json, DEFAULT_EXCLUDES)
            self.assertEqual(
                found,
                [
                    str((repo / "skills").resolve()),
                    str(sp.resolve()),
                    str(shadcn.resolve()),
                ],
            )


class TestApplyGatewayEnv(unittest.TestCase):
    def test_missing_env_file_raises_without_creating(self):
        with tempfile.TemporaryDirectory() as td:
            env_file = Path(td) / "gateway.env"
            with self.assertRaisesRegex(SyncError, "gateway.env"):
                apply_gateway_env(env_file, {"TASK_GATEWAY_AUTO_LOAD_CONTEXT": "auto"}, write=True)
            self.assertFalse(env_file.exists())

    def test_preserves_token_and_unmanaged_keys_with_backup(self):
        with tempfile.TemporaryDirectory() as td:
            env_file = Path(td) / "gateway.env"
            original = (
                "# Managed by GemBridge\n"
                "TASK_GATEWAY_TOKEN=FAKE_TOKEN_12345\n"
                "TASK_GATEWAY_PORT=8787\n"
                "TASK_GATEWAY_AUTO_LOAD_CONTEXT=off\n"
            )
            env_file.write_text(original, encoding="utf-8", newline="\n")

            updates = {
                "TASK_GATEWAY_AUTO_LOAD_CONTEXT": "auto",
                "TASK_GATEWAY_SKILL_ROOTS": r"E:\a\skills;E:\b\skills",
                "TASK_GATEWAY_TRUSTED_RULE_ROOTS": r"E:\proj",
            }
            # Dry run reports diff and does not write
            changes = apply_gateway_env(env_file, updates, write=False)
            self.assertTrue(changes)
            self.assertEqual(env_file.read_text(encoding="utf-8"), original)

            # Write applies atomically, creates backup, preserves token
            changes_w = apply_gateway_env(env_file, updates, write=True)
            self.assertTrue(changes_w)
            backup = env_file.with_suffix(".env.bak-gembridge-sync")
            self.assertEqual(backup.read_text(encoding="utf-8"), original)
            raw = env_file.read_text(encoding="utf-8")
            self.assertIn("TASK_GATEWAY_TOKEN=FAKE_TOKEN_12345\n", raw)
            self.assertIn("TASK_GATEWAY_PORT=8787\n", raw)
            self.assertIn("TASK_GATEWAY_AUTO_LOAD_CONTEXT=auto\n", raw)
            self.assertIn("TASK_GATEWAY_SKILL_ROOTS=E:\\a\\skills;E:\\b\\skills\n", raw)
            self.assertIn("TASK_GATEWAY_TRUSTED_RULE_ROOTS=E:\\proj\n", raw)
            self.assertNotIn("\r", raw)

            # Second check converges
            self.assertEqual(apply_gateway_env(env_file, updates, write=False), [])


class TestMainCli(unittest.TestCase):
    def test_check_write_converge_and_missing_env_exit_2(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = root / "personal-agent-extensions"
            _mk_skill(repo / "skills", "workflow-governance")
            skills_json = root / "skills.json"
            skills_json.write_text(json.dumps({"entries": []}), encoding="utf-8")
            env_file = root / "gateway.env"

            # Missing gateway.env -> exit 2
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = main([
                    "--repo-root", str(repo),
                    "--skills-json", str(skills_json),
                    "--env-file", str(env_file),
                ])
            self.assertEqual(rc, 2)
            self.assertFalse(env_file.exists())

            # Create gateway.env -> check exit 1 -> write exit 0 -> check exit 0
            env_file.write_text(
                "TASK_GATEWAY_TOKEN=FAKE\nTASK_GATEWAY_WORKSPACE_ROOT=" + str(root) + "\n",
                encoding="utf-8",
            )
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = main([
                    "--repo-root", str(repo),
                    "--skills-json", str(skills_json),
                    "--env-file", str(env_file),
                ])
            self.assertEqual(rc, 1)

            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = main([
                    "--write",
                    "--repo-root", str(repo),
                    "--skills-json", str(skills_json),
                    "--env-file", str(env_file),
                ])
            self.assertEqual(rc, 0, out.getvalue() + err.getvalue())

            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = main([
                    "--repo-root", str(repo),
                    "--skills-json", str(skills_json),
                    "--env-file", str(env_file),
                ])
            self.assertEqual(rc, 0, out.getvalue() + err.getvalue())
            content = env_file.read_text(encoding="utf-8")
            self.assertIn("TASK_GATEWAY_TRUSTED_RULE_ROOTS=" + str(root.resolve()), content)


if __name__ == "__main__":
    unittest.main()
