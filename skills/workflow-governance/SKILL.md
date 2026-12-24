---
name: workflow-governance
description: Use before 深度流程 pipeline tasks (深度任务开工前), on worktree isolation or 主工作树降级, at 发布层门禁, when adding a new gate, or before 独立代码审查. Covers the 5-step pipeline, 留痕, and the Tier-1 command guardrail.
---

# workflow-governance 深度流程治理与命令护栏

> 下文引用的 Superpowers 技能在 Antigravity / DSH 用裸名调用，ZCode 侧加 `superpowers:` 前缀；本文与全部注册表一律用裸名。

本技能收拢深度流程治理规则（深度管线、产物目录、worktree 隔离、验证门禁与独立审查）与 Tier-1 PreToolUse 命令护栏（`scripts/pretool_guardrail.py`，经本目录 `hooks.json` 与 `hooks/hooks.json` 接线，硬拦 pip 变更、`git add -A` 与未引用的 POSIX heredoc，任何故障都 fail-open）。规则优先级：项目规则文件显式要求 > 本文 > 各技能正文。

## 深度 5 步管线

深度 = 四步管线 + 收尾，每步先加载对应技能并遵循其正文：

1. `brainstorming` → 需求与设计收敛，产出 spec。前置调研只是它的输入，不能替代；深度仍须落 spec，但遵循上游尺寸分流（小改动写短设计直交，大改动写完整设计）。
2. **spec 确认**：交稿即停，等用户当次回复（「已确认」必须来自该回复，**不得自行标记**）。确认前不写计划、不动手；用户预先说明「无需确认、连续做完」才可跳过。**不派 `builder-check` 子代理**，交稿前由主模型按可读性/无猜测点视角自检一遍即可。
3. `writing-plans` → 基于确认后的 spec 产出 plan，**不凭空补 spec 里没有的需求**；按其 Self-Review 自查，再按其 Execution Handoff **停等用户当次回复**（选项为 Native 与 Subagent-driven——Native 即 inline，路由 `executing-plans`；**深度任务默认推荐 Native**，仅任务多到必然触发上下文压缩或高危并发/安全改造时推荐 Subagent-driven，不指定时按推荐执行）。
   - **网页端完稿交接（仅无执行环境的网页端触发，不影响本地 harness 出 Spec/Plan）**：在网页端完成 Plan 并经用户确认后，按以下通用模板填好真实路径原样输出，供用户粘贴至任意本地 harness（Antigravity / DSH / ZCode）直接从第 4 步开干：`深度任务，Spec 与 Plan 已在网页端完成并经我确认，跳过 Step 1–3，直接按本端 workflow-governance 进入 Step 4 执行：Spec=<docs/superpowers/specs/...md>；Plan=<docs/superpowers/plans/...md>；执行方式=<Native（executing-plans，ZCode 侧加 superpowers: 前缀）| Subagent-driven（subagent-driven-development，ZCode 侧加 superpowers: 前缀）>；要求=先按 Step 0 建 .worktrees/ 隔离工作树（若 Spec/Plan 尚在主工作树未提交，建树后先将其挪入新工作树并随分支提交，不污染主分支；或按降级规则留主树并写留痕），逐任务 TDD 红→绿并绿即提交；全部 Task 跑绿后按本端规则进入整分支终审（若本端默认外置网页，落盘终审包并输出 @Gembridge 触发词后立即停等，严禁直接进收尾；本地终审则审修完再进 finishing-a-development-branch 收尾并写齐留痕）。`
4. 执行：按第 3 步选定加载 `executing-plans` 或 `subagent-driven-development`，其 Setup、任务循环、Finish 按技能正文，**Final Review 强制按本技能「独立代码审查」路由**（启用外置网页终审时，显式覆盖 `executing-plans` / `subagent-driven-development` 的“禁止停等”与“派本地终审”条款）。
5. 收尾：加载 `finishing-a-development-branch`，按其菜单等用户选择后再合并 / 建 PR / 保留。走降级出口、直接在主工作树提交时，本步退化为「按其 Step 1 验证 + 提交确认」。

**留痕**：spec 与 plan 的实际路径、本批次 workspace（主工作树或 worktree 路径）、第 4 步若 inline 的理由，必须写进批次记录（提交信息、SDD 台账或收尾说明）；查不到即视为该环节未执行。

## 产物目录与优先级

**产物是否存在由本节决定；目录以技能正文为准，下表是技能未加载时的兜底；命名与模板归技能。**

- spec → `docs/superpowers/specs/`（`brainstorming`）
- plan → `docs/superpowers/plans/`（`writing-plans`）
- 运行工件（progress / task-N-brief / task-N-report / review-*.diff）→ `.superpowers/sdd/<plan-basename>/`（`subagent-driven-development` 的 `scripts/sdd-workspace`；同名 plan 撞 basename 时另立目录并记录 owning plan；根级 `.superpowers/sdd/progress.md` 已弃用）
- 优先级：项目规则文件**显式写明**的路径 > 技能正文 > 上表；目录里存在同类文件**不构成规定**；不确定落点时按上述顺序先读再定，不得只探测 `.superpowers/` 就推断惯例。

## Worktree 隔离与提交纪律

- **Step 0**：建隔离工作树前先按 `using-git-worktrees` 判断是否已在隔离工作树内；再按其目录选择与 `git check-ignore` 校验建树，建后跑一次基线。**位置偏好项目根 `.worktrees/`，不再询问同意。**
- **降级出口**：安装依赖与跑基线的成本明显高于隔离收益时可留在主工作树；但同一工作树有另一会话的在途改动、**且文件集可能重叠**时**不得**降级。降级必须把 `workspace: 主工作树 + 理由` 写进批次记录。
- **留在主工作树时**：提交一律用显式路径 `git add <files>...`（`git add -A` / `--all` 由护栏硬拦）；提交前复核 `git status --short` 的未跟踪清单无越界，**并再查一次有无他人新落的文件——有则重跑**。清扫类命令（`git restore` / `git checkout --` / `git clean` 等）只由主 agent 本人执行，执行前列出将被回滚或删除的文件，逐一确认属于本任务且非他人在途，禁止整树清扫；subagent 一律不授予清扫类命令。
- **检查点 WIP 提交**只在三个时刻落：即将执行清扫类命令、即将切换分支或工作树、回合结束时工作树要留给他人或跨会话；允许门禁未绿但须标 WIP，**推送或建 PR 前必须折叠或修正，不得留在分支末端**。

## 验证门禁与独立代码审查

- **发布层门禁**：按发布通道自身门禁执行；CI 已承担同一目的的全量时本地不重复——省略即承诺等 CI 绿后再发布；CI 上结构性缺席的门禁不在此承诺内，发布前须本地补跑；项目另有约定的从其约定。
- **新增门禁须声明三件事**：保护的行为、适用范围、运行时机；既有检查能覆盖同一目的时复用，不新增第二道。
- **独立代码审查**：Native（`executing-plans`）仅在全部分支任务完成后做 1 次整分支终审（Critical/Important 一波修完并跑红→绿验证，不派二次复审）；仅选 SDD 时才按任务派发。Minor 默认记入 `Deferred minors` 不自动修复；若用户事后点名顺手修少数 Minor，按轻量验证，不另派独立审稿。收到意见按 `receiving-code-review` 响应（禁止「你说得对」这类话术，该反驳就带技术理由反驳）。
  - **整分支终审（Whole-Branch Review）外置网页协议（硬停等门禁）**：走本地还是外置网页以当前 harness 全局规则或用户当次指令为准（未声明时默认本地；**仅当用户显式说出「本地终审」或「本地做完含终审」时才改走本地**）。启用外置网页终审时，全部 Task 完成且验证全绿后，**严禁**派本地终审子代理（更不得因 429 升舱旗舰模型本地终审），也不得跳过终审直接进 Finish / `finishing-a-development-branch`；必须落盘终审包到当前工作树的 `.superpowers/sdd/<plan-basename>/final-review-packet.md`（含 worktree 绝对路径、分支名、`BASE_SHA..HEAD`、Spec/Plan 路径、`git diff --stat` 与 Rulings）及 `final-review.diff`，原样输出一行填好路径的固定触发词并**立即停等**：`/local-dev-rules @Gembridge 按 @skill:requesting-code-review/SKILL.md 读取 <final-review-packet.md 绝对路径> 与同目录 final-review.diff，必要时顺着调用方读真实源码，按 Critical/Important/Minor 输出整分支终审报告并直接写入同目录 final-review-report.md，最后在回复末尾按 @skill:workflow-governance/SKILL.md 输出供我贴回本地的闭环指令。`；若当前会话带有 `/goal`，落盘终审包并输出该触发词即视为本阶段目标达成，须附 `<!-- GOAL_COMPLETE -->` 干净结束本轮交接给用户，不得让 `/goal` 强行续跑进入本地终审。用户回复「审完了」后，读取同目录 `final-review-report.md`，按 `receiving-code-review` 逐条技术核实（禁止盲从），Critical/Important 一波修完跑红→绿验证不派复审，Minor 记入 `Deferred minors`，随后进入 Finish 与 `finishing-a-development-branch`。
    - **网页端终审完稿交接**：网页端将报告写入 `final-review-report.md` 后，须在回复末尾原样输出以下填好真实绝对路径的「本地闭环指令」代码块供用户直接复制贴回本地 harness：
      - 有 Critical/Important 时：`审完了，网页整分支终审报告已落盘：<final-review-report.md 绝对路径>。请读取该报告，按 receiving-code-review 逐条技术核实：成立的 Critical/Important 按 TDD（先红后绿）一波修完并跑全量验证，Minor 记入 Deferred minors（不派二次复审），最后进入 finishing-a-development-branch 给我收尾选项。`
      - 无 Critical/Important 时：`审完了，网页整分支终审报告已落盘：<final-review-report.md 绝对路径>（无 Critical/Important）。请读取核实，将 Minor 记入 Deferred minors 后直接进入 finishing-a-development-branch 给我收尾选项。`
  - **SDD 单任务审查（Task Reviewer）不外置**：固定由当前 harness 本地子代理闭环执行（模型/类型按本端全局规则选型），以保持 SDD 连续不断流；仅在本地额度告急时由用户决定手工转网页。
