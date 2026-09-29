# local-tools

个人自建技能（DSH 通过 `~/.dsh/profiles/web/cordis.patch.yml` 的
`customSkillDirs` 挂载本仓的 `skills/` 目录）。

与 `obsidian-agent-skills`（Obsidian 项目记忆/ADR 专用）分开：本仓收的是
"读某个本地工具/客户端的落盘数据"这一类自建工具技能。

## 技能

| 技能 | 作用 |
|---|---|
| `zcode-session` | 只读读取 ZCode 的会话库（`~/.zcode/cli/db/db.sqlite`）：列会话、搜正文、渲染逐字record、导出 |

## 约定

- 每个技能是 `skills/<name>/`，含 `SKILL.md`（frontmatter: `name` + `description`）。
- 随技能带的脚本只用标准库；运行方式 `uv run --no-project python <script>`。
- 契约测试与技能同目录：`skills/<name>/tests/`，跑法
  `uv run --no-project python -m unittest discover -s tests`（cwd 为该技能目录）。
- 只读工具必须显式只读打开（SQLite 用 `?mode=ro` URI），并有测试钉住"不修改目标文件"。

## 新增技能检查单

1. 先写失败测试，再写实现（`writing-skills` 的 Iron Law）。
2. 对**真实**目标数据做一次 live 冒烟，确认合成 fixture 与真值一致。
3. 提交后按需重启 DSH web 让 `customSkillDirs` 生效。
