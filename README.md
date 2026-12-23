# personal-agent-extensions

个人 Agent Skills **杂项合集**：放那些不值得单开一个主题仓、又不想塞进主题仓（如 [obsidian-agent-skills](https://github.com/GeekXtop/obsidian-agent-skills)）的自用小工具技能。

**没有准入测试，这是有意为之。** 代价是这类仓容易变成垃圾场，所以对策不是提高收件门槛，而是**把分组从目录里挪出去**：`skills/` 永远扁平，主题分组只写在 `.claude-plugin/marketplace.json` 的 `plugins[]` 里——随时可改、不需要挪文件、也不影响任何 harness 的扫描。

这条学自官方仓 [anthropics/skills](https://github.com/anthropics/skills)：它的 `skills/` 同样是 19 个平铺目录（pdf、docx、xlsx、canvas-design…），"文档技能 / 示例技能 / API 技能"的分组只存在于 marketplace 清单里。

## 结构

```text
personal-agent-extensions/
├── skills/<name>/          技能本体 = 独立插件：SKILL.md、scripts/、tests/、.zcode-plugin/plugin.json
├── template/SKILL.md       新技能模板
├── skills.json             机器可读清单
├── .claude-plugin/         Claude Code / zcode 市场清单（marketplace.json 是唯一分组处）
├── scripts/                校验脚本
├── LICENSE                 MIT
└── .gitattributes          * text=auto eol=lf
```

**纯市场仓**（2026-10-26 整改）：根目录只有市场清单，**不放任何插件级声明**（无 `.codex-plugin/`、`package.json` 无 `skills` 字段）——根声明会让 zcode GUI 渲染出幽灵条目，校验器已把两者设为红线。每技能一个插件条目，`source` 指向 `skills/<name>/`，插件级清单 `skills/<name>/.zcode-plugin/plugin.json`（必带 `version`，GUI 详情页读它）。

## 约定

- 技能 = `skills/<name>/SKILL.md`；`name` 必须等于目录名，且只含小写字母、数字、连字符。
- frontmatter 只用**单行标量**（`name`、`description` 各一行）；校验器不解析多行 YAML。
- **市场元数据跨市场一致**：短描述 `description` 在 skills.json、marketplace.json、`.zcode-plugin/` 与 `.antigravity-plugin/` 四处逐字一致；展示名 `displayName` 写在 marketplace.json（zcode 读 listing.displayName，缺失退化为主名）与 `.antigravity-plugin/plugin.json` 两处、逐字一致——均由校验器红线锁定。`.zcode-plugin/plugin.json` 不写 `displayName`（官方清单无此字段）。SKILL.md frontmatter 的 `description` 是触发式描述，另一风格，不参与比较。
- **目录保持扁平，禁止分层。** DSH 不递归扫描嵌套的 `**/SKILL.md`，一旦按主题分目录，DSH 侧立刻看不到技能。分组请写进 marketplace 清单。
- 脚本只用标准库，运行方式 `uv run --no-project python <script>`，不装依赖、不用全局 pip。
- 若技能读写本机既有数据（例如别的客户端/工具的会话库、缓存、配置文件），**默认只读打开**，并用测试钉住"目标文件字节与目录清单均未变化"。
- 第三方内容按 **vendor** 形态准入（2026-10-28 起）：SKILL.md 正文尽量保持上游原样（frontmatter `description` 按本仓约定改写为触发式），技能目录自带 `LICENSE.txt`（上游许可原文 + 来源注记）；第一方原创技能仍只用仓级 `LICENSE`，不放 `LICENSE.txt`。

## 版本策略

`version` 只出现在两处：`package.json`（包级，发布时 bump）与各技能目录的 `.zcode-plugin/plugin.json`（插件级，zcode GUI 详情页与安装缓存路径用它，缺省会显示 0.0.0——**必须写**）。两处同步 bump。

`.claude-plugin/` 下的清单**不写 `version`**：Claude Code 对 git 托管源在省略 version 时会退化为"安装目录的 commit SHA"，即每次提交都是新版本，省掉多文件版本同步。

## 消费口

| harness | 方式 |
|---|---|
| **DSH** | `~/.dsh/profiles/{web,desktop}/cordis.patch.yml` 的 `customSkillDirs` 指向本仓 `skills/`；`git pull` 即更新 |
| **zcode** | `plugins marketplace add <本仓路径>` → `plugins install <skill>@personal-agent-extensions`（directory 源，改后 `marketplace update` 即刷新 cache） |
| **Claude Code** | `claude plugin marketplace add GeekXtop/personal-agent-extensions` → `claude plugin install <skill>@personal-agent-extensions` |
| **Antigravity** | `~/.gemini/config/plugins.json` 挂载本仓（每个技能自带 `.antigravity-plugin/plugin.json` 独立识别为插件，或整仓声明式载入）；`git pull` 即更新 |

后两行需要本仓先推到 GitHub；目前只在本地与 DSH 侧使用。

**Codex 说明**（2026-10-26 纯市场仓整改）：原"整仓单插件"的 `.codex-plugin/` 根声明已移除（它在 zcode GUI 里渲染出幽灵条目）。Codex 消费需按纯市场仓形态重新验证——若 Codex 要求插件目录内带 `.codex-plugin/plugin.json`，给对应技能目录补一份即可，勿在仓库根加声明。

## 校验

```bash
node scripts/validate-skills.mjs     # 或 npm test
claude plugin validate --strict      # Claude Code 生态标准校验器
```

## 新增技能

1. 复制 `template/SKILL.md` 到 `skills/<name>/SKILL.md`，并加 `skills/<name>/.zcode-plugin/plugin.json`（name=目录名、version=当前包级版本、skills `["./"]`）；
2. 在 `skills.json` 与 `.claude-plugin/marketplace.json` 各加一处（`npm test` 会检查四处是否同步）；
3. 先写失败测试再写实现（[writing-skills](https://github.com/obra/superpowers) 的 Iron Law），并对**真实**目标数据跑一次 live 冒烟，确认合成 fixture 与真值一致；
4. `npm test`；提交后按需重启 DSH web 让 `customSkillDirs` 生效。

## 现有技能

| 技能 | 作用 |
|---|---|
| `antigravity-session` | 只读读取 Antigravity 会话库（`~/.gemini/antigravity/`）：列会话、按标题与内容 FTS 搜索、渲染逐字记录、导出 Markdown。 |
| `zcode-session` | 只读读取 ZCode 的会话库（`~/.zcode/cli/db/db.sqlite`）：列会话、按标题/正文搜索、渲染逐字记录、导出 Markdown。 |
| `dsh-session` | 只读读取 DSH 的会话库（`~/.dsh/sessions` 的 zstd JSONL 与 session-query.db 索引）：列会话、全文扫描搜索、渲染对话与工具调用、导出 Markdown。 |
| `opencode-free` | 通过 opencode CLI 把低风险机械任务派发给免费模型执行：派发协议、质量刻度、升档路径与台账约定。 |
| `agent-extensions-upgrade` | 升级共享 agent-extensions 仓库、插件市场与已装插件（任意 harness 侧可触发）：directory/github 源分叉、统一脚本 update-sources.py、zcode 缓存刷新与 dsh live 消费的分叉、验证清单与回退。 |
| `create-readme` | 为当前项目创建或重写 README.md（vendor 自 [github/awesome-copilot](https://github.com/github/awesome-copilot)）：参考四个优秀范例、GFM 与 GitHub admonition 语法、克制 emoji。 |

## 统一 MCP（scripts/sync_mcp.py）

把仓库根的 `mcp.json` 当作 MCP 服务器配置的**单一事实源**，一条命令渲染下发到各 harness 的原生配置，消灭「同一段配置手抄四处」的漂移。

```bash
uv run --no-project python scripts/sync_mcp.py            # --check：干跑，报差异，退出码 1=有差异 2=错误
uv run --no-project python scripts/sync_mcp.py --write    # 落盘（每份目标配置先写 .bak-mcp-sync 备份）
```

| 目标 | 落点 | 方式 |
|---|---|---|
| zcode | `~/.zcode/cli/config.json` 的 `mcp.servers` | 受管键合并，其余键原样 |
| dsh-web / dsh-desktop | `~/.dsh/profiles/{web,desktop}/cordis.patch.yml` | `# >>> mcp-sync:managed:begin/end` 标记对圈养替换；标记外的手写条目永不触碰 |
| antigravity | `~/.gemini/config/mcp_config.json` 的 `mcpServers` | 受管键合并（首跑会把现存内容并入） |
| gembridge | `~/.local-agent-gateway/mcp_hub.json` 的 `servers` | 受管键合并，保留 `cached_tools` 等运行期字段（默认 `mode: "catalog"`） |

**凭据**：`mcp.json` 只写 `${NAME}` 占位符；真实值在仓外 `~/.agent-extensions/secrets.json`（JSON object，不入库），同名环境变量优先。占位符解析不了时 `--write` 整体拒绝、不落任何文件。

**边界**：从 `mcp.json` 的 `targets` 里移除某端即从该端删除对应条目；但把 server 从 `mcp.json` 整体删除后生成器不再认识它，各端残留需手动清。DSH 标记对是生成器专属，手改会被覆盖。

设计文档：`docs/superpowers/specs/2026-11-02-mcp-unification-byob-context7-design.md`；测试：`uv run --no-project python -m unittest tests.test_sync_mcp`。

## Gemini 网页端 / GemBridge 同步

- **全局指令（`scripts/sync_agents_md.py`）**：新增 `gemini-web` target（片段位于 `prompts/agents-md/targets/gemini-web/`），渲染至 `~/.local-agent-gateway/GEMINI-GEM-INSTRUCTIONS.md`，复用 `base.md` 并剔除本地专属 `byob` / 子代理算力调度噪音。
- **技能与上下文规则（`scripts/sync_gembridge.py`）**：自动读取本仓、`superpowers` 与 `~/.gemini/config/skills.json` 的单层技能目录（排除 `cloudflare-skills`、`build-web-data-visualization` 及默认 18 个本机专属技能，支持 `--exclude-skills` 覆写），增量镜像为常规文件至 `~/.agent-extensions/gembridge-curated-skills/`（避开 GemBridge `home_dir` 控制面隔离），并将 `TASK_GATEWAY_AUTO_LOAD_CONTEXT` 与 `TASK_GATEWAY_SKILL_ROOTS` 安全合并至 `~/.local-agent-gateway/gateway.env`（原样保留 `TASK_GATEWAY_TOKEN`）。

```bash
uv run --no-project python scripts/sync_agents_md.py --write --target gemini-web
uv run --no-project python scripts/sync_gembridge.py --write
```
