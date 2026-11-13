# Cross-Platform `AGENTS.md` Template & Sync Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a single-source-of-truth template and Python sync CLI in `personal-agent-extensions` to deterministically render and sync global `AGENTS.md` files for Antigravity, DSH, and ZCode, keeping sensitive overrides out of git.

**Architecture:** Shared core rules live in `prompts/agents-md/base.md` using `{{VAR}}`, `{{SLOT:...}}`, and `{{PRIVATE:...}}` placeholders, combined with per-target public fragments under `prompts/agents-md/targets/<target>/` and out-of-repo private fragments under `../.local/agents-md/`. A stdlib-only Python script (`scripts/sync_agents_md.py`) mirrors `scripts/sync_mcp.py` with pure renderers, strict validation, `--check` dry-run diffing, and `--write` application.

**Tech Stack:** Python 3 (stdlib only, run via `uv run --no-project python`), `unittest`.

**Spec:** `docs/superpowers/specs/2026-11-14-agents-md-sync-design.md`

## Global Constraints

- Platform: Windows 11; Python executed strictly via `uv run --no-project python` (zero third-party pip dependencies).
- Keep `prompts/agents-md/` strictly separate from `skills/` and `.claude-plugin/marketplace.json`.
- ZCode private fragment `zcode-crypto-desensitize.md` lives outside the repo at `E:\Developer\01-GeekXtop\_AI\agent-extensions\.local\agents-md\zcode-crypto-desensitize.md` and is **required** for `zcode` (exit `2` if missing/empty).
- Unresolved `{{...}}` placeholders raise `SyncError` (exit `2`) before writing any target.
- All outputs normalized to UTF-8 with LF (`\n`) line endings.
- Exit codes: `0` (in sync / written cleanly), `1` (drift detected in `--check`), `2` (config, missing fragment, or I/O error).

## Review Focus

- **CRLF in fragments**: Windows-edited markdown fragments with `\r\n` must normalize cleanly to `\n` without breaking blank-line collapsing or diff checks.
- **Empty slot blank-line collapse**: Optional slots that evaluate to `""` (e.g., DSH has no `subagent-policy` or `peak-hours`) must not leave triple+ blank lines (`\n\n\n`).
- **Private fragment isolation per target**: Missing `zcode-crypto-desensitize.md` must abort `--target zcode` (and full sync) with exit `2`, while `--target antigravity` or `--target dsh` still succeeds.
- **Unresolved placeholder guard**: Any typoed or leftover `{{...}}` token after variable/slot substitution must fail with `SyncError` (exit `2`) rather than writing broken markdown.
- **Missing target parent directory on `--write`**: Writing to a fresh `<home>/.gemini/config/AGENTS.md` when parent directories do not exist must create parents cleanly instead of raising `FileNotFoundError`.

---

### Task 1: Extract Templates & Out-of-Repo Private Fragment

**Files:**
- Create: `prompts/agents-md/base.md`
- Create: `prompts/agents-md/targets/antigravity/skill-loading.md`
- Create: `prompts/agents-md/targets/antigravity/subagent-policy.md`
- Create: `prompts/agents-md/targets/antigravity/subagent-parallel.md`
- Create: `prompts/agents-md/targets/dsh/skill-loading.md`
- Create: `prompts/agents-md/targets/dsh/subagent-parallel.md`
- Create: `prompts/agents-md/targets/zcode/prelude-public.md`
- Create: `prompts/agents-md/targets/zcode/peak-hours.md`
- Create: `prompts/agents-md/targets/zcode/skill-loading.md`
- Create: `prompts/agents-md/targets/zcode/subagent-parallel.md`
- Create (out-of-repo): `E:\Developer\01-GeekXtop\_AI\agent-extensions\.local\agents-md\zcode-crypto-desensitize.md`

**Interfaces:**
- Produces: Static template files consumed by `scripts/sync_agents_md.py`.
- Slot tokens in `base.md` (in exact order):
  - `{{PRIVATE:zcode-crypto-desensitize}}`
  - `{{SLOT:prelude}}`
  - `{{SLOT:skill-loading}}`
  - `{{SLOT:subagent-policy}}`
  - `{{SLOT:peak-hours}}`
  - `{{SLOT:subagent-parallel}}`
- Variable tokens in `base.md`: `{{SP_PREFIX}}`, `{{PROJECT_RULE_FILES}}`, `{{SCRATCH_EXEMPT}}`, `{{EXTRA_SECTIONS_NOTE}}`, `{{CODE_REVIEW_HINT}}`.

- [ ] **Step 1: Extract `zcode-crypto-desensitize.md` to `.local/agents-md/`**
  Copy lines 9–21 (`## 币圈内容降敏（仅 ZCode 会话）` section) verbatim from `C:\Users\Wilbu\.zcode\AGENTS.md` into `E:\Developer\01-GeekXtop\_AI\agent-extensions\.local\agents-md\zcode-crypto-desensitize.md`.

- [ ] **Step 2: Create per-target fragment files under `prompts/agents-md/targets/`**
  Extract each platform's unique sections verbatim from the three live `AGENTS.md` files:
  - `antigravity/`: `skill-loading.md`, `subagent-policy.md`, `subagent-parallel.md`
  - `dsh/`: `skill-loading.md`, `subagent-parallel.md`
  - `zcode/`: `prelude-public.md` (`## 联网搜索（仅 ZCode 会话）`), `peak-hours.md`, `skill-loading.md`, `subagent-parallel.md`

- [ ] **Step 3: Create `prompts/agents-md/base.md`**
  Assemble the shared sections (`## 基础环境`, `## 本节与技能的关系`, `## 定级规则（动手前必做）`, `## 产物落盘`, `## 流程`, `## 通用规则`, `## 验证与审查`) with the `{{SLOT:...}}`, `{{PRIVATE:...}}`, and `{{VAR}}` placeholders in the exact positions specified in Spec Section 4.2. Normalize `不使用 heredoc` spacing consistently.

- [ ] **Step 4: Verify no unresolved/unexpected tokens or git leakage**
  Run: `git status --short` in `personal-agent-extensions` and inspect `prompts/agents-md/` to confirm no private crypto-desensitization content exists inside the repo.

- [ ] **Step 5: Commit Task 1**
  ```bash
  git add prompts/agents-md/
  git commit -m "feat(agents-md): add shared base template and per-target fragments"
  ```

---

### Task 2: Implement `scripts/sync_agents_md.py` & Contract Tests (TDD)

**Files:**
- Create: `tests/test_sync_agents_md.py`
- Create: `scripts/sync_agents_md.py`

**Interfaces:**
- Consumes: `prompts/agents-md/` and `.local/agents-md/` from Task 1.
- Produces in `scripts/sync_agents_md.py`:
  - `class SyncError(Exception)`
  - `VALID_TARGETS = ("antigravity", "dsh", "zcode")`
  - `resolve_local_dir(repo_root: Path, local_dir: Path | None = None) -> Path`
  - `render_target(target: str, repo_root: Path, local_dir: Path) -> str`
  - `target_path(target: str, home: Path) -> Path`
  - `main(argv: list[str] | None = None) -> int`

- [ ] **Step 1: Write failing contract tests in `tests/test_sync_agents_md.py`**
  Use `unittest.TestCase` with `tempfile.TemporaryDirectory` fixtures covering:
  - `test_render_all_targets_no_unresolved_tokens_and_lf_normalized`
  - `test_empty_slots_collapse_triple_blank_lines`
  - `test_crlf_in_fragment_normalizes_to_lf`
  - `test_zcode_fails_when_private_fragment_missing_others_succeed`
  - `test_unresolved_placeholder_raises_sync_error`
  - `test_cli_check_exit_codes_and_write_creates_parents_idempotently`

- [ ] **Step 2: Run tests to verify they fail**
  Run: `uv run --no-project python -m unittest tests/test_sync_agents_md.py -v`
  Expected: FAIL (`ModuleNotFoundError: No module named 'scripts.sync_agents_md'`).

- [ ] **Step 3: Implement `scripts/sync_agents_md.py`**
  Implement pure renderers, `TARGET_SPECS` mapping (variables + slot file mapping + required private fragments), `\r\n` -> `\n` normalization, `\n{3,}` -> `\n\n` collapsing, unresolved `{{...}}` regex guard, `--check` unified diff reporting, `--write` with `parent.mkdir(parents=True, exist_ok=True)`, `--target`, `--repo-root`, `--local-dir`, `--home`, and exit codes `0` / `1` / `2`.

- [ ] **Step 4: Run contract tests to verify they pass**
  Run: `uv run --no-project python -m unittest tests/test_sync_agents_md.py -v`
  Expected: All 6 tests PASS.

- [ ] **Step 5: Commit Task 2**
  ```bash
  git add scripts/sync_agents_md.py tests/test_sync_agents_md.py
  git commit -m "feat(agents-md): add sync_agents_md renderer, CLI, and contract tests"
  ```

---

### Task 3: Live Parity Verification & Initial Sync

**Files:**
- Verify/Update (outside repo): `C:\Users\Wilbu\.gemini\config\AGENTS.md`, `C:\Users\Wilbu\.dsh\AGENTS.md`, `C:\Users\Wilbu\.zcode\AGENTS.md`

**Interfaces:**
- Consumes: `scripts/sync_agents_md.py` from Task 2.

- [ ] **Step 1: Run `--check` against live targets to inspect parity**
  Run: `uv run --no-project python scripts/sync_agents_md.py`
  Expected: Only line-1 generated banner comment (and minor whitespace normalization if any) differs; zero rule body drift. If any unintended body diff appears, fix the template/fragment in Task 1/2 before proceeding.

- [ ] **Step 2: Apply `--write` to sync all three live `AGENTS.md` files**
  Run: `uv run --no-project python scripts/sync_agents_md.py --write`
  Expected: Exit code `0`.

- [ ] **Step 3: Re-run `--check` and full repository test suite**
  Run:
  - `uv run --no-project python scripts/sync_agents_md.py` (Expected: exit `0`, all 3 targets `ok`)
  - `uv run --no-project python -m unittest discover -s tests -v` (Expected: all tests in `test_sync_mcp.py` and `test_sync_agents_md.py` PASS)
