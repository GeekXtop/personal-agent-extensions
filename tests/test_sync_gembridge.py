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
    DEFAULT_EXCLUDED_SKILLS,
    DEFAULT_EXCLUDES,
    SyncError,
    apply_gateway_env,
    collect_curated_skills,
    discover_skill_roots,
    main,
    sync_curated_skills,
)


def _mk_skill(skills_dir: Path, name: str, body: str = "test") -> Path:
    d = skills_dir / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {body}\n---\n", encoding="utf-8")
    return d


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


class TestCollectAndSyncCuratedSkills(unittest.TestCase):
    def test_filters_excluded_skills_and_mirrors_incrementally(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s1 = root / "personal"
            wg = _mk_skill(s1, "workflow-governance")
            (wg / "__pycache__").mkdir()
            (wg / "__pycache__" / "junk.pyc").write_bytes(b"pyc")
            (wg / ".git").mkdir()
            (wg / ".git" / "HEAD").write_text("ref", encoding="utf-8")
            (wg / "refs").mkdir()
            (wg / "refs" / "note.md").write_text("ok", encoding="utf-8")
            _mk_skill(s1, "agent-extensions-upgrade")

            s2 = root / "superpowers"
            bs = _mk_skill(s2, "brainstorming", "v1")
            _mk_skill(s2, "executing-plans")

            s3 = root / "obsidian"
            _mk_skill(s3, "obadr")
            _mk_skill(s3, "obdoc")

            s4 = root / "shadcn"
            _mk_skill(s4, "shadcn")

            selected = collect_curated_skills(
                [str(s1), str(s2), str(s3), str(s4)],
                DEFAULT_EXCLUDED_SKILLS,
            )
            self.assertEqual(
                sorted(selected),
                ["brainstorming", "obadr", "shadcn", "workflow-governance"],
            )

            curated = root / "curated-skills"
            # Dry run reports changes without creating dir
            changes = sync_curated_skills(curated, selected, write=False)
            self.assertEqual(len(changes), 4)
            self.assertFalse(curated.exists())

            # Write mirrors regular files, skips __pycache__ and .git
            sync_curated_skills(curated, selected, write=True)
            self.assertTrue((curated / "workflow-governance" / "SKILL.md").is_file())
            self.assertTrue((curated / "workflow-governance" / "refs" / "note.md").is_file())
            self.assertFalse((curated / "workflow-governance" / "__pycache__").exists())
            self.assertFalse((curated / "workflow-governance" / ".git").exists())

            # Idempotent check
            self.assertEqual(sync_curated_skills(curated, selected, write=False), [])

            # Source modification triggers update
            (bs / "SKILL.md").write_text("---\nname: brainstorming\ndescription: v2\n---\n", encoding="utf-8")
            ch_upd = sync_curated_skills(curated, selected, write=True)
            self.assertEqual(ch_upd, ["update brainstorming"])
            self.assertIn("v2", (curated / "brainstorming" / "SKILL.md").read_text(encoding="utf-8"))

            # Removed skill is pruned
            del selected["shadcn"]
            ch_rm = sync_curated_skills(curated, selected, write=True)
            self.assertEqual(ch_rm, ["remove shadcn"])
            self.assertFalse((curated / "shadcn").exists())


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
                "TASK_GATEWAY_SKILL_ROOTS": r"E:\curated-skills",
                "TASK_GATEWAY_TRUSTED_RULE_ROOTS": r"E:\proj",
            }
            changes = apply_gateway_env(env_file, updates, write=False)
            self.assertTrue(changes)
            self.assertEqual(env_file.read_text(encoding="utf-8"), original)

            changes_w = apply_gateway_env(env_file, updates, write=True)
            self.assertTrue(changes_w)
            backup = env_file.with_suffix(".env.bak-gembridge-sync")
            self.assertEqual(backup.read_text(encoding="utf-8"), original)
            raw = env_file.read_text(encoding="utf-8")
            self.assertIn("TASK_GATEWAY_TOKEN=FAKE_TOKEN_12345\n", raw)
            self.assertIn("TASK_GATEWAY_PORT=8787\n", raw)
            self.assertIn("TASK_GATEWAY_AUTO_LOAD_CONTEXT=auto\n", raw)
            self.assertIn("TASK_GATEWAY_SKILL_ROOTS=E:\\curated-skills\n", raw)
            self.assertIn("TASK_GATEWAY_TRUSTED_RULE_ROOTS=E:\\proj\n", raw)
            self.assertNotIn("\r", raw)

            self.assertEqual(apply_gateway_env(env_file, updates, write=False), [])


class TestMainCli(unittest.TestCase):
    def test_check_write_converge_and_missing_env_exit_2(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = root / "personal-agent-extensions"
            _mk_skill(repo / "skills", "workflow-governance")
            _mk_skill(repo / "skills", "agent-extensions-upgrade")
            skills_json = root / "skills.json"
            skills_json.write_text(json.dumps({"entries": []}), encoding="utf-8")
            env_file = root / "gateway.env"

            curated = (root / "curated-skills").resolve()
            # Missing gateway.env -> exit 2
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = main([
                    "--repo-root", str(repo),
                    "--skills-json", str(skills_json),
                    "--env-file", str(env_file),
                    "--curated-dir", str(curated),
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
                    "--curated-dir", str(curated),
                ])
            self.assertEqual(rc, 1)

            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = main([
                    "--write",
                    "--repo-root", str(repo),
                    "--skills-json", str(skills_json),
                    "--env-file", str(env_file),
                    "--curated-dir", str(curated),
                ])
            self.assertEqual(rc, 0, out.getvalue() + err.getvalue())

            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = main([
                    "--repo-root", str(repo),
                    "--skills-json", str(skills_json),
                    "--env-file", str(env_file),
                    "--curated-dir", str(curated),
                ])
            self.assertEqual(rc, 0, out.getvalue() + err.getvalue())
            content = env_file.read_text(encoding="utf-8")
            self.assertIn(f"TASK_GATEWAY_SKILL_ROOTS={curated}", content)
            self.assertIn("TASK_GATEWAY_TOKEN=FAKE\n", content)
            self.assertIn("TASK_GATEWAY_TRUSTED_RULE_ROOTS=" + str(root.resolve()), content)
            self.assertTrue((curated / "workflow-governance" / "SKILL.md").is_file())
            self.assertFalse((curated / "agent-extensions-upgrade").exists())


if __name__ == "__main__":
    unittest.main()
