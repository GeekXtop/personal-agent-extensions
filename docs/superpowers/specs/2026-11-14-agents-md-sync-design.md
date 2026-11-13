# Cross-Platform `AGENTS.md` Template & Sync Design

**Date**: 2026-11-14
**Status**: Approved (2026-11-14)
**Target Repo**: `E:\Developer\01-GeekXtop\_AI\agent-extensions\personal-agent-extensions`

---

## 1. Intent & Why

Currently, three global agent rule files are maintained by hand across three harnesses:

- `C:\Users\Wilbu\.gemini\config\AGENTS.md` (Antigravity)
- `C:\Users\Wilbu\.dsh\AGENTS.md` (DSH)
- `C:\Users\Wilbu\.zcode\AGENTS.md` (ZCode)

They share ~85% identical core workflow rules (rating, artifact placement, TDD, commit discipline, verification layers), while differing in harness-specific sections (e.g., ZCode content-safety rules, Antigravity subagent model policy) and mechanical tokens (`superpowers:` prefix vs bare skill names, `GEMINI.md` in project override lists). Manual sync already caused drift in header comments, punctuation, and small rule refinements.

We want a **single source of truth (SSOT) + deterministic renderer** in `personal-agent-extensions`—following the exact pattern established by `mcp.json` + `scripts/sync_mcp.py`—while keeping sensitive personal overrides out of the public git repository.

---

## 2. Goals, Non-Goals, Anti-Goals

### Goals
1. **Single source of truth for shared rules**: Shared sections (`基础环境`, `定级规则`, `产物落盘`, `流程`, `通用规则` core items, `验证与审查` core items) are edited in one place and rendered identically across all three targets.
2. **Platform-specific sections placed upfront (前置)**: Harness-specific high-priority rules (e.g., ZCode `币圈内容降敏` and `联网搜索`, Antigravity `子 Agent 算力分级调度`) are injected before or in dedicated slots near the front of the rendered file to preserve LLM primacy attention.
3. **Out-of-repo private overrides**: Sensitive personal sections (specifically ZCode's `币圈内容降敏`) live outside the git repo under `E:\Developer\01-GeekXtop\_AI\agent-extensions\.local\agents-md\` and are never committed to `personal-agent-extensions`.
4. **Zero-drift migration**: Initial rendered output for all three targets must match the current live `AGENTS.md` files semantically (and byte-for-byte except for the updated header comment indicating generated status and source path).
5. **Safe CLI UX**: Follow `scripts/sync_mcp.py` conventions (`--check` dry-run by default, `--write` to apply, exit codes `0` / `1` / `2`).

### Non-Goals
- Managing project-level `AGENTS.md` / `GEMINI.md` / `CLAUDE.md` files inside individual repositories.
- Converting global `AGENTS.md` into a plugin or skill distributed via `.claude-plugin/marketplace.json`.
- Auto-watching files or running background daemons.

### Anti-Goals
- **Silent omission of private sections**: Rendering ZCode without the private `币圈内容降敏` file must fail loudly (exit code `2`), never silently emit an unprotected `AGENTS.md`.
- **Duplicating full shared sections per target**: Mechanical differences (`superpowers:` prefix, `GEMINI.md` presence) must be parameterized via template variables, not by copying entire sections per platform.

---

## 3. Approaches Considered

1. **Approach A: Monorepo template directory + Python renderer (`prompts/agents-md/` + `scripts/sync_agents_md.py`) — CHOSEN**
   - *How*: Store `base.md` (with lightweight `{{VAR}}` and `{{SLOT}}` placeholders) and public per-platform fragments under `prompts/agents-md/`. Read optional/required private fragments from `../.local/agents-md/` (relative to repo parent `agent-extensions/`). Render with stdlib Python (`scripts/sync_agents_md.py`) matching `sync_mcp.py`.
   - *Trade-off*: Clean separation from `skills/`, zero external dependencies (runs with `uv run --no-project python`), easy unit testing in `tests/test_sync_agents_md.py`.
2. **Approach B: Top-level `agents-md/` directory**
   - *Trade-off*: Slightly shorter path, but mixes non-skill prompt assets directly at repo root alongside `skills/` and `mcp.json`. `prompts/agents-md/` (my call, see Section 6) groups non-skill prompt sources cleanly if more are added later.
3. **Approach C: Keep files standalone + write a diff-checker only**
   - *Trade-off*: Avoids refactoring into templates, but still forces manual 3-way editing for every shared rule update.

---

## 4. Detailed Design

### 4.1 Directory Layout

In `personal-agent-extensions`:
```text
prompts/
  agents-md/
    base.md                     # Shared core rules with {{VAR}} and {{SLOT}} placeholders
    targets/
      antigravity/
        skill-loading.md        # ## 技能加载 (bare names, no Task Artifact in light/std)
        subagent-policy.md      # ## 子 Agent 算力分级调度
        subagent-parallel.md    # - **子代理与并行**：... (for 通用规则)
      dsh/
        skill-loading.md        # ## 技能加载 (bare names, 1% rule + todo)
        subagent-parallel.md    # - **子代理与并行**：... (with maxDepth=1 child rule)
      zcode/
        prelude-public.md       # ## 联网搜索（仅 ZCode 会话） (public part)
        peak-hours.md           # ## 高峰时段
        skill-loading.md        # ## 技能加载 (superpowers: prefix)
        subagent-parallel.md    # - **子代理与并行**：... (5 roles / 10 types)
scripts/
  sync_agents_md.py             # CLI & pure renderers
tests/
  test_sync_agents_md.py        # Unit tests (no real home dir mutation)
```

Out-of-repo private directory (`E:\Developer\01-GeekXtop\_AI\agent-extensions\.local\agents-md\`):
```text
.local/
  agents-md/
    zcode-crypto-desensitize.md # ## 币圈内容降敏（仅 ZCode 会话）
```

### 4.2 Template Composition & Slot Placement

1. **Header comment**: Auto-generated banner at line 1 naming the target, source (`personal-agent-extensions/prompts/agents-md/`), and warning not to hand-edit the generated target directly.
2. **Platform-specific sections placed upfront** (preserving current live ordering and primacy):
   - **ZCode**: `## 基础环境` → `{{PRIVATE:zcode-crypto-desensitize}}` (`## 币圈内容降敏`) → `{{SLOT:prelude}}` (`## 联网搜索`) → `## 本节与技能的关系` → `{{SLOT:skill-loading}}` → `## 定级规则` → `## 产物落盘` → `## 流程` → `{{SLOT:peak-hours}}` → `## 通用规则` (with `{{SLOT:subagent-parallel}}`) → `## 验证与审查`.
   - **Antigravity**: `## 基础环境` → `## 本节与技能的关系` → `{{SLOT:skill-loading}}` → `## 定级规则` → `## 产物落盘` → `## 流程` → `{{SLOT:subagent-policy}}` → `## 通用规则` (with `{{SLOT:subagent-parallel}}`) → `## 验证与审查`.
   - **DSH**: `## 基础环境` → `## 本节与技能的关系` → `{{SLOT:skill-loading}}` → `## 定级规则` → `## 产物落盘` → `## 流程` → `## 通用规则` (with `{{SLOT:subagent-parallel}}`) → `## 验证与审查`.
   - Note: Empty slots collapse cleanly (no extra blank lines left behind).
3. **Mechanical Template Variables** in `base.md` and shared prose:
   - `{{SP_PREFIX}}`: `superpowers:` for `zcode`; `""` (empty string) for `antigravity` and `dsh`.
   - `{{PROJECT_RULE_FILES}}`: `AGENTS.md / GEMINI.md / CLAUDE.md` for `antigravity`; `AGENTS.md / CLAUDE.md` for `dsh` and `zcode`.
   - `{{SCRATCH_EXEMPT}}`: `系统临时目录、Artifact scratch 目录与项目声明的草稿目录` for `antigravity`; `系统临时目录与项目声明的草稿目录` for `dsh` and `zcode`.
   - `{{EXTRA_SECTIONS_NOTE}}`:
     - `antigravity`: `本文件另有「子 Agent 算力分级调度」一节，其口径独立于本句的三处豁免清单。`
     - `zcode`: `本文件另有「高峰时段」「币圈内容降敏」「联网搜索」三节，其口径独立于本句的三处豁免清单。`
     - `dsh`: `""`
   - `{{CODE_REVIEW_HINT}}`:
     - `antigravity`: `（模型按算力分级表选型）`
     - `zcode`: `（类型按映射表）`
     - `dsh`: `""`

### 4.3 Private Fragment Resolution & Safety

- Default private root: `repo_root.parent / ".local" / "agents-md"` (i.e. `E:\Developer\01-GeekXtop\_AI\agent-extensions\.local\agents-md\`).
- Overridable via `--local-dir PATH` CLI flag or `AGENT_EXTENSIONS_LOCAL_DIR` env var (CLI flag wins over env var; helpful for testing and custom setups).
- **Strict validation**:
  - Target `zcode` declares `zcode-crypto-desensitize.md` as **required**. If missing or empty when rendering `zcode`, `sync_agents_md.py` raises `SyncError` and exits with code `2` without touching any target file.
  - Unresolved `{{...}}` placeholders after rendering also raise `SyncError` (exit code `2`).
  - Rendering output uses `\n` normalized line endings and UTF-8 encoding.

### 4.4 CLI Contract (`scripts/sync_agents_md.py`)

Aligned with `scripts/sync_mcp.py`:
- Usage: `uv run --no-project python scripts/sync_agents_md.py [--write] [--target antigravity|dsh|zcode] [--repo-root PATH] [--local-dir PATH] [--home PATH]`
- **Default (`--check`)**: Reads rendered output and compares against target files:
  - `antigravity` → `<home>/.gemini/config/AGENTS.md`
  - `dsh` → `<home>/.dsh/AGENTS.md`
  - `zcode` → `<home>/.zcode/AGENTS.md`
  - Prints per-target status (`ok` / `diff` / `missing`) and unified diff on mismatch.
- **`--write`**: Writes only targets that differ (creates parent dir if needed).
- **Exit codes**: `0` = all selected targets in sync (or written cleanly); `1` = drift detected in `--check` mode; `2` = configuration, missing fragment, or I/O error.

### 4.5 Testing (`tests/test_sync_agents_md.py`)

- Pure renderer tests using `tmp_path` fixtures (never touching real `Path.home()`).
- Verify:
  1. All three targets render with zero unresolved `{{...}}` placeholders and clean blank-line normalization.
  2. `zcode` fails with `SyncError` (exit `2`) when `zcode-crypto-desensitize.md` is missing; `antigravity` and `dsh` still succeed if targeted individually via `--target dsh`.
  3. `--check` returns `0` when in sync, `1` when drifted, and `--write` updates drifted files to reach `0`.
  4. Migration parity test (or verification script check): rendered bodies match the current live `AGENTS.md` sections without dropping any rules.

---

## 5. Calls Made on Open Details

- **Directory name**: Chose `prompts/agents-md/` over top-level `agents-md/` so non-skill prompt assets have a dedicated namespace under repo root.
- **Required vs optional private fragment**: Made `zcode-crypto-desensitize.md` **required** for `zcode` rendering (exit `2` on missing) to prevent accidental silent removal of content-safety rules.
- **Line endings**: Normalized to LF (`\n`) on write, matching `sync_mcp.py` / cross-platform Python text writes.

---

## 6. Left to the Builder

- Exact Python helper decomposition inside `scripts/sync_agents_md.py`.
- Exact formatting of the generated line-1 HTML comment banner.
- Extracting the initial fragments verbatim from the three live `AGENTS.md` files and migrating `## 币圈内容降敏` into `.local/agents-md/zcode-crypto-desensitize.md`.
