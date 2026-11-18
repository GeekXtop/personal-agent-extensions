"""Shared PreToolUse guardrail: Tier-1 command bans for Antigravity / ZCode / DSH.

Stdlib-only. The harness pipes one hook payload (JSON) to stdin and reads the
decision JSON from stdout. Deny is signalled via stdout JSON with exit code 0
(never via exit codes). Every failure mode -- malformed JSON, unknown payload
shape, non-shell tool, unexpected internal error -- fails open with exit 0
and "no decision" stdout (which every harness reads as allow) so this
guardrail can never wedge a harness.

Tier-1 hard denies (no ``ask`` decisions, nothing else is inspected):
- pip mutations: ``pip`` / ``pip3`` (or ``.exe`` variants), and
  ``<python|python3|py> -m pip ...`` -- the mutating subcommands
  (``install`` / ``uninstall`` / ``download`` / ``wheel`` / ``freeze``) and
  bare invocation without ``--version`` / ``-V`` / ``list`` / ``show`` /
  ``check`` / ``help`` deny; read-only invocations are allowed.
- ``git add -A`` / ``git add --all`` (stage explicit paths instead).
- Unquoted POSIX heredocs (``<<`` / ``<<-``). Bash here-strings (``<<<``) and
  PowerShell here-strings (``@'...'@`` / ``@"..."@``) are NOT heredocs and
  stay allowed. ``git clean`` / ``git restore`` / ``git checkout --`` /
  ``git reset --hard`` are never blocked here (AGENTS.md prose governs those).

Expected invocation (wired by hook manifests in later tasks):

    uv run --no-project python skills/workflow-governance/scripts/pretool_guardrail.py

Output contracts per harness ("no decision" = allow on every harness):
- Antigravity: deny -> ``{"decision": "deny", "reason": ...}``; allow ->
  ``{}`` -- the empty JSON object is reserved for responses that address
  the Antigravity shape. Malformed JSON / unknown payload shape cannot be
  attributed to a harness, so they also emit ``{}`` (valid JSON that every
  harness parses as "no decision").
- ZCode / DSH (Claude-Code-style): deny -> ``{"hookSpecificOutput":
  {"hookEventName": "PreToolUse", "permissionDecision": "deny",
  "permissionDecisionReason": ...}}``; allow -> empty stdout. Empty stdout
  is likewise "no decision" = allow on every harness, and is what an
  unexpected internal error emits (the harness is unknown at that point).
"""

from __future__ import annotations

import json
import re
import shlex
import sys

# ZCode/DSH tool_name values (case-insensitive) that execute shell commands.
_SHELL_TOOL_NAMES = {
    "bash", "sh", "zsh", "dash", "ksh",
    "bash.exe", "sh.exe", "zsh.exe",
    "pwsh", "pwsh.exe", "powershell", "powershell.exe",
}

# Read-only pip subcommands allowed even though mutating pip is banned.
# Version flags (--version / -V) are deliberately NOT members: the scan in
# _pip_mutation_reason skips args starting with "-" before any membership
# check, so these entries would never match; flags-only pip invocations
# (version or otherwise) are allowed by that function's fall-through.
_PIP_READONLY = {"list", "show", "check", "help"}

_PIP_EXES = {"pip", "pip3", "pip.exe", "pip3.exe"}
_PY_EXES = {"python", "python3", "py", "python.exe", "python3.exe", "py.exe"}

_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")

# Concise denial reasons (harnesses surface these back to the model).
_REASON_HEREDOC = (
    "Denied: unquoted POSIX heredoc (<<) is banned by workflow governance. "
    "Write a temp file or use a PowerShell here-string instead."
)
_REASON_PIP = (
    "Denied: pip mutation is banned by workflow governance. "
    "Use uv instead (uv add / uv run). "
    "Read-only pip (list/show/check/help/--version/-V) is allowed."
)
_REASON_GIT_ADD_ALL = (
    "Denied: 'git add -A/--all' is banned by workflow governance. "
    "Stage explicit paths instead."
)


# --------------------------------------------------------------------------
# Lexical helpers
# --------------------------------------------------------------------------

def _has_unquoted_posix_heredoc(cmd: str) -> bool:
    """True if ``cmd`` contains a heredoc operator (``<<``, ``<<-``) outside
    quotes, backslash escapes, ``<<<`` runs, and PowerShell here-string
    regions (``@'...'@`` / ``@"..."@`` openers must end their line; the
    closing ``'@`` / ``"@`` must start one).
    """
    i = 0
    n = len(cmd)
    in_single = False
    in_double = False
    ps_closer = ""  # when inside a PowerShell here-string: "'" or '"'
    while i < n:
        ch = cmd[i]
        if ps_closer:
            # Closing delimiter starts at a line beginning: \n'@ or \n"@
            if ch == "\n" and cmd[i + 1 : i + 3] == ps_closer + "@":
                ps_closer = ""
                i += 3
                continue
            i += 1
            continue
        if in_single:
            if ch == "'":
                in_single = False
            i += 1
            continue
        if in_double:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_double = False
            i += 1
            continue
        # Unquoted context.
        if ch == "\\":
            i += 2  # escaped char is inert
            continue
        if ch == "'":
            in_single = True
            i += 1
            continue
        if ch == '"':
            in_double = True
            i += 1
            continue
        if (
            ch == "@"
            and i + 2 < n
            and cmd[i + 1] in ("'", '"')
            and cmd[i + 2] == "\n"
        ):
            # PowerShell here-string opener: @' or @" at end of line.
            ps_closer = cmd[i + 1]
            i += 3
            continue
        if ch == "<" and i + 1 < n and cmd[i + 1] == "<":
            prev_ok = i == 0 or cmd[i - 1] != "<"
            follow = cmd[i + 2] if i + 2 < n else ""
            if prev_ok and follow != "<":
                return True
            while i < n and cmd[i] == "<":  # skip the whole <<< / <<<< run
                i += 1
            continue
        i += 1
    return False


def _split_shell_segments(cmd: str) -> list[str]:
    """Quote-aware split of ``cmd`` on ``;``, ``&`` (covers ``&&`` and
    background ``&``), ``|`` (covers ``||``) and newlines. PowerShell
    here-string regions are inert: their content is never treated as
    separator-bearing shell text, so here-strings are never blocked.
    """
    segments: list[str] = []
    buf: list[str] = []
    i = 0
    n = len(cmd)
    in_single = False
    in_double = False
    ps_closer = ""
    while i < n:
        ch = cmd[i]
        if ps_closer:
            buf.append(ch)
            if ch == "\n" and cmd[i + 1 : i + 3] == ps_closer + "@":
                buf.append(cmd[i + 1 : i + 3])
                ps_closer = ""
                i += 3
                continue
            i += 1
            continue
        if in_single:
            buf.append(ch)
            if ch == "'":
                in_single = False
            i += 1
            continue
        if in_double:
            buf.append(ch)
            if ch == "\\" and i + 1 < n:
                buf.append(cmd[i + 1])
                i += 2
                continue
            if ch == '"':
                in_double = False
            i += 1
            continue
        if ch == "\\":
            buf.append(ch)
            if i + 1 < n:
                buf.append(cmd[i + 1])
            i += 2
            continue
        if ch == "'":
            in_single = True
            buf.append(ch)
            i += 1
            continue
        if ch == '"':
            in_double = True
            buf.append(ch)
            i += 1
            continue
        if (
            ch == "@"
            and i + 2 < n
            and cmd[i + 1] in ("'", '"')
            and cmd[i + 2] == "\n"
        ):
            buf.append(ch)
            ps_closer = cmd[i + 1]
            i += 1
            continue
        if ch in (";", "|", "\n"):
            seg = "".join(buf).strip()
            if seg:
                segments.append(seg)
            buf = []
            i += 1
            continue
        if ch == "&":
            seg = "".join(buf).strip()
            if seg:
                segments.append(seg)
            buf = []
            while i < n and cmd[i] == "&":  # skip the whole && / & run
                i += 1
            continue
        buf.append(ch)
        i += 1
    seg = "".join(buf).strip()
    if seg:
        segments.append(seg)
    return segments


def _tokenize_segment(seg: str) -> list[str]:
    """Tokenize one command segment: ``shlex.split`` (posix) with a
    whitespace/quote-stripping fallback for unclosed quotes, then strip
    leading ``VAR=value`` env assignments and a leading ``command`` prefix.
    """
    try:
        tokens = shlex.split(seg, posix=True)
    except ValueError:
        tokens = [t.strip("\"'") for t in seg.split()]
    while tokens and (
        _ENV_ASSIGN_RE.match(tokens[0]) or tokens[0] == "command"
    ):
        tokens.pop(0)
    return tokens


# --------------------------------------------------------------------------
# Rule evaluation
# --------------------------------------------------------------------------

def _pip_mutation_reason(args: list[str]) -> str | None:
    """Deny reason for pip args unless the invocation is read-only.

    Spec §3.3: the mutating subcommands (``install`` / ``uninstall`` /
    ``download`` / ``wheel`` / ``freeze``) and bare invocation without
    ``--version`` / ``-V`` / ``list`` / ``show`` / ``check`` / ``help``
    deny. Read-only forms -- a ``list`` / ``show`` / ``check`` / ``help``
    subcommand, or flags-only args such as ``pip --version`` / ``pip -V``
    (help/version output, mutates nothing) -- allow.
    """
    if not args:
        return _REASON_PIP  # bare `pip` / `python -m pip`: no read-only signal
    for arg in args:
        if arg.startswith("-"):
            continue  # flags (incl. --version / -V) never name a subcommand
        if arg in _PIP_READONLY:
            return None
        return _REASON_PIP
    return None  # flags only (incl. --version / -V): help or version output


def evaluate_command(cmd: str) -> str | None:
    """Return the Tier-1 denial reason for ``cmd``, or None if allowed."""
    if _has_unquoted_posix_heredoc(cmd):
        return _REASON_HEREDOC
    for seg in _split_shell_segments(cmd):
        tokens = _tokenize_segment(seg)
        if not tokens:
            continue
        exe = re.split(r"[/\\]", tokens[0])[-1].lower()
        args = tokens[1:]
        if exe in _PIP_EXES:
            reason = _pip_mutation_reason(args)
            if reason:
                return reason
        elif exe in _PY_EXES and len(args) >= 2 and args[0] == "-m":
            module = re.split(r"[/\\]", args[1])[-1].lower()
            if module in ("pip", "pip3"):
                reason = _pip_mutation_reason(args[2:])
                if reason:
                    return reason
        elif exe == "git" and args and args[0] == "add":
            for arg in args[1:]:
                if arg == "--":
                    break  # everything after -- is a path, even "-A"
                if arg in ("-A", "--all"):
                    return _REASON_GIT_ADD_ALL
    return None


# --------------------------------------------------------------------------
# Harness payload routing
# --------------------------------------------------------------------------

def _process_antigravity(tool_call: dict) -> tuple[int, str, str]:
    name = tool_call.get("name")
    args = tool_call.get("args")
    if name != "run_command" or not isinstance(args, dict):
        return (0, "{}", "")
    cmd = args.get("CommandLine")
    if not isinstance(cmd, str) or not cmd.strip():
        return (0, "{}", "")
    reason = evaluate_command(cmd)
    if reason:
        return (0, json.dumps({"decision": "deny", "reason": reason}), "")
    return (0, "{}", "")


def _process_zcode_dsh(tool_name: str, tool_input: object) -> tuple[int, str, str]:
    if tool_name.lower() not in _SHELL_TOOL_NAMES:
        return (0, "", "")  # non-shell tool: fail open
    cmd = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(cmd, str) or not cmd.strip():
        return (0, "", "")
    reason = evaluate_command(cmd)
    if reason:
        payload = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }
        return (0, json.dumps(payload), "")
    return (0, "", "")


def process_payload(raw_stdin: str) -> tuple[int, str, str]:
    """Route one hook payload: (exit_code, stdout_text, stderr_text).

    Unknown/malformed payloads yield ``(0, "{}", "")`` -- ``{}`` is valid JSON
    that both harness families parse as "no decision" (fail open).
    """
    try:
        data = json.loads(raw_stdin)
    except ValueError:
        return (0, "{}", "")
    if not isinstance(data, dict):
        return (0, "{}", "")

    tool_call = data.get("toolCall")
    if isinstance(tool_call, dict):  # Antigravity
        return _process_antigravity(tool_call)

    tool_name = data.get("tool_name")
    if isinstance(tool_name, str):  # ZCode / DSH
        return _process_zcode_dsh(tool_name, data.get("tool_input"))

    return (0, "{}", "")  # unrecognized shape: fail open


def main() -> int:
    try:
        code, out, err = process_payload(sys.stdin.read())
    except Exception:
        return 0  # absolute fail-open: empty stdout = no decision = allow
    if out:
        sys.stdout.write(out + "\n")
    if err:
        sys.stderr.write(err + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
