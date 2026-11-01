# 统一 MCP（byob + context7）实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (Native，本计划推荐) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 仓库一份 `mcp.json` 事实源 + 标准库生成器，把 byob/context7 配置渲染下发到 zcode / DSH web / DSH desktop / Antigravity 四端，context7 key 移出仓库。

**Architecture:** 纯文本变换管道：canonical JSON → 占位符解析（env > `~/.agent-extensions/secrets.json`）→ 按端渲染器（zcode/antigravity 出 dict、DSH 出缩进 YAML 行块）→ 按端 applier（marker 块替换 / 受管键合并，atomic write + `.bak-mcp-sync` 备份）。无运行时组件，各 harness 仍各自起进程。

**Tech Stack:** Python 3 标准库（json/re/argparse/tempfile/os），unittest；`uv run --no-project python` 运行；无第三方依赖、无网络。

**Spec:** `docs/superpowers/specs/2026-11-02-mcp-unification-byob-context7-design.md`

## Global Constraints

- 只用标准库；运行方式 `uv run --no-project python`（仓约定）。
- 所有写出文件 LF、无 BOM、末尾换行。
- 真实 key 永不入库：`mcp.json` 只含 `${CONTEXT7_API_KEY}` 占位；secrets 在 `~/.agent-extensions/secrets.json`（仓外）。
- 提交用显式路径 `git add <files>`，不用 `git add -A`。
- managed 名单 = `mcp.json` servers 的键名；applier 只碰受管名字与 marker 区间。
- 测试夹具全部合成数据（假路径、假 key `ctx7sk-FAKE`），不依赖真实配置。

## Review Focus

1. **真实 config.json 序列化风格与夹具不一致** → `--check` diff 噪音掩盖真实变更；期望：diff 只含受管键。测试 Task 3 `test_apply_zcode_preserves_style_and_unmanaged`。
2. **DSH yml CRLF/BOM 混入** → DSH 启动解析失败；期望：输出与输入换行风格一致、无 BOM。测试 Task 4 `test_apply_dsh_lf_no_bom`。
3. **占位符未解析即落盘** → `${CONTEXT7_API_KEY}` 字面量进真实配置，server 带坏 token；期望：--write 前置硬错误且不碰文件。测试 Task 1 `test_resolve_missing_placeholder_errors` + Task 5 `test_write_blocked_by_missing_secret`。
4. **marker 块缩进漂移** → 生成行不在 insert 列表层级的 4 空格缩进上；期望：逐字节等于夹具期望行块。测试 Task 2 `test_render_dsh_entries_exact_text`。
5. **写一半崩掉留半文件** → atomic 性；期望：单文件要么旧要么新（tmp + os.replace），备份先落。测试 Task 3 `test_atomic_write_leaves_no_partial`。

---

### Task 1: 事实源与凭据解析（mcp.json + loader/resolver）

**Files:**
- Create: `mcp.json`
- Create: `scripts/sync_mcp.py`（本任务只写 loader/resolver 与 `SyncError`）
- Create: `tests/test_sync_mcp.py`
- Modify: `.gitignore`（追加 `.agent-extensions/` 与 `secrets.json` 兜底行）

**Interfaces:**
- Produces: `SyncError(Exception)`；`load_canonical(repo: Path) -> dict`（校验 name `^[a-z0-9-]+$`、type ∈ {stdio,http}、targets ⊆ {zcode,dsh-web,dsh-desktop,antigravity}）；`load_secrets() -> dict`（`~/.agent-extensions/secrets.json`，不存在返回 `{}`）；`resolve_placeholders(obj, secrets) -> obj`（递归替换 `${NAME}`，env 同名变量优先于 secrets，未解析抛 `SyncError` 并列出全部缺失名）。

- [ ] **Step 1: 写失败测试**（夹具 canonical 放 `tmp_path`，secrets 用假字典直接传参）

```python
def test_resolve_replaces_from_env_over_file(self):
    secrets = {"CONTEXT7_API_KEY": "from-file"}
    with mock.patch.dict(os.environ, {"CONTEXT7_API_KEY": "from-env"}):
        out = resolve_placeholders({"h": "Bearer ${CONTEXT7_API_KEY}"}, secrets)
    self.assertEqual(out, {"h": "Bearer from-env"})

def test_resolve_missing_placeholder_errors(self):
    with self.assertRaisesRegex(SyncError, "CONTEXT7_API_KEY"):
        resolve_placeholders({"h": "Bearer ${CONTEXT7_API_KEY}"}, {})

def test_load_canonical_validates(self):  # 坏 name / 坏 type / 坏 targets 各抛 SyncError
```

- [ ] **Step 2: 跑测试确认失败**：`uv run --no-project python -m unittest tests.test_sync_mcp -v` → FAIL（ModuleNotFoundError / ImportError）
- [ ] **Step 3: 实现** `SyncError`、`load_canonical`、`load_secrets`、`resolve_placeholders`；`mcp.json` 按 spec §3.1 原文落盘
- [ ] **Step 4: 跑测试转绿**；`git add mcp.json scripts/sync_mcp.py tests/test_sync_mcp.py .gitignore && git commit -m "feat(mcp-sync): canonical source + placeholder resolver"`

### Task 2: 三端渲染器（纯函数，不碰文件）

**Files:**
- Modify: `scripts/sync_mcp.py`
- Modify: `tests/test_sync_mcp.py`

**Interfaces:**
- Consumes: Task 1 的 `load_canonical`/`resolve_placeholders`
- Produces: `render_zcode(canon, secrets) -> dict`（`{name: {type:"stdio",command,args,env} | {type:"http",url,headers?}}`，仅 targets 含 zcode）；`render_antigravity(canon, secrets) -> dict`（`{"mcpServers": {name: {command,args,env} | {url,headers?}}}`）；`render_dsh_entries(canon, secrets, profile: str) -> list[str]`（4 空格缩进 YAML 行，`id: mcp-<name>`，stdio→`transport: stdio`+`command/args/env`，http→`transport: streamable-http`+`url/headers`；单引号包 Windows 路径，args 用 `args: [ '...' ]` 流式）。

- [ ] **Step 1: 写失败测试**（关键三条给断言，其余一行式）

```python
def test_render_dsh_entries_exact_text(self):
    lines = render_dsh_entries(CANON, {"CONTEXT7_API_KEY": "ctx7sk-FAKE"}, "dsh-web")
    self.assertEqual("\n".join(lines[:9]).splitlines(), [
        "    - id: mcp-byob",
        "      name: '@deepseek-ai/dsh-mcp-client'",
        "      config:",
        "        transport: stdio",
        "        serverName: byob",
        "        command: 'E:\\\\dev\\\\tsx.exe'",
        "        args: [ 'E:\\\\dev\\\\byob-mcp.ts' ]",
        "        env:",
        "          BYOB_ALLOW_EVAL: '1'",
    ])

def test_render_targets_filtering(self):   # context7 targets 去掉 dsh-desktop 后，render_dsh_entries(...,"dsh-desktop") 不含 mcp-context7
def test_render_zcode_exact(self):          # byob: type/command/args/env；context7: type/url/headers 已解析
def test_render_antigravity_exact(self):    # mcpServers map；stdio 无 type 键；http 用 url+headers
```

- [ ] **Step 2: 确认失败 → Step 3: 实现 → Step 4: 转绿**
- [ ] **Step 5:** `git add scripts/sync_mcp.py tests/test_sync_mcp.py && git commit -m "feat(mcp-sync): per-target renderers"`

### Task 3: zcode / antigravity applier + atomic write

**Files:**
- Modify: `scripts/sync_mcp.py`
- Modify: `tests/test_sync_mcp.py`

**Interfaces:**
- Consumes: Task 2 renderers
- Produces: `atomic_write(path: Path, text: str) -> None`（同目录 tmp + `os.replace`；先把旧内容写 `path.with_suffix(path.suffix + ".bak-mcp-sync")`）；`apply_zcode(path, rendered: dict, write: bool) -> str`（读 JSON → `cfg["mcp"]["servers"]` 只更新/删除受管键，其余原样 → `json.dumps(indent=2, ensure_ascii=False)` + `\n`；write=False 返回变更行摘要）；`apply_antigravity(path, rendered, write: bool) -> str`（整文件即 rendered；同 atomic_write 路径）。

- [ ] **Step 1: 写失败测试**

```python
def test_apply_zcode_preserves_style_and_unmanaged(self):
    # 夹具: cfg 含顶层键 enabledPlugins、mcp.servers 含 reqable-mcp + 旧版 byob/context7
    apply_zcode(f, render_zcode(CANON, SECRETS), write=True)
    out = json.loads(f.read_text(encoding="utf-8"))
    self.assertEqual(out["enabledPlugins"], fixture["enabledPlugins"])       # 未受管原样
    self.assertEqual(out["mcp"]["servers"]["reqable-mcp"], fixture[...])      # 未受管原样
    self.assertEqual(out["mcp"]["servers"]["byob"]["command"], CANON_BYOB_CMD)

def test_apply_zcode_removal(self):          # server 移出 zcode targets → 键被删
def test_atomic_write_leaves_no_partial(self):  # mock os.replace 抛错 → 目标仍为旧内容，无 .tmp 残留
def test_backup_written(self):               # 写后存在 .bak-mcp-sync 且内容为旧值
```

- [ ] **Step 2: 确认失败 → Step 3: 实现 → Step 4: 转绿**
- [ ] **Step 5:** `git add scripts/sync_mcp.py tests/test_sync_mcp.py && git commit -m "feat(mcp-sync): zcode/antigravity appliers with atomic write + backup"`

### Task 4: DSH applier（marker 块 + 首跑清扫 + 幂等）

**Files:**
- Modify: `scripts/sync_mcp.py`
- Modify: `tests/test_sync_mcp.py`

**Interfaces:**
- Consumes: Task 2 `render_dsh_entries`
- Produces: `apply_dsh(path, entry_lines: list[str], write: bool) -> str`。算法：按行读文件（`keepends=True` 文本，LF）；定位 insert 列表区；①若 marker 对已存在→标记区间整段替换为 begin+entries+end；②否则→清扫受管条目（`id: mcp-<name>` 命中 managed 名单的条目块，含其紧邻上方的连续注释行），在首个被清扫位置插入 marker 块。非受管条目字节不动。

- [ ] **Step 1: 写失败测试**（夹具 = 合成 yml，形态镜像真实 web 文件头部：`- insert:` 下 4 空格缩进，含 mcp-context7/mcp-byob 手写条目 + 各自一行注释 + mcp-playwright + terminals）

```python
FIXTURE_WEB = "\n".join([
    "# patch header",
    "- insert:",
    "    # -- MCP 客户端 --",
    "    - id: mcp-context7",
    "      name: '@deepseek-ai/dsh-mcp-client'",
    "      config:",
    "        url: https://old.example/mcp",
    "    # -- BYOB --",
    "    - id: mcp-byob",
    "      ...手写旧行...",
    "    # -- Playwright --",
    "    - id: mcp-playwright",
    "      ...",
]) + "\n"

def test_apply_dsh_first_run_replaces_handwritten(self):
    apply_dsh(f, render_dsh_entries(CANON, SECRETS, "dsh-web"), write=True)
    text = f.read_text(encoding="utf-8")
    assert_between(text, DSH_BEGIN, DSH_END) 含 mcp-byob 且 command 为新路径
    self.assertNotIn("https://old.example", text)                 # 旧条目清除
    self.assertIn("    - id: mcp-playwright", text)               # 非受管原样

def test_apply_dsh_idempotent(self):         # write 两次，第二次 diff 为空（返回空摘要）
def test_apply_dsh_lf_no_bom(self)           # 输出无 \r、无 BOM
def test_apply_dsh_sweep_strays(self)        # marker 外残留同 id 条目也被清扫（桌面文件形态）
```

- [ ] **Step 2: 确认失败 → Step 3: 实现 → Step 4: 转绿**
- [ ] **Step 5:** `git add scripts/sync_mcp.py tests/test_sync_mcp.py && git commit -m "feat(mcp-sync): DSH marker-block applier, first-run sweep, idempotent"`

### Task 5: CLI 装配 + 文档

**Files:**
- Modify: `scripts/sync_mcp.py`（`main(argv=None) -> int`）
- Modify: `tests/test_sync_mcp.py`
- Modify: `README.md`（新增「统一 MCP」一节：用法、secrets 约定、四端落点表、已知边界——从 mcp.json 整体删除的 server 需手动清理各端）

**Interfaces:**
- Consumes: Task 3/4 全部 applier
- Produces: `python scripts/sync_mcp.py [--write] [--repo-root PATH]`；默认 `--check`（干跑）；退出码 0=无差异 1=有差异 2=错误（缺 secrets、canonical 非法、目标文件不可读）。每个目标一行摘要输出。

- [ ] **Step 1: 写失败测试**

```python
def test_check_reports_diff_exit_1(self):    # tmp 夹具 ≠ 期望渲染 → exit 1，stdout 含 "zcode" "dsh-web" "dsh-desktop" "antigravity"
def test_write_blocked_by_missing_secret(self):  # 无 env 无 secrets.json → exit 2，所有目标文件 mtime/内容不变
def test_check_then_write_converges(self):   # --write 后再 --check → exit 0
```

- [ ] **Step 2: 确认失败 → Step 3: 实现（含 README 一节）→ Step 4: 转绿 + 全套 `python -m unittest discover -s tests` 绿**
- [ ] **Step 5:** `git add scripts/sync_mcp.py tests/test_sync_mcp.py README.md && git commit -m "feat(mcp-sync): CLI check/write + docs"`

### Task 6: 真实落盘与验证（仓外操作，不产生提交）

**Files:**（全部仓外）
- `~/.agent-extensions/secrets.json`（从现有 zcode config.json 提取 key 写入；文件权限说明写入输出）
- `~/.zcode/cli/config.json`、`~/.dsh/profiles/web/cordis.patch.yml`、`~/.dsh/profiles/desktop/cordis.patch.yml`、`~/.gemini/config/mcp_config.json`

- [ ] **Step 1:** 提取 key → `~/.agent-extensions/secrets.json`：`{"CONTEXT7_API_KEY": "<现值>"}`（值取自 zcode config.json 现有 headers，提取后不在终端回显）
- [ ] **Step 2:** `--check` 四行摘要逐条人工核对：zcode 只动 byob/context7 两键；DSH 只替换两个手写条目为 marker 块；antigravity 从空文件生成 `{mcpServers}`。
- [ ] **Step 3:** `--write` → 校验：四份 `.bak-mcp-sync` 存在且为旧内容；zcode config.json `json.loads` 通过；DSH 两份 yml 中 playwright/terminals 条目与 .bak 逐字节一致；antigravity JSON 可解析。
- [ ] **Step 4:** 机器侧可验证项全过；列残余人工项：zcode 重启新会话验证 `mcp__byob__*`、DSH 重启无 duplicate loader entry、Antigravity MCP Servers UI 绿灯 + 置错验证法、UI 停用 context7 插件。
- [ ] **Step 5:** 批次记录（提交信息尾部或 README 不入库的本地备忘不需要——记录进本任务输出）：定级深度、Native inline（强耦合单脚本任务、5 个任务共享一套接口、无独立可并行单元）、workspace 降级出口（个人市场仓、直连 main 既有惯例、runtime 产物全在仓外、无他会在途改动、文件集零重叠）、派发台账（无子代理派发、无 opencode、无 general-purpose 逃逸）。

## Self-Review 记录

- Spec 覆盖：spec §3.1→Task 1，§3.2→Task 1+Task 6 Step 1，§3.3 zcode→Task 3、DSH→Task 4、antigravity→Task 3，受管删除→Task 3 `test_apply_zcode_removal` + Task 4 清扫，§4 C 案 headers→Task 2 渲染断言，验证计划 1→Task 3/4/5 测试、2→Task 6、3→`test_write_blocked_by_missing_secret`、4→.bak 机制 `test_backup_written`。无缺口。
- 类型一致性：`render_dsh_entries` 的 `entry_lines` 直通 `apply_dsh`；`SyncError` 全仓统一；applier 返回 str 摘要、`main` 汇总退出码——一致。
- 比例：计划 ≈ spec 长度，签名+断言为主，无函数体转录。
