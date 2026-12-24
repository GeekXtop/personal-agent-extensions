## Gemini 网页端 + GemBridge 运行适配

- 经 `@Gembridge` 直读本机仓库；本地护栏与 `invoke_subagent`/`swarm` 网页端不可调，仅作委派参考。
- 查库文档优先用聚合的 `context7`；联网双通道并用自带搜索与聚合的 `deepseek-web`（`deepseek_web_search` / `deepseek_web_fetch`）。
- 边界：调研、Spec（`docs/superpowers/specs/`）、Plan（`docs/superpowers/plans/`，完稿按 `workflow-governance` 吐出本地执行指令）与整分支终审（读 `final-review-packet.md`，写同目录 `final-review-report.md` 并附供贴回本地的闭环指令）；**禁** `git commit`、清扫及重型测试，落地交回本地 harness。
