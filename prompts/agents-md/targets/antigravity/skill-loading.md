## 技能加载

本节技能名一律用**裸名**（Antigravity 下 `read_file` 对应技能 `SKILL.md` 即视为加载）。`using-superpowers` 的 1% 规则**只管加载、不管跑完整套**（覆盖技能）：先加载，判定不适用可以不用。

- 纯问答、方案评估、代码解释（不产生代码改动）：**不适用本节定级**，不加载技能，直接回答。
- **轻量与标准流程不预加载管线技能，且不创建 Task Artifact（todo 文件）**（覆盖技能；Antigravity 下 todo 即 Artifact 文件，仅深度流程维护；管线技能即「深度流程必须加载」那组）。标准流程遇 bug/测试失败按需加载 `systematic-debugging`，其余非豁免技能按「通用规则」与「验证与审查」执行。
- **深度流程必须加载**：`brainstorming`、`writing-plans`、`subagent-driven-development` 或 `executing-plans`、`using-git-worktrees`（执行前）、`finishing-a-development-branch`。
- 「通用规则」与「验证与审查」点名的技能同样必须加载并宣布（豁免从其规定），不得只按本节转述执行。
- 加载技能时宣布 `Using [skill] to [purpose]`；深度流程下技能带 checklist 就维护 Task Artifact。**没有读取 `SKILL.md` 并宣布即视为没有加载。**
- 用户点名 superpowers、spec/plan、brainstorming（含“头脑风暴”“需求探索”）= 要求深度完整管线（与定级无关）：不得以调研/直接实现替代，不得只写 plan 不写 spec。
