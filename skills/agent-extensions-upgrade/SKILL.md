---
name: agent-extensions-upgrade
description: Use when asked to upgrade or update the shared agent-extensions repos (formerly skill-repos), zcode plugin marketplaces, or installed plugins — from any harness (zcode or dsh; "升级插件仓库/插件市场/agent-extensions/skill-repos", update plugins, marketplace update, 同步上游), when a marketplace's upstream repo gained new commits, or when a plugin update behaves unexpectedly and the failure shape needs diagnosis. Covers the directory-sourced vs github-sourced fork, the unified update script (update-sources.py), cross-harness consumption (zcode cache refresh vs dsh live read), and known manifest quirks. NOT for installing a brand-new plugin for the first time or authoring new skills.
---

# agent-extensions 统一升级与插件市场刷新（原 skill-repos）

## 概述

本技能管辖共享实体仓 `E:/Developer/01-GeekXtop/_AI/agent-extensions`（上游克隆 + 自建市场仓，原 skill-repos）及关联跨端工具仓的升级。**跨 harness**：统一入口可从任意 harness 会话执行（纯 stdlib + git + 一次 zcode CLI 调用）：
- **dsh 侧**：`customSkillDirs` LIVE 直读实体技能目录，跑完脚本即生效、无插件缓存。
- **Antigravity 侧**：`~/.gemini/config/{plugins.json, skills.json, mcp_config.json}` LIVE 直读各实体仓库与本地 MCP 入口，拉取即生效；脚本末尾的 `== antigravity ==` 步骤负责只读核验挂载路径、本地 MCP 入口，并在 LS 在线时通过 `GetAllPlugins` 核对实时版本。
- **zcode 侧**：存在市场与插件缓存，脚本执行 `marketplace update` 与 `plugins update`（注册表排查仅适用于 zcode 侧）。

zcode 侧注册表：`~/.zcode/cli/plugins/known_marketplaces.json`（市场与 source 类型）、`installed_plugins.json`（已装插件，按 `marketplace` 归属）。CLI 是 npm 全局包，**不在 Git Bash 的 PATH**，一律全路径：`"C:\Users\Wilbu\AppData\Roaming\npm\zcode.cmd" plugins ...`。

**统一升级入口**（所有仓库与 Antigravity 核验一步到位）：

```bash
uv run --no-project python "E:/Developer/01-GeekXtop/_AI/agent-extensions/personal-agent-extensions/skills/agent-extensions-upgrade/scripts/update-sources.py"                             # 全部（含 antigravity）
uv run --no-project python "E:/Developer/01-GeekXtop/_AI/agent-extensions/personal-agent-extensions/skills/agent-extensions-upgrade/scripts/update-sources.py" openai-plugins antigravity     # 指定目标
```

脚本随本技能分发（`scripts/update-sources.py`，git 托管于 personal-agent-extensions 仓），路径锚定 `__file__`，从任意目录、任意 harness 会话执行等价。

脚本职责：按仓库各自跟踪的远端（`origin`/`upstream`）做 `git fetch` + 落后统计 + **ff-only** 快进（失败即停该仓库，绝不 stash/reset 硬来——清扫类命令只能由主 agent 执行）；binance 清单再生成与 plugin.json 幂等补齐并同步版本；各 directory/远端市场 `marketplace update` 与已装插件 `plugins update`；`obsidian-agent-skills` 与 `deepseek-web-plugin` 的 `allow-ahead`（本地领先 origin 属开发态，按本地刷新）；`byob` 有新提交时给出按需重建/重载扩展提示；`personal-agent-extensions` 的未提交提醒 + validator + 已装插件刷新；末尾依次执行 `antigravity` 只读挂载与 LS 实时核验，以及 `gembridge` 精选技能镜像刷新（检测到 `~/.local-agent-gateway/gateway.env` 时自动调用 `sync_gembridge.py --write`）。

## 市场地图（2026-10-26 布局）

| 市场 | 实体（均在 agent-extensions 下，obsidian 例外） | 市场清单 | 插件版本来源 |
|---|---|---|---|
| openai-plugins | `openai-plugins`（克隆） | 生成物 `.claude-plugin/`（untracked，add 认它） | 上游各插件自带 `.codex-plugin/plugin.json` |
| superpowers-dev | `superpowers`（obra 主仓库克隆） | **上游自带**（名恰为 superpowers-dev；装的是主仓库 HEAD，非 dev 分支） | 上游清单 |
| binance-skills-hub | `binance-skills-hub`（克隆，无官方清单） | **自建**根级 `marketplace.json`，脚本再生成：`skills/*/*/` 全量，version 取自各技能 frontmatter | 同左 |
| obsidian-agent-skills | `..\obsidian-agent-skills`（自研） | 自研 `.claude-plugin/`（source `"./"`，commit 后 `marketplace update` 即生效，无需 push） | 自研维护 |
| personal-agent-extensions | `personal-agent-extensions`（自建合集，**纯市场仓**：一技能一插件一目录，根无插件声明，每技能目录带 `.zcode-plugin/plugin.json` 与 `.antigravity-plugin/plugin.json` 含 version——2026-10-26 整改，曾两次改形：先拆 4 条遇根声明幽灵，并回单条又损粒度，最终拆根声明成纯市场仓） | 自建双清单（`skills.json` + `.claude-plugin/marketplace.json` 7 条）+ `scripts/validate-skills.mjs`（红线：禁根声明，双端清单 `version` 强制一致） | 各技能双端 plugin.json（同步 bump） |
| byob | `..\byob`（跨端 MCP 实体，跟踪 `upstream/main`） | 无（纯仓库同步；有代码/扩展变动时按需 `bun install && bun run setup` 并重载 Chrome 扩展） | 仓内 `package.json` |
| deepseek-web-plugin | `..\deepseek-web-plugin`（跨端 MCP 实体 + zcode github 源市场，`allow-ahead`） | 上游 github 清单 | 仓内 `package.json` |

- `claude-plugins-official`（github 源，CLI 自动拉）：zcode 仅装 pyright-lsp / typescript-lsp / frontend-design；dsh 与 Antigravity 用 agent-extensions 里的克隆，互不影响。
- `zcode-plugins-official`（官方 CDN，url 源）：自动。
- **dsh 侧**：desktop/web 两个 profile 的 `customSkillDirs` LIVE 直引上述实体的 skills 目录（superpowers、obsidian、shadcn-ui、supabase-agent-skills（官方仓 sparse-checkout）、cloudflare-skills、openai 的 build-web-data-visualization、personal-agent-extensions、claude 克隆两条），pull/commit 后 watch 自动重扫，**勿在 dsh 侧造副本**；改两条 profile 任一须同步另一条。
- **Antigravity 侧**：`~/.gemini/config/plugins.json`、`skills.json` 与 `mcp_config.json` LIVE 直引本地实体目录与 MCP 入口（独立插件目录 `~/.gemini/config/plugins` 为空），`update-sources.py` 的 `antigravity` 目标负责只读校验上述挂载与本地 LS 实时状态。

## 升级流程

脚本失败时的手工分步：读 `known_marketplaces.json` 取 `source` → directory 源先在实体里 `git pull`（ff-only，失败即停人工裁决；github 源跳过）→ `plugins marketplace update <市场>` → `plugins update <插件@市场>`（"already up to date" 属正常）→ 按下方基线验证。

## 0.17.0 排查事实（实测坑）

1. **清单位置**：`marketplace add <目录>` 认「仓库根或 `.claude-plugin/` 子目录」的 marketplace.json；两处皆无则报 not found。`add <清单文件>` 注册 file 源可用，但 `plugins[].source` 基准 = 清单所在目录（directory 源 = 仓库根）——新市场一律「根级清单 + directory 源」。
2. **纯合集插件还需插件级清单**：条目目录里无 `.zcode-plugin/.claude-plugin/.codex-plugin` 任一 `plugin.json`，install 后 `plugins list` 报 `plugin_manifest_not_found`。修法：给技能目录补最小 `.zcode-plugin/plugin.json`（binance 由脚本自动补），**且必须带 `version`**——GUI 详情页的版本号读的是这份插件清单，缺省显示 0.0.0（注册表与 CLI 显示正常也会中招）。
3. **插件启用状态权威源**是 `~/.zcode/cli/config.json` 的 `plugins.enabledPlugins`；GUI 与 CLI 状态分裂时以 config 为准。
4. **GUI 会把仓库根的插件声明（`.codex-plugin/plugin.json`、`package.json` 的 `skills` 字段）也渲染成市场条目**——marketplace 条目粒度若与根声明粒度不一致（如拆 4 条 vs 整仓声明），GUI 出现幽灵条目。建仓二选一：**纯市场仓**（多插件：根只放清单、不放任何插件级声明，每插件子目录自带 plugin.json，官方市场同款）或**整仓插件仓**（需给 CC/Codex 整仓安装：根声明 + 清单单条同粒度）。personal-agent-extensions、binance-skills-hub 均属前者。
5. **`marketplace update` 即刷新 cache 内容**（directory 源重读实体）；`plugins update` 按版本号比较——内容变了版本没 bump 会误报 already up to date。2026-11-10 实测变体：binance 技能目录 `.zcode-plugin/plugin.json` 只建不改，上游 frontmatter bump 后清单版本滞后，同样误报——脚本已改为幂等补齐并同步版本（伴随修复：清单不存在时 `old` 初始化为 set，原 `{}` 会在首次运行 `names - old` 处 TypeError；损坏清单按生成物重建）。

## 验证基线

- 条目数：openai-plugins **65**（62 个 `plugins/` 目录 + 2 条 CrowdStrike 外部引用 + 1 条 qodo 上游即坏）；personal-agent-extensions **7**（纯市场仓，一技能一插件：zcode-session、dsh-session、antigravity-session、opencode-free、agent-extensions-upgrade、create-readme、workflow-governance）；binance-skills-hub **21**；superpowers-dev、obsidian 各 **1**。对不上先查上游 diff，别误判成自己搞坏。
- git 侧：`git log -1` 到预期提交；untracked 只该出现已知生成物（openai 的 `.claude-plugin/`、`.zcode-plugin/`；binance 的根级 `marketplace.json` 与技能目录 `.zcode-plugin/`）。

## 回退

升级只进不退。确需回退：directory 源 `git reset --hard <旧提交>` → `marketplace update` → 重装旧版插件；安装语法现场 `plugins --help` 确认，不凭记忆写。回退操作记入批次记录。
