---
name: zcode-plugins-upgrade
description: Use when asked to upgrade or update zcode plugin marketplaces or installed plugins ("升级插件仓库/插件市场", update plugins, marketplace update), when a marketplace's upstream repo gained new commits, or when a plugin update behaves unexpectedly and the failure shape needs diagnosis. Covers the directory-sourced vs github-sourced fork (three directory marketplaces now), the CLI full path, and known manifest quirks incl. the 0.17.0 root-manifest rule. NOT for installing a brand-new plugin for the first time or authoring new skills.
---

# ZCode 插件市场与已装插件升级

## 事实背景（2026-10-25 实测更新，无需重新探索）

- 注册表与清单：`C:\Users\Wilbu\.zcode\cli\plugins\known_marketplaces.json`（市场列表，含 `source` 类型）、`installed_plugins.json`（已装插件，按 `marketplace` 字段归属）。`installed_plugins.json` 里有一条 `superpowers@superpowers-dev` 悬空记录（市场已移除、cache 已失），升级排查时忽略它或建议用户清理。
- CLI 是 npm 全局包，**不在 Git Bash 的 PATH**，一律用全路径调用：
  ```bash
  "C:\Users\Wilbu\AppData\Roaming\npm\zcode.cmd" plugins ...
  ```
- `~/.zcode/skills/` 已清空（2026-10-25），所有技能走市场机制；自建技能实体在 skills-misc 仓库。
- 市场源类型决定第一步（关键分叉）：
  - `source: github`（claude-plugins-official）→ `marketplace update` 由 CLI 自行拉取，不需要手动 git。
  - `source: directory` 共五个：
    - **openai-plugins**：实体克隆 `skill-repos\openai-plugins`，注册表 path 直指该路径（2026-10-26 前曾用 C 盘 junction 过渡，已拆除重注册，`C:\Users\Wilbu\.zcode\marketplaces\openai-plugins` 不复存在）。市场清单用仓库里的生成物（`.claude-plugin/` 与 `.zcode-plugin/` 两份，untracked，add 可识别 `.claude-plugin/` 那份）。同时是 dsh 技能源（desktop/web profile `customSkillDirs` LIVE 直引 `plugins/build-web-apps/skills`，pull 后 watch 自动重扫，勿在 dsh 侧造副本）。
    - **skills-misc**：自建合集（git 仓库，remote GeekXtop/skills-misc）。zcode 装 dsh-session、opencode-free、zcode-plugins-upgrade（本技能）；dsh LIVE 直引 `skills/`（zcode-session 也由此供 dsh）。**升级=自建变更**：改 `skills/<name>` → 登记两份清单（`skills.json` + `.claude-plugin/marketplace.json` 的 plugins[]）→ `node scripts/validate-skills.mjs` → commit → `marketplace update skills-misc`（实测即刷新 cache 副本，无需 `plugins update`，后者按版本号比较、内容变了版本没动会误报 already up to date）。
    - **binance-skills-hub**：上游克隆（github.com/binance/binance-skills-hub，纯合集**无官方市场清单**）。zcode 只装 binance-agentic-wallet；dsh 不用它。市场清单是本地生成的 `marketplace.json`（**仓库根**，untracked）：21 条 = `skills/*/*/` 全部 SKILL.md 目录，**version 取自各技能 frontmatter 的真实版本**（`update-sources.py` 再生成时提取，GUI 与 `plugins update` 因此能看到真实版本变化）。升级=`git pull` → 脚本自动再生成清单 → `marketplace update` → `plugins update`。
    - **superpowers-dev**：obra/superpowers **主仓库**克隆（曾用 superpowers-marketplace 市场壳 + 本地克隆双源，2026-10-26 统一到克隆）。市场清单与插件清单**均为上游自带**（`.claude-plugin/marketplace.json`，name 恰为 superpowers-dev，随 pull 自动更新；克隆工作区零自建文件）。唯一插件 superpowers（source "./" = 整仓库，7.0.1、15 技能）；dsh LIVE 直引 `skills/`——同一实体，pull 后 `marketplace update` 两边同步。注意 `superpowers@superpowers-dev` 里的 "dev" 只是上游清单名，装的仍是主仓库 HEAD，**不是 dev 分支**（marketplace 壳里真正的 dev 分支条目已随壳拆除）。
    - **obsidian-agent-skills**（自研，仓库在 skill-repos 上级 `E:\Developer\01-GeekXtop\_AI\obsidian-agent-skills`）：曾为 github 源（zcode 吃发布态）+ dsh 直引本地的双源，2026-10-26 统一——清单 `.claude-plugin/marketplace.json` 的插件 source 已改为 `"./"`（正式提交），zcode 转 directory 源指向本地仓库，与 dsh（LIVE 直引 `skills/`）共用同一实体，**改完 commit → `marketplace update` 即生效，不用先 push**。脚本对它 `allow-ahead`：本地领先 origin 属正常开发态，警告但继续按本地刷新。
  - `claude-plugins-official` 在 skill-repos 另有克隆，**只服务 dsh**（`plugins/frontend-design/skills` 与 `plugins/skill-creator/skills` 两条 LIVE 引用）；zcode 侧该市场保持 github 源自动拉取，互不影响。zcode 不装这两个插件（曾装过又卸，cache 残属正常）。
- **0.17.0 添加市场的清单规则（实测坑）**：`marketplace add <目录>` 只认**仓库根的 marketplace.json**；放 `.zcode-plugin/` 或 `.claude-plugin/` 子目录里会报 "Marketplace manifest not found"（openai-plugins 的子目录清单能用于 update 是因为注册表已存在，add 时代不同）。`add <清单文件路径>` 可注册为 file 源，但 file 源下 `plugins[].source` 的相对路径基准是**清单所在目录**，与 directory 源（基准=仓库根）不同——新市场一律用「根级清单 + directory 源」。
- **纯合集仓库的插件还需插件级清单**：marketplace 条目指向的目录里若无 `.zcode-plugin/plugin.json` / `.claude-plugin/plugin.json` / `.codex-plugin/plugin.json` 任一，install 后 `plugins list` 报 `plugin_manifest_not_found`（openai-plugins 不报是因为上游自带 `.codex-plugin/`）。修法：在克隆里给该技能目录补最小 `.zcode-plugin/plugin.json`（`{"name": "<技能名>", "skills": ["./"]}`，untracked 生成物）。binance-agentic-wallet 已如此处理。
- **插件启用状态的权威源**是 `~/.zcode/cli/config.json` 的 `plugins.enabledPlugins`（`插件@市场: true/false`）；`plugins list` 对 skills-misc 会折叠显示成单个 `skills-misc@skills-misc [disabled]`（显示假象），以 config.json 为准。

## 升级流程

**统一入口是脚本**（2026-10-25 起，取代下列手工步骤的 1–4）：

```bash
cd "E:/Developer/01-GeekXtop/_AI/skill-repos" && uv run --no-project python update-sources.py           # 全部
uv run --no-project python update-sources.py openai-plugins binance-skills-hub                          # 指定仓库
```

脚本覆盖：四个上游克隆的 fetch + 落后统计 + **ff-only** merge（失败即停该仓库，不做任何清扫类操作）；binance-skills-hub 的清单再生成与 plugin.json 幂等补齐；三个 zcode directory 市场的 `marketplace update` 与克隆市场已装插件的 `plugins update`；skills-misc 的未提交检查 + validator。手工流程仅剩脚本失败时的分步排查：

1. **分叉判断**：读 `known_marketplaces.json` 取该市场的 `source`。
2. **directory 源先动仓库**：上游克隆（openai-plugins、binance-skills-hub）→ `cd <path> && git fetch origin`，用 `git log --oneline HEAD..origin/main` 和 `git diff --stat HEAD..origin/main` 看落后多少、动了哪些插件，再 `git merge --ff-only origin/main`。**ff-only 失败即停**（存在本地改动或分叉），报告用户，不要 stash 或 reset 硬来（清扫类命令只能由主 agent 执行，见用户 AGENTS.md）。skills-misc → 自建变更直接 commit（见上）。
3. **刷新市场索引**：`plugins marketplace update <市场名>`，github 源从这里直接开始。
4. **逐个更新已装插件**：按 `installed_plugins.json` 过滤出该市场的插件，`plugins update <插件@市场>`；输出 "already up to date" 属正常结果，不是错误。
5. **验证**（见下），全部通过才算完成。

## 验证清单

- `plugins list`：相关插件为 `[enabled]`，skills 计数与插件内容匹配。
- directory 源：市场条目数与仓库实际内容核对。已知基线：openai-plugins **65 条**（62 个 `plugins/` 本地目录 + 2 条 CrowdStrike 外部引用 + 1 条 qodo 上游即坏）；skills-misc **4 条**；binance-skills-hub **21 条**（`skills/*/*/` 全量）。数字对不上先查上游 diff，别误判成自己搞坏。
- git 侧：`git log -1` 到预期提交；`git status --short` 里 untracked 只出现已知生成物（openai-plugins 两个子目录清单、binance-skills-hub 根级 marketplace.json）属正常。

## 回退

升级只进不退。确需回退：directory 源 `git reset --hard <旧提交>` → `marketplace update` → 重装旧版插件；安装语法用 `plugins --help` 现场确认，不凭记忆写。回退操作记入批次记录。
