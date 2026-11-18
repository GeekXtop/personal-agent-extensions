# Cross-Harness `AGENTS.md` Slimming, GCD Skill Offloading, and `PreToolUse` Guardrails Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Compress shared `AGENTS.md` to a ≤ 10.5 KB (Antigravity/DSH) / ≤ 13 KB (ZCode) operational kernel, offload deep-pipeline/release/review rules into a pure-GCD skill (`workflow-governance`), enforce Tier-1 command bans via one shared `PreToolUse` script, and wire all three harnesses (`antigravity`, `zcode`, `dsh`).

**Architecture:** `prompts/agents-md/base.md` holds the slimmed GCD kernel (keeping triage, 2 calibration examples, lightweight/standard invariants, verification 4 hard rules, and commit/cleanup discipline) while `targets/<target>/` keeps only existing platform fragments. Heavy conditional rules move to `skills/workflow-governance/SKILL.md` alongside `scripts/pretool_guardrail.py`, which parses shell command segments and emits Antigravity or ZCode/DSH JSON decisions. Thin platform manifests (`hooks.json` for Antigravity, `hooks/hooks.json` for ZCode & DSH) wire the single script across all three runtimes.

**Tech Stack:** Python 3 (stdlib only, run via `uv run --no-project python`), Node.js (`scripts/validate-skills.mjs`), YAML (`cordis.patch.yml`), JSON (`hooks.json`, `plugin.json`, `skills.json`, `marketplace.json`).

**Spec:** `docs/superpowers/specs/2026-11-19-agents-md-slimming-guardrails-design.md`

## Global Constraints

- Python runs strictly via `uv run --no-project python` (stdlib only, no third-party dependencies).
- Pure-marketplace invariant: never add `.codex-plugin/plugin.json` at repo root or `skills` field in `package.json`; `description` must match verbatim across `skills.json`, `.claude-plugin/marketplace.json`, `.zcode-plugin/plugin.json`, and `.antigravity-plugin/plugin.json`; `displayName` must match verbatim between `marketplace.json` and `.antigravity-plugin/plugin.json`.
- `SKILL.md` frontmatter allows single-line scalars only (`name`, `description`), with `description` ≤ 250 chars front-loaded for ZCode truncation.
- `workflow-governance` is referenced bare across all 3 targets (never `superpowers:workflow-governance`).
- Tier-1 hard `deny` only in `PreToolUse` (no `ask` gating for cleanup commands; no blocking PowerShell `@'...'@`/`@"..."@` here-strings or `<<<`).
- Preserve all existing `tests/test_sync_agents_md.py` invariants plus new size ceilings (`antigravity` ≤ 10500 B, `dsh` ≤ 10000 B, `zcode` ≤ 13000 B).
- Do not modify `~/.zcode/agents/*.md` or DSH `defaultPreset: danger-full-access`.

## Review Focus

- **Quoted false positives**: `git commit -m "ban git add -A and pip install"` or `echo "<<EOF"` must NOT trigger a `deny` because those tokens sit inside quotes, not command/redirection positions.
- **Compound & chained shell commands**: `cd repo && git add -A` or `FOO=1 pip install x; ls` must still trigger `deny` on the offending segment after `;`, `&&`, `||`, `|`, or `\n`.
- **Windows / PowerShell vs POSIX heredocs**: `pwsh` payloads using `@'\nhello\n'@` or `@"\nhello\n"@` or bash `cat <<< "hi"` must pass, while `cat <<EOF`, `cat <<'EOF'`, `cat <<-EOF` must `deny`.
- **Read-only `pip` & `py -m pip` variants**: `pip list`, `pip show pkg`, `pip --version`, `python -m pip check` pass; `pip3 install x`, `python -m pip install x`, `py -m pip uninstall x`, `pip.exe freeze` must `deny`.
- **Malformed stdin / non-shell tools**: invalid JSON or non-shell tools (`read_file`, `Read`, `edit_file`) fail open cleanly (`{}` exit 0 for Antigravity-shaped keys or empty stdout exit 0 otherwise) without crashing the harness.

---

### Task 1: Shared `PreToolUse` Guardrail Script & Unit Tests

**Files:**
- Create: `skills/workflow-governance/scripts/pretool_guardrail.py`
- Create: `skills/workflow-governance/tests/test_pretool_guardrail.py`

**Interfaces:**
- Produces:
  - `evaluate_command(cmd: str) -> str | None`: returns `None` if allowed, or concise denial reason string if blocked.
  - `process_payload(raw_stdin: str) -> tuple[int, str, str]`: returns `(exit_code, stdout_text, stderr_text)` handling Antigravity (`toolCall`), ZCode/DSH (`tool_name` + `tool_input`), and malformed JSON fail-open.
  - CLI entrypoint `main() -> int` reading `sys.stdin.read()`.

- [ ] **Step 1: Write failing tests covering all Tier-1 rules and all 5 Review Focus cases**

Create `skills/workflow-governance/tests/test_pretool_guardrail.py` testing:
1. `test_antigravity_denies_pip_git_add_all_and_heredoc`: `{"toolCall": {"name": "run_command", "args": {"CommandLine": ...}}}` → `exit_code == 0`, stdout JSON `{"decision": "deny", "reason": ...}` for `pip install requests`, `py -m pip install x`, `git add -A`, `git add --all`, `cat <<EOF\nhi\nEOF`, `cat <<-'END'`.
2. `test_zcode_and_dsh_deny_schema_for_bash_and_pwsh`: payloads with `tool_name` in `("Bash", "bash", "pwsh")` and `tool_input: {"command": ...}` → `exit_code == 0`, stdout JSON `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": ...}}`.
3. `test_allows_quoted_strings_and_readonly_pip`: `git commit -m "ban git add -A and pip install"`, `echo "cat <<EOF"`, `pip list`, `pip show uv`, `python -m pip --version`, `git add path/a.py path/b.py`, `git clean -fd`, `git restore foo.py`, `git checkout -- foo.py`, `git reset --hard` → allowed (`{}` on Antigravity, `""` on ZCode/DSH).
4. `test_allows_powershell_herestrings_and_here_strings_triple_lt`: `pwsh` commands `@'\nline1\n'@` and `@"\nline1\n"@` and `grep foo <<< "bar"` → allowed.
5. `test_compound_commands_detect_offending_segment`: `echo ok && git add -A`, `FOO=1 pip3 install x; ls`, `git status | cat\npython3 -m pip uninstall y` → `deny`.
6. `test_non_shell_tools_and_malformed_json_fail_open`: `toolCall.name == "read_file"`, `tool_name == "Read"`, and `"{bad json"` → `exit_code == 0`, fail-open stdout.

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run --no-project python -m unittest discover -s skills/workflow-governance/tests -v`
Expected: FAIL (`ModuleNotFoundError` / `ImportError` for `pretool_guardrail`).

- [ ] **Step 3: Implement `skills/workflow-governance/scripts/pretool_guardrail.py`**

Implement:
- `_has_unquoted_posix_heredoc(cmd: str) -> bool`: character-level scan tracking single/double quotes and backslash escapes; flags `<<` when neither preceded nor followed by `<` (skipping `<<<`) and not part of PowerShell `@'...'@` / `@"..."@`.
- `_split_shell_segments(cmd: str) -> list[str]`: quote-aware split on `;`, `&&`, `||`, `|`, `\n`.
- `_tokenize_segment(seg: str) -> list[str]`: quote-aware tokenization (`shlex.split` with `posix=True`, falling back to whitespace/quote stripping on unclosed quotes), stripping leading `VAR=val` env assignments and `command` prefix.
- `evaluate_command(cmd: str) -> str | None`: checks `_has_unquoted_posix_heredoc`, then each segment's command-position executable (`basename.lower()`): `pip`/`pip3`/`pip.exe`/`pip3.exe` or `(python|python3|py)(\.exe)? -m pip` (allowing read-only `list`/`show`/`check`/`help`/`--version`/`-V`), and `git add` carrying `-A` or `--all`.
- `process_payload(raw_stdin: str) -> tuple[int, str, str]`: routes Antigravity (`toolCall`) vs ZCode/DSH (`tool_name`), returning exact harness JSON.

- [ ] **Step 4: Run unit tests to verify they pass**

Run: `uv run --no-project python -m unittest discover -s skills/workflow-governance/tests -v`
Expected: PASS (all 6 test methods green).

- [ ] **Step 5: Commit Task 1**

```bash
git add skills/workflow-governance/scripts/pretool_guardrail.py skills/workflow-governance/tests/test_pretool_guardrail.py
git commit -m "feat(workflow-governance): add cross-harness PreToolUse guardrail script"
```

---

### Task 2: `workflow-governance` Skill, Hook Manifests & Marketplace Registration

**Files:**
- Create: `skills/workflow-governance/SKILL.md`
- Create: `skills/workflow-governance/.antigravity-plugin/plugin.json`
- Create: `skills/workflow-governance/.zcode-plugin/plugin.json`
- Create: `skills/workflow-governance/hooks.json`
- Create: `skills/workflow-governance/hooks/hooks.json`
- Modify: `skills.json`
- Modify: `.claude-plugin/marketplace.json`
- Modify: `skills/agent-extensions-upgrade/SKILL.md:53`

**Interfaces:**
- Consumes: `skills/workflow-governance/scripts/pretool_guardrail.py` (from Task 1).
- Produces:
  - Registered skill/plugin name `workflow-governance` (7th marketplace entry, version `0.1.1`).
  - Antigravity plugin-root `hooks.json` (`matcher: "run_command"`, `command: "uv run --no-project python ./scripts/pretool_guardrail.py"`).
  - ZCode & DSH `hooks/hooks.json` (`matcher: "Bash|bash|pwsh"`, `command: "uv run --no-project python \"${CLAUDE_PLUGIN_ROOT}/scripts/pretool_guardrail.py\""`).

- [ ] **Step 1: Write `skills/workflow-governance/SKILL.md` and manifests**

- `SKILL.md`:
  - Single-line scalar `name: workflow-governance`
  - Single-line `description:` ≤ 220 chars, front-loaded trigger wording (use before starting Depth tasks, Worktree isolation/fallback, release-layer checks, or independent code review).
  - Body covers (with 1-line note that ZCode adds `superpowers:` prefix to Superpowers skills):
    1. Depth 5-step pipeline (`brainstorming` → spec confirmation wait → `writing-plans` + execution handoff wait → `subagent-driven-development` / `executing-plans` → `finishing-a-development-branch` + fallback main-tree verification/commit confirmation).
    2. Artifact directory precedence (`项目规则 > 技能正文 > 兜底路径: docs/superpowers/specs/, docs/superpowers/plans/, .superpowers/sdd/<plan-basename>/`) + mandatory traceability fields (`spec`/`plan` paths, `workspace`, inline rationale).
    3. Worktree Step 0, `.worktrees/` preference, fallback exit conditions & `workspace: 主工作树 + 理由` logging, main-tree explicit `git add <files>...` + re-check for concurrent untracked files, checkpoint WIP commit moments (clean / branch switch / cross-session handoff; must squash/fix before push/PR).
    4. Release-layer gate (CI parity promise & local fill for missing checks), new-gate 3-part declaration (protected behavior, scope, timing), SDD/deep-flow independent code review (`requesting-code-review` / `receiving-code-review`).
- Create `.antigravity-plugin/plugin.json` (`displayName: "Workflow Governance"`, `version: "0.1.1"`, `category: "Developer Tools"`) and `.zcode-plugin/plugin.json` (`version: "0.1.1"`, `skills: ["./"]`) with identical `description`.
- Create `hooks.json` (Antigravity plugin root) and `hooks/hooks.json` (ZCode/DSH).
- Register `workflow-governance` in `skills.json` and `.claude-plugin/marketplace.json`, and update `skills/agent-extensions-upgrade/SKILL.md` line 53 (`**6**` → `**7**`, listing `workflow-governance`).

- [ ] **Step 2: Run marketplace validator and guardrail tests**

Run: `npm test` and `uv run --no-project python -m unittest discover -s skills/workflow-governance/tests -v`
Expected: `✓ 校验通过（7 个技能 / 7 个插件条目）` and all guardrail tests PASS.

- [ ] **Step 3: Commit Task 2**

```bash
git add skills/workflow-governance/SKILL.md skills/workflow-governance/.antigravity-plugin/plugin.json skills/workflow-governance/.zcode-plugin/plugin.json skills/workflow-governance/hooks.json skills/workflow-governance/hooks/hooks.json skills.json .claude-plugin/marketplace.json skills/agent-extensions-upgrade/SKILL.md
git commit -m "feat(workflow-governance): add GCD governance skill, hooks, and marketplace entry"
```

---

### Task 3: Slim `prompts/agents-md/base.md`, Add Size-Budget Tests & Sync `AGENTS.md`

**Files:**
- Modify: `prompts/agents-md/base.md`
- Modify: `prompts/agents-md/targets/zcode/peak-hours.md` (optional minor tightening if needed to stay under 13 KB; keep exact time/check rule)
- Modify: `tests/test_sync_agents_md.py:52-70`

**Interfaces:**
- Consumes: bare skill name `workflow-governance` (from Task 2).
- Produces: rendered `~/.gemini/config/AGENTS.md` (≤ 10,500 B), `~/.dsh/AGENTS.md` (≤ 10,000 B), `~/.zcode/AGENTS.md` (≤ 13,000 B).

- [ ] **Step 1: Add size-budget & bare `workflow-governance` assertions to `tests/test_sync_agents_md.py`**

In `test_render_all_targets_no_unresolved_tokens_and_lf_normalized`:
- Assert `"workflow-governance"` in `rendered` and `"superpowers:workflow-governance"` NOT in `rendered` for all 3 targets.
- Assert `len(rendered.encode("utf-8")) <= {"antigravity": 10500, "dsh": 10000, "zcode": 13000}[target]`.

- [ ] **Step 2: Run `test_sync_agents_md.py` to verify it fails on current ~20 KB templates**

Run: `uv run --no-project python -m unittest tests.test_sync_agents_md -v`
Expected: FAIL on byte-size ceiling and missing `workflow-governance` assertion.

- [ ] **Step 3: Rewrite `prompts/agents-md/base.md` as the compressed GCD kernel**

Preserve faithfully:
- `## 基础环境`: Win11, 简体中文, Python 走 `uv` (`uv run` / `uv add`); note `PreToolUse` Hook enforces `pip`/heredoc/`git add -A`.
- `{{PRIVATE:zcode-crypto-desensitize}}` and `{{SLOT:prelude}}`.
- `## 本节与技能的关系` + `{{SLOT:skill-loading}}`: priority, 3 Superpowers overrides, `{{EXTRA_SECTIONS_NOTE}}`.
- `## 定级规则`: filesystem-change trigger (scratch exempt), `【定级：轻量/标准/深度】` output + compressed line + per-task `沿用`, 7 depth items + range action (≥10 files / ≥3 top-level dirs), 4 lightweight items, **plus the 2 calibration examples** compressed to 2 crisp lines.
- `## 执行流程`: 3-tier matrix (**轻量**, **标准** with `systematic-debugging` on bug/failure, **深度** starting with **先加载 `workflow-governance`**, followed by the 5-step Superpowers pipeline & mandatory spec/plan waits).
- `{{SLOT:subagent-policy}}` and `{{SLOT:peak-hours}}`.
- `## 通用纪律`: 简短指令授权边界、明确实施指令不回头探索、TDD 红绿（含轻量回归红绿）、`{{SLOT:subagent-parallel}}`、Worktree 触发偏好（`.worktrees/` + 主工作树显式路径提交）、验证通过即提交 & 探索收敛、主 Agent 独占 `git commit` 与清扫/回滚前确认（`git clean`/`git restore`/`git checkout --`/`git reset --hard` 子代理严禁）、升/降级棘轮、完整流程/快速原型服从条款。
- `## 验证与审查`: 4 hard rules（当前状态证据、证据跨阶段存续、独立查子代理 diff、回归红绿）+ 迭代/提交/全量三层、重型验证串行、深度/SDD 独立审查指针（`workflow-governance`）。

- [ ] **Step 4: Run `test_sync_agents_md.py` and sync all 3 targets**

Run:
1. `uv run --no-project python -m unittest tests.test_sync_agents_md -v`
2. `uv run --no-project python scripts/sync_agents_md.py --write`
3. `uv run --no-project python scripts/sync_agents_md.py`
Expected: all tests PASS, all 3 targets updated and `--check` prints `ok` with exit code `0`. Print byte sizes for all 3 rendered files.

- [ ] **Step 5: Commit Task 3**

```bash
git add prompts/agents-md/base.md tests/test_sync_agents_md.py
git commit -m "refactor(agents-md): slim shared kernel and offload deep manual to workflow-governance"
```

---

### Task 4: Cross-Harness Hook Wiring & Live Smoke Verification

**Files:**
- Modify: `C:\Users\Wilbu\.zcode\cli\config.json` (via `zcode.cmd plugins marketplace update` + `plugins install`)
- Modify: `C:\Users\Wilbu\.dsh\profiles\desktop\cordis.patch.yml`
- Modify: `C:\Users\Wilbu\.dsh\profiles\web\cordis.patch.yml`

**Interfaces:**
- Consumes: `skills/workflow-governance/hooks.json`, `skills/workflow-governance/hooks/hooks.json`, `skills/workflow-governance/scripts/pretool_guardrail.py`.
- Produces: active `PreToolUse` guardrails + updated `AGENTS.md` across Antigravity, ZCode 3.18.2, and DSH (`desktop` & `web`).

- [ ] **Step 1: Wire ZCode 3.18.2 plugin marketplace & install `workflow-governance@personal-agent-extensions`**

Run:
```powershell
& "C:\Users\Wilbu\AppData\Roaming\npm\zcode.cmd" plugins marketplace update personal-agent-extensions
& "C:\Users\Wilbu\AppData\Roaming\npm\zcode.cmd" plugins install workflow-governance@personal-agent-extensions
& "C:\Users\Wilbu\AppData\Roaming\npm\zcode.cmd" plugins list
```
Expected: `workflow-governance@personal-agent-extensions` installed and enabled at version `0.1.1`.

- [ ] **Step 2: Wire DSH (`desktop` & `web` profiles)**

In both `C:\Users\Wilbu\.dsh\profiles\desktop\cordis.patch.yml` and `C:\Users\Wilbu\.dsh\profiles\web\cordis.patch.yml`, insert under `- insert:`:
```yaml
    - id: hooks-claude-code
      name: '@deepseek-ai/dsh-hooks-claude-code'
      config:
        configPath: 'E:/Developer/01-GeekXtop/_AI/agent-extensions/personal-agent-extensions/skills/workflow-governance/hooks/hooks.json'
        pluginRoot: 'E:/Developer/01-GeekXtop/_AI/agent-extensions/personal-agent-extensions/skills/workflow-governance'
```
Validate YAML parse of both `cordis.patch.yml` files (using Node `js-yaml` from `~/.dsh/profiles/node_modules/js-yaml` or Python check stripping `!!js`).

- [ ] **Step 3: Live smoke test across all 3 hook shapes & run full repository verification**

1. Pipe live Antigravity `run_command`, ZCode `Bash`, and DSH `bash`/`pwsh` JSON payloads through `uv run --no-project python skills/workflow-governance/scripts/pretool_guardrail.py` (testing both `deny` on `pip install foo` / `git add -A` / `cat <<EOF` and `allow` on `git commit -m "git add -A"` / PowerShell `@'\na\n'@`).
2. Verify Antigravity `C:\Users\Wilbu\.gemini\config\plugins.json` still includes `personal-agent-extensions/skills` and `skills/workflow-governance/hooks.json` is valid JSON.
3. Run full suite serially:
   - `npm test`
   - `uv run --no-project python -m unittest discover -s tests -v`
   - `uv run --no-project python -m unittest discover -s skills/workflow-governance/tests -v`
   - `uv run --no-project python scripts/sync_agents_md.py`
Expected: every check passes with 0 failures and clean `git status` in `personal-agent-extensions`.
