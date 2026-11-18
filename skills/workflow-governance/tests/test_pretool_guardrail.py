"""Unit tests for the shared PreToolUse guardrail script.

The script module lives in the sibling ``scripts`` directory. A minimal
``sys.path`` insertion lets ``unittest discover`` import it without any
packaging or ``__init__.py`` files. Run from the repo root:

    uv run --no-project python -m unittest discover -s skills/workflow-governance/tests -v
"""

import json
import os
import sys
import unittest

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_SCRIPTS_DIR = os.path.normpath(os.path.join(_TESTS_DIR, os.pardir, "scripts"))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

import pretool_guardrail as guard  # noqa: E402  (sys.path set up above)


def antigravity_payload(command):
    """Antigravity hook payload shape: toolCall.name == "run_command"."""
    return {"toolCall": {"name": "run_command", "args": {"CommandLine": command}}}


def harness_payload(tool_name, command):
    """ZCode / DSH hook payload shape: tool_name + tool_input.command."""
    return {"tool_name": tool_name, "tool_input": {"command": command}}


class PreToolGuardrailTests(unittest.TestCase):
    # ---- shared helpers -------------------------------------------------

    def _deny_antigravity(self, command):
        """Antigravity deny contract: exit 0, {"decision": "deny", "reason": ...}."""
        code, out, err = guard.process_payload(json.dumps(antigravity_payload(command)))
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        decision = json.loads(out)
        self.assertEqual(
            set(decision.keys()), {"decision", "reason"}, "unexpected deny JSON shape"
        )
        self.assertEqual(decision["decision"], "deny")
        self.assertTrue(decision["reason"])

    def _deny_harness(self, tool_name, command):
        """ZCode/DSH deny contract: exit 0, hookSpecificOutput deny JSON."""
        code, out, err = guard.process_payload(json.dumps(harness_payload(tool_name, command)))
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        decision = json.loads(out)
        self.assertEqual(set(decision.keys()), {"hookSpecificOutput"})
        hso = decision["hookSpecificOutput"]
        self.assertEqual(
            set(hso.keys()),
            {
                "hookEventName",
                "permissionDecision",
                "permissionDecisionReason",
            },
        )
        self.assertEqual(hso["hookEventName"], "PreToolUse")
        self.assertEqual(hso["permissionDecision"], "deny")
        self.assertIsInstance(hso["permissionDecisionReason"], str)
        self.assertTrue(hso["permissionDecisionReason"])

    def _allow_both(self, command):
        """Allowed contract: {"decision": "allow"} on Antigravity, "" on ZCode/DSH."""
        code, out, err = guard.process_payload(json.dumps(antigravity_payload(command)))
        self.assertEqual((code, out, err), (0, json.dumps({"decision": "allow"}), ""))
        for tool_name in ("Bash", "pwsh"):
            code, out, err = guard.process_payload(json.dumps(harness_payload(tool_name, command)))
            self.assertEqual((code, out, err), (0, "", ""))

    # ---- 1. Antigravity schema, Tier-1 bans -----------------------------

    def test_antigravity_denies_pip_git_add_all_and_heredoc(self):
        banned = [
            "pip install requests",
            "py -m pip install x",
            "pip",  # bare invocation: no version/list/etc. signal (spec §3.3)
            "pip3",
            "python -m pip",
            "git add -A",
            "git add --all",
            "git -C repo add -A",
            "git --no-pager -c core.autocrlf=false add --all",
            "py -3.12 -m pip install requests",
            "python -u -m pip uninstall y",
            "cat <<EOF\nhi\nEOF",
            "cat <<'EOF'\nhi\nEOF",  # quoting the delimiter does not exempt it
            "cat <<-EOF\nhi\nEOF",
            "cat <<-'END'",
        ]
        for cmd in banned:
            with self.subTest(command=cmd):
                self._deny_antigravity(cmd)

    # ---- 2. ZCode/DSH schema, deny JSON shape ---------------------------

    def test_zcode_and_dsh_deny_schema_for_bash_and_pwsh(self):
        cases = [
            ("Bash", "pip install requests"),
            ("Bash", "pip"),  # bare pip deny on the ZCode/DSH shape too
            ("bash", "git add -A"),
            ("pwsh", "git add --all"),
            ("pwsh", "cat <<EOF\nhi\nEOF"),
            ("Bash", "cat <<'EOF'\nhi\nEOF"),
        ]
        for tool_name, cmd in cases:
            with self.subTest(tool=tool_name, command=cmd):
                self._deny_harness(tool_name, cmd)

    # ---- 3. quoted text / read-only pip / allowed git -------------------

    def test_allows_quoted_strings_and_readonly_pip(self):
        allowed = [
            'git commit -m "ban git add -A and pip install"',
            'echo "cat <<EOF"',
            "pip list",
            "pip show uv",
            "pip --version",
            "pip -V",
            "pip help",
            "python -m pip --version",
            "python -m pip check",
            "git add path/a.py path/b.py",
            "git clean -fd",
            "git restore foo.py",
            "git checkout -- foo.py",
            "git reset --hard",
        ]
        for cmd in allowed:
            with self.subTest(command=cmd):
                self._allow_both(cmd)

    # ---- 4. PowerShell here-strings and bash <<< ------------------------

    def test_allows_powershell_herestrings_and_here_strings_triple_lt(self):
        allowed = [
            "@'\nline1\n'@",
            "@\"\nline1\n\"@",
            "@'\r\nline1\r\n'@",
            "@\"\r\nline1\r\n\"@",
            'grep foo <<< "bar"',
        ]
        for cmd in allowed:
            with self.subTest(command=cmd):
                self._allow_both(cmd)

    # ---- 5. compound commands: offending segment detected ---------------

    def test_compound_commands_detect_offending_segment(self):
        banned = [
            "echo ok && git add -A",
            "false || git add -A",
            "FOO=1 pip3 install x; ls",
            "git status | cat\npython3 -m pip uninstall y",
        ]
        for cmd in banned:
            with self.subTest(command=cmd):
                self._deny_antigravity(cmd)
                self._deny_harness("Bash", cmd)

    # ---- 6. non-shell tools and malformed JSON fail open ----------------

    def test_non_shell_tools_and_malformed_json_fail_open(self):
        # Antigravity non-shell tool -> {"decision": "allow"}.
        code, out, err = guard.process_payload(
            json.dumps({"toolCall": {"name": "read_file", "args": {"Path": "x"}}})
        )
        self.assertEqual((code, out, err), (0, json.dumps({"decision": "allow"}), ""))

        # ZCode/DSH non-shell tool -> harness-identified allow "".
        code, out, err = guard.process_payload(
            json.dumps({"tool_name": "Read", "tool_input": {"file_path": "x"}})
        )
        self.assertEqual((code, out, err), (0, "", ""))

        # Malformed JSON / unknown shape without Antigravity env -> empty stdout fail-open.
        orig_env = os.environ.copy()
        try:
            os.environ.pop("PLUGIN_ROOT", None)
            os.environ.pop("CLAUDE_PLUGIN_ROOT", None)
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
            code, out, err = guard.process_payload("{bad json")
            self.assertEqual((code, out, err), (0, "", ""))
            code, out, err = guard.process_payload(json.dumps({"unrelated": True}))
            self.assertEqual((code, out, err), (0, "", ""))

            # Under Antigravity env (PLUGIN_ROOT only) -> {"decision": "allow"}.
            os.environ["PLUGIN_ROOT"] = "C:/fake/plugin"
            code, out, err = guard.process_payload("{bad json")
            self.assertEqual((code, out, err), (0, json.dumps({"decision": "allow"}), ""))
        finally:
            os.environ.clear()
            os.environ.update(orig_env)


if __name__ == "__main__":
    unittest.main()
