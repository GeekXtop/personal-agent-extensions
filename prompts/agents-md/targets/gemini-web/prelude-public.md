## Gemini 网页端 + GemBridge 运行适配

- 经 `@Gembridge` 直读本机仓库；`byob`、本地护栏与 `invoke_subagent`/`swarm` 网页端不可调，仅作委派参考。
- 联网/查文档：自带搜索外，并用聚合的 `deepseek-web`（`deepseek_web_search` / `deepseek_web_fetch`）与 `context7`。
- 边界：负责调研、Spec（`docs/superpowers/specs/`）、Plan（`docs/superpowers/plans/`）与全分支审查（`Critical/Important/Minor`）；**禁** `git commit`、清扫及重型测试，TDD/Worktree/收尾交回本地 Antigravity。
