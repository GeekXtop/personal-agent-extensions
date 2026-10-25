---
name: zcode-plugins-upgrade
description: Use when asked to upgrade or update zcode plugin marketplaces or installed plugins ("升级插件仓库/插件市场", update plugins, marketplace update), when a marketplace's upstream repo gained new commits, or when a plugin update behaves unexpectedly and the failure shape needs diagnosis. Covers the directory-sourced vs github-sourced fork, the CLI full path, and known manifest quirks. NOT for installing a brand-new plugin for the first time or authoring new skills.
---

# ZCode 插件市场与已装插件升级

## 事实背景（2026-10-23 实测，无需重新探索）

- 注册表与清单：`C:\Users\Wilbu\.zcode\cli\plugins\known_marketplaces.json`（市场列表，含 `source` 类型）、`installed_plugins.json`（已装插件，按 `marketplace` 字段归属）。
- CLI 是 npm 全局包，**不在 Git Bash 的 PATH**，一律用全路径调用：
  ```bash
  "C:\Users\Wilbu\AppData\Roaming\npm\zcode.cmd" plugins ...
  ```
- 市场源类型决定第一步（关键分叉）：
  - `source: github`（claude-plugins-official、obsidian-agent-skills、superpowers-dev 等）→ `marketplace update` 由 CLI 自行拉取，不需要手动 git。
  - `source: directory`（openai-plugins）→ 实体克隆在 `E:\Developer\01-GeekXtop\_AI\skill-repos\openai-plugins`，`C:\Users\Wilbu\.zcode\marketplaces\openai-plugins` 是指向它的 **junction**（2026-10-25 起；注册表仍指 C 盘路径，勿删 junction）→ `marketplace update` **只重读本地目录**，必须先在实体里手动 `git pull`，否则刷新的是旧内容。**该克隆同时是 dsh 的技能源**：dsh desktop/web profile 的 `customSkillDirs` LIVE 直引实体里的 `plugins/build-web-apps/skills`，pull 后 dsh watch 自动重扫，无需任何同步步骤；不要在 dsh 侧再造副本。
  - 另有 `claude-plugins-official` 的克隆在 `E:\Developer\01-GeekXtop\_AI\skill-repos\claude-plugins-official`，**只服务 dsh**（`plugins/frontend-design/skills` 与 `plugins/skill-creator/skills` 两条 LIVE 引用）；zcode 侧该市场保持 github 源自动拉取，两边互不影响。zcode 不装 frontend-design/skill-creator（曾装过又卸，cache 残属正常）。
- 目录源仓库里有两个 untracked 生成物：`.claude-plugin/marketplace.json` 与 `.zcode-plugin/marketplace.json`，是 zcode 生成并消费的市场清单。**不动、不清理、不提交**；pull 不影响它们。

## 升级流程

1. **分叉判断**：读 `known_marketplaces.json` 取该市场的 `source`。
2. **directory 源先拉仓库**：`cd <path> && git fetch origin`，用 `git log --oneline HEAD..origin/main` 和 `git diff --stat HEAD..origin/main` 看落后多少、动了哪些插件，再 `git merge --ff-only origin/main`。**ff-only 失败即停**（存在本地改动或分叉），报告用户，不要 stash 或 reset 硬来（清扫类命令只能由主 agent 执行，见用户 AGENTS.md）。
3. **刷新市场索引**：`plugins marketplace update <市场名>`，github 源从这里直接开始。
4. **逐个更新已装插件**：按 `installed_plugins.json` 过滤出该市场的插件，`plugins update <插件名>`；输出 "already up to date" 属正常结果，不是错误。
5. **验证**（见下），全部通过才算完成。

## 验证清单

- `plugins list`：相关插件为 `[enabled]`，skills 计数与插件内容匹配。
- directory 源：市场条目数与仓库实际内容核对。openai-plugins 已知基线：**清单 65 条 = 62 个 `plugins/` 本地目录 + 2 条 CrowdStrike 外部市场引用（source 为空）+ 1 条 qodo（指向不存在的 `codex-packages/qodo`，上游 2026-09-08 引入时就坏，非升级造成）**。数字对不上先查上游 diff，别误判成自己搞坏。
- git 侧：`git log -1` 到预期提交；`git status --short` 里只出现上述两个 untracked 生成目录属正常。

## 回退

升级只进不退。确需回退：directory 源 `git reset --hard <旧提交>` → `marketplace update` → 重装旧版插件；安装语法用 `plugins --help` 现场确认，不凭记忆写。回退操作记入批次记录。
