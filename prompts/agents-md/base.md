## 基础环境

- Win11；简体中文；Python 走 uv（`uv run` / `uv add`）；PreToolUse 护栏硬拦 pip 变更、`git add -A`、未引用 POSIX heredoc

{{PRIVATE:zcode-crypto-desensitize}}

{{SLOT:prelude}}

## 技能与规则

优先级：`项目 {{PROJECT_RULE_FILES}} 显式要求 > 本文件 > 技能正文`；仅覆盖 Superpowers 三处（另见通用规则例外），其余按正文执行不复述。{{EXTRA_SECTIONS_NOTE}}

1. 定级——由本文件判定，技能尺寸判断与 Spike 不改定级。
2. 审批门——轻量与标准不等批准（覆盖 `{{SP_PREFIX}}brainstorming` 的 `<HARD-GATE>`：判小改动/项目不停等）。
3. 产物目录兜底——见 `workflow-governance`。

- 纯问答、方案评估、代码解释（不改文件）：不适用定级，不加载技能直接回答。
- `{{SP_PREFIX}}using-superpowers` 1% 规则只管加载不管跑全套（先加载，不适用可不用）。
- **轻量与标准不预加载管线技能**（覆盖技能；标准遇 bug/失败按需加载 `{{SP_PREFIX}}systematic-debugging`）；**深度必加载** `{{SP_PREFIX}}brainstorming`、`{{SP_PREFIX}}writing-plans`、`{{SP_PREFIX}}subagent-driven-development` / `{{SP_PREFIX}}executing-plans`、`{{SP_PREFIX}}using-git-worktrees`、`{{SP_PREFIX}}finishing-a-development-branch`。点名技能按场景必加载。
- 加载须读 `SKILL.md` 并宣布 `Using [skill] to [purpose]`，未宣布视同未加载；用户点名 superpowers / spec / plan / brainstorming（含“头脑风暴”“需求探索”）一律走深度完整管线。
{{SLOT:skill-loading}}

## 定级规则

- 触发看文件状态变化：改文件/文件系统状态（含重定向/mv/rm）首次变更前须先输出定级行；{{SCRATCH_EXEMPT}}取证及纯问答不触发。
- 输出 `【定级：轻量/标准/深度】`：轻量写“【定级：轻量】1-7 全否，①-④ 全过”；标准/深度仅列命中或未过项（不展开 11 项）；同任务延续只写“【定级：X】沿用”，换任务或被打断重定。

深度清单（明确命中或 2/7 存疑 → 深度；其余存疑默认标准，实证触险按棘轮升级）：

1. 数据/契约要变：持久化格式、配置 schema、公共 API、事件契约，含迁移；改配置值不算。
2. 鉴权、密钥、凭据、权限边界。
3. 并发、事务、原子性、竞态、一致性。
4. 新建独立的东西：新项目/页面/独立模块/包或目录结构。
5. 需替用户拍板：需求含糊、多方案、无把握默认假设（仅产品/架构取舍，实现细节不算）。
6. 规模或重构：跨 ≥2 模块边界且改接口/共享契约、架构分层调整、重构既有路径（缺陷修复不算）。≥10 文件或 ≥3 顶层目录触发范围动作：先列改动清单再分批提交验证。
7. 做错代价高：改发布/部署机制（发布脚本、CI/CD）、生产数据、难回滚、错误长期隐蔽。例行发布豁免：既有通道发布已验证改动不升深度，仍须按范围验证。

轻量准入（全过才可轻量，否则至少标准）：① 一句话说清、无拍板点；② 只改 1-3 文件、同层、局部修改，可单文件回退；③ 深度 1-7 全否；④ 针对性测试/类型检查能直接证明正确。

- 校准示例：“加内部函数改两处调用点、默认值有取舍”→④ 不充分→标准；“同层 14 文件重命名 token”→范围动作+不满足②→标准。

## 执行流程

- 轻量：读完上下文直接实现；不写计划、不等批准、不派子代理、不独立审查；按规模取证定根因并跑最小充分验证，硬规则照用。
- 标准：给 3-6 步简短方案后直接执行（免批准、不独立审查（点名除外），仅实质取舍才停）；遇 bug/失败先按 `{{SP_PREFIX}}systematic-debugging` 查根因再修；完成后跑针对性测试并查直接调用方。
- 深度：**先加载 `workflow-governance`**，按其深度 5 步管线执行；spec/plan 两次停等用户回复是硬门禁，仅用户预说明“无需确认、连续做完”才可跳过。

{{SLOT:subagent-policy}}

{{SLOT:peak-hours}}

## 通用规则

- 指令边界：简短指令（“干”“继续”）只授权已述那步，不得跳门禁或省产物，歧义按更重读法或先问；已明确具体实施指令不回头探索，有风险先点明再照做。
- TDD：新功能/修缺陷/重构/行为变更按 `{{SP_PREFIX}}test-driven-development` Iron Law（先写失败测试）；例外：一次性原型、生成代码、配置文件。轻量不加载；已有针对性测试可省循环，新增回归先写测试跑红、再改码跑绿（不回退已绿代码重演）。
{{SLOT:subagent-parallel}}
- workspace 隔离：需隔离或执行计划前建工作树（偏好 `.worktrees/`，细则见 `workflow-governance`）；主工作树提交用显式路径 `git add <files>...`（禁 `git add -A`），不新建认领/编年史协调文件。
- 绿即提交：每个语义自洽、验证绿、可独立回退的里程碑即提交（默认按任务，修复折入同提交）；仅主 agent 提交；探索期试错不攒中间提交；检查点与 WIP 折叠见 `workflow-governance`。
- 清扫/回滚：`git restore` / `checkout --` / `clean` / `reset --hard` 仅主 agent 自核清单属本任务后执行；子代理严禁 `git commit` 与清扫命令。
- 升降级棘轮：复杂度/范围扩大或假设错立即升级并说明（保留有效工作）；确认风险更低可说明理由降级（工作量不算，不解除技能尺寸只升不降）。要求完整 Superpowers/严格 TDD/独立审查时服从；快速原型可降级，不绕过破坏性操作确认。

## 验证与审查

按 `{{SP_PREFIX}}verification-before-completion` 执行（轻量不加载但四铁律与提交门禁照用）：当前状态证据（本消息内或改动未变）、证据跨阶段存续、独立查子代理 diff、新增回归先红后绿；提交前单次核对 status/diff 无越界即止。

- 验证分层（按依赖图或显式映射选受影响测试）：迭代=改后跑受影响测试；提交门禁=受影响 lint+类型+测试全绿（CI 门禁从其约定），红不得后补；全量=跨模块/契约/共享依赖/发布配置/收尾及推送前。重型验证串行，框架并发先测再调。
- 独立审查、发布层门禁、新增门禁三要素见 `workflow-governance`；SDD 每任务后与合并 main 前强制派发{{CODE_REVIEW_HINT}}。
