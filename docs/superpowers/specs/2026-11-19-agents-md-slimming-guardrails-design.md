# Cross-Harness `AGENTS.md` Slimming, GCD Skill Offloading, and `PreToolUse` Guardrails Design

**Date**: 2026-11-19
**Status**: Approved (2026-11-19; GCD revision + 2 calibration examples retained in `base.md`)
**Target Repo**: `E:\Developer\01-GeekXtop\_AI\agent-extensions\personal-agent-extensions`
**Local Harness Targets**:
- Antigravity: `C:\Users\Wilbu\.gemini\config\`
- ZCode (Desktop 3.18.2 / CLI 0.17.1): `C:\Users\Wilbu\.zcode\`
- DSH: `C:\Users\Wilbu\.dsh\`

---

## 1. Intent & Why

Currently, rendered global `AGENTS.md` files (`20,083` B on Antigravity, `22,293` B on ZCode, `17,352` B on DSH) inject heavy deep-pipeline manuals, nested patch caveats, and probabilistic command prohibitions into every turn.

Following the **Greatest Common Denominator (GCD)** principle:
1. Keep the shared engineering kernel (`prompts/agents-md/base.md`) concise and uniform across all three harnesses, leaving only each harness's genuinely required fragments under `prompts/agents-md/targets/<target>/`.
2. Extract only the truly cross-harness heavy conditional procedures (depth pipeline details, artifact fallback & traceability, worktree fallback exits, release/new-gate & code-review protocols) into one shared on-demand skill (`skills/workflow-governance/`), with **no** single-harness special files inside the skill.
3. Enforce deterministic Tier-1 command prohibitions (`pip` mutations, `git add -A`/`--all`, POSIX `<<` heredocs) through one shared stdlib Python `PreToolUse` script across all three harnesses, avoiding unnecessary per-harness special-casing (such as modifying `~/.zcode/agents/*.md` separately).

---

## 2. Goals, Non-Goals, Anti-Goals

### Goals
1. **Slim shared `base.md` without losing lightweight/standard equivalence**: Compress `prompts/agents-md/base.md` (and lightly tighten existing `targets/<target>/` fragments in place without adding new target-specific slots or files) so rendered `AGENTS.md` drops cleanly below `12,000` bytes (`antigravity` & `dsh` ≤ `10,500` B; `zcode` including its private desensitization fragment ≤ `13,000` B) while keeping triage checklists (1–7 / ①–④), TDD/red-green, standard `systematic-debugging`, verification 4 hard rules, commit-on-green, and main-agent-only commit/cleanup rules intact.
2. **One pure-GCD on-demand skill (`skills/workflow-governance/`)**: Store the shared heavy governance manual directly in `SKILL.md` (kept concise and readable without unnecessary sub-file sprawl or harness-specific reference files), registered as the 7th plugin/skill in `personal-agent-extensions`.
3. **One shared `PreToolUse` guardrail script (`scripts/pretool_guardrail.py`)**: Handle Antigravity (`toolCall`) and ZCode/DSH (`tool_name` + `tool_input`) via a minimal 2-branch I/O adapter and a single shared Tier-1 `deny` rule engine (`pip` mutations, `git add -A`/`--all`, POSIX `<<` heredocs; allowing PowerShell `@'...'@`/`@"..."@`, `<<<`, and read-only `pip list`/`show`/`--version`/`check`). Leave destructive git cleanup (`git clean`, `git restore`, `git checkout --`, `git reset --hard`) in `AGENTS.md` prose so DSH `defaultPreset: danger-full-access` (`approval: never`) never auto-rejects `ask`.
4. **Minimal thin harness wiring**: Mount the exact same guardrail script using only the manifest shape each runtime requires:
   - Antigravity: `skills/workflow-governance/hooks.json` (plugin root) + `sync_agents_md.py --write --target antigravity`
   - ZCode 3.18.2: `skills/workflow-governance/hooks/hooks.json` (installed via `workflow-governance@personal-agent-extensions`) + `sync_agents_md.py --write --target zcode`
   - DSH (`desktop` & `web`): `@deepseek-ai/dsh-hooks-claude-code` in `cordis.patch.yml` pointing to `skills/workflow-governance/hooks/hooks.json` + `sync_agents_md.py --write --target dsh`

### Non-Goals
- Adding single-harness specialization files inside `skills/workflow-governance/` (e.g., no `antigravity-swarm.md` or `zcode-subagents.md`).
- Editing `~/.zcode/agents/*.md` (`injectAgentsMd` stays as-is; all subagents benefit uniformly from the slimmed `AGENTS.md`).
- Changing `scripts/sync_agents_md.py` slot schema or adding new `TARGET_VARS` keys.
- Changing DSH `defaultPreset: danger-full-access` or blocking `git commit`, `git push`, `git clean`/`restore`/`checkout --`/`reset --hard`, or PowerShell here-strings in `PreToolUse`.

### Anti-Goals
- **Breaking lightweight/standard equivalence**: Never offload triage gates, TDD/red-green, standard `systematic-debugging`, verification hard rules, or commit-on-green from resident `AGENTS.md`.
- **Violating pure-marketplace invariants**: Never add root `.codex-plugin/plugin.json` or `package.json` `skills` field in `personal-agent-extensions`.

---

## 3. Detailed Design

### 3.1 Resident `AGENTS.md` (`prompts/agents-md/base.md` & existing `targets/*`)

1. **`base.md` (Shared GCD Kernel)**:
   - **基础环境**: Win11, 简体中文, Python 走 `uv`（`uv run` / `uv add`；`pip` 变更、heredoc、`git add -A` 由 `PreToolUse` Hook 兜底拦截）。
   - **本节与技能的关系 + `{{SLOT:skill-loading}}`**: Keep priority (`项目 {{PROJECT_RULE_FILES}} > 本文件 > 技能正文`), the 3 Superpowers overrides, and target-specific skill-loading slot intact (tightened wording).
   - **定级规则**: Preserve exact trigger (before first filesystem change, scratch exempt), output format (`【定级：轻量/标准/深度】` + compressed line + per-task `沿用`), 7-item depth exclusion checklist + ≥10 files / ≥3 top-level dirs range action, 4-item lightweight admission checklist, and the **2 concise calibration examples** (new API + 2 call sites with default trade-offs → 标准; 14 same-layer token renames → 标准 + range list).
   - **三档执行矩阵（合并精简原「产物落盘」+「流程」）**:
     - **轻量**: 直接实现，不写计划/不派子代理/不独立审查；最小充分验证 + 回归红绿。
     - **标准**: 给 3～6 步简短方案后直接执行（仅实质取舍才停）；遇 bug/测试失败先按 `systematic-debugging` 查根因；跑针对性测试并查影响面。
     - **深度**: **先加载 `workflow-governance`**（裸名，三端通用），再按 `{{SP_PREFIX}}brainstorming` → spec 确认（停等回复）→ `{{SP_PREFIX}}writing-plans`（停等执行方式）→ `{{SP_PREFIX}}subagent-driven-development`/`{{SP_PREFIX}}executing-plans` → `{{SP_PREFIX}}finishing-a-development-branch` 执行。
   - **通用规则（精简保留核心）**: 简短指令授权边界、明确实施指令不回头探索、TDD 铁律（含轻量例外与回归红绿）、`{{SLOT:subagent-parallel}}`、Worktree 隔离触发（`.worktrees/` 偏好 + 主工作树显式 `git add <files>...` 复核）、验证通过即提交与探索期收敛、**主 Agent 独占 commit 与清扫/回滚命令（`git clean`/`git restore`/`git checkout --`/`git reset --hard` 执行前须列文件确认，子代理严禁执行）**、升/降级棘轮。
   - **验证与审查**: 4 hard rules（当前状态证据、证据跨阶段存续、独立查子代理 diff、回归测试红绿）+ 迭代/提交/全量三层门禁与重型验证串行（发布层/新增门禁三要素/独立审查细则移至 `workflow-governance`）。

2. **Existing `targets/<target>/` Fragments (Minimal Necessary Specialization Only)**:
   - Keep existing slot structure unchanged (`sync_agents_md.py` requires zero schema changes):
     - `targets/antigravity/subagent-policy.md`: Keep concise in-place (the 24-line file is already compact; tighten phrasing slightly if helpful without spinning off extra reference files).
     - `targets/zcode/peak-hours.md`, `prelude-public.md`, `skill-loading.md`, `subagent-parallel.md`, and out-of-repo `.local/agents-md/zcode-crypto-desensitize.md`: Keep as ZCode's necessary special fragments.
     - `targets/dsh/skill-loading.md`, `subagent-parallel.md`: Keep as DSH's necessary special fragments.

3. **Contract & Budget Tests (`tests/test_sync_agents_md.py`)**:
   - Preserve all existing assertions in `test_render_all_targets_no_unresolved_tokens_and_lf_normalized`.
   - Add byte-size ceiling assertions under live `LOCAL_DIR`: `antigravity` ≤ `10500` B, `dsh` ≤ `10000` B, `zcode` ≤ `13000` B, plus assert `workflow-governance` appears bare (never `superpowers:workflow-governance`) across all three targets.

---

### 3.2 Pure-GCD Skill & Plugin (`skills/workflow-governance/`)

Minimal flat layout inside `personal-agent-extensions`:
```text
skills/workflow-governance/
├── .antigravity-plugin/
│   └── plugin.json              # name, displayName: "Workflow Governance", version: "0.1.0", description, category
├── .zcode-plugin/
│   └── plugin.json              # name, version: "0.1.0", description, skills: ["./"]
├── hooks.json                   # Antigravity plugin-root hook (run_command -> ./scripts/pretool_guardrail.py)
├── hooks/
│   └── hooks.json               # ZCode & DSH hook (Bash|bash|pwsh -> "${CLAUDE_PLUGIN_ROOT}/scripts/pretool_guardrail.py")
├── scripts/
│   └── pretool_guardrail.py     # Shared PreToolUse guardrail (stdlib Python 3)
├── tests/
│   └── test_pretool_guardrail.py
└── SKILL.md                     # Concise deep-pipeline / worktree / verification-release / review manual
```

- `SKILL.md`:
  - Single-line scalar `name: workflow-governance` and `<250`-char front-loaded trigger `description` (satisfying both ZCode 250-char truncation and `validate-skills.mjs` single-line scalar frontmatter).
  - One opening note: Superpowers skills are invoked bare on Antigravity/DSH and with `superpowers:` prefix on ZCode.
  - Contains all offloaded cross-harness rules verbatim in structure: Depth 5-step execution + spec/plan/SDD fallback paths (`docs/superpowers/specs/`, `docs/superpowers/plans/`, `.superpowers/sdd/<plan-basename>/`) + 留痕 fields; Worktree Step 0, fallback exit conditions & `workspace: 主工作树 + 理由`; checkpoint WIP commit rule; release-layer & new-gate 3-part declaration; `requesting-code-review` / `receiving-code-review` rules.
- Registry & baseline updates:
  - Update `skills.json`, `.claude-plugin/marketplace.json`, and `skills/agent-extensions-upgrade/SKILL.md` (baseline `6` → `7`).
  - Run `npm test` (`node scripts/validate-skills.mjs`).

---

### 3.3 Shared `PreToolUse` Guardrail (`scripts/pretool_guardrail.py`)

- **Input detection**:
  - `"toolCall"` in payload (Antigravity): inspect only when `toolCall.name == "run_command"`, reading `toolCall.args.CommandLine`; non-matching tools or malformed JSON return `{}` with `exit 0`.
  - `"tool_name"` in payload (ZCode / DSH): inspect only when `tool_name in ("Bash", "bash", "pwsh")`, reading `tool_input.command`; non-matching tools or malformed JSON emit empty stdout with `exit 0`.
- **Segment & token-aware matching (Tier-1 hard `deny` only)**:
  1. **POSIX Heredoc**: unquoted `<<` redirection outside quotes (excluding `<<<` here-strings and PowerShell `@'...'@` / `@"..."@` here-strings).
  2. **`pip` mutations**: command-position `pip` / `pip3` / `pip.exe` / `pip3.exe`, or `python` / `python3` / `py` with `-m pip`, for mutating/non-inspection subcommands (`install`, `uninstall`, `download`, `wheel`, `freeze`, or bare invocation without `--version`/`-V`/`list`/`show`/`check`/`help`).
  3. **Broad `git add`**: command-position `git add` carrying `-A` or `--all` (quoted strings such as `git commit -m "ban git add -A"` are ignored).
- **Output mapping**:
  - Allow: Antigravity `{}` (`exit 0`); ZCode/DSH empty stdout (`exit 0`).
  - Deny: Antigravity `{"decision": "deny", "reason": "..."}` (`exit 0`); ZCode/DSH `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "..."}}` (`exit 0`).

---

### 3.4 Minimal Harness Wiring

1. **Antigravity**: `skills/workflow-governance/hooks.json` (`"matcher": "run_command"`, `"command": "uv run --no-project python ./scripts/pretool_guardrail.py"`) + `sync_agents_md.py --write --target antigravity`.
2. **ZCode 3.18.2**: `zcode.cmd plugins marketplace update personal-agent-extensions` + `zcode.cmd plugins install workflow-governance@personal-agent-extensions` (auto-enables `hooks/hooks.json` with `"matcher": "Bash|bash|pwsh"` and `"command": "uv run --no-project python \"${CLAUDE_PLUGIN_ROOT}/scripts/pretool_guardrail.py\""`) + `sync_agents_md.py --write --target zcode`.
3. **DSH (`desktop` & `web`)**: insert `@deepseek-ai/dsh-hooks-claude-code` in both `cordis.patch.yml` files pointing `configPath` to `skills/workflow-governance/hooks/hooks.json` and `pluginRoot` to `skills/workflow-governance` + `sync_agents_md.py --write --target dsh`.

---

## 4. Verification Plan

1. `uv run --no-project python -m unittest tests.test_sync_agents_md tests.test_pretool_guardrail -v`
2. `npm test` (`node scripts/validate-skills.mjs`) — 7 skills / 7 marketplace entries pass.
3. `uv run --no-project python scripts/sync_agents_md.py` — exits `0` across all 3 targets.
4. Live harness checks: Antigravity plugin discovery check, `zcode.cmd plugins list` + hook smoke verification, DSH YAML validation + `PreToolUse` payload smoke check for `bash`/`pwsh`.
