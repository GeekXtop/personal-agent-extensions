## 技能加载

本节提到的技能名一律用**裸名**（Antigravity 下通过 `read_file` 读取对应技能的 `SKILL.md` 即视为加载）。`using-superpowers` 的 1% 规则**只管加载、不管跑完整套**（覆盖技能）：先加载，判定不适用可以不用。

- 纯问答、方案评估、代码解释（不产生代码改动的请求）：**不适用本节定级**，不加载技能，直接回答。
- **轻量与标准流程不预加载管线技能，且不创建 Task Artifact（todo 文件）**（覆盖技能；Antigravity 下建 todo 需写 Artifact 文件，仅深度流程维护 Task Artifact；管线技能即「深度流程必须加载」那组）。标准流程遇 bug/测试失败时按需加载 `systematic-debugging`，其余非豁免技能按「通用规则」与「验证与审查」执行。
- **深度流程必须加载**：`brainstorming`（第 1 步）、`writing-plans`（第 3 步）、`subagent-driven-development` 或 `executing-plans`（第 4 步）、`using-git-worktrees`（执行前）、`finishing-a-development-branch`（收尾）。
- 「通用规则」与「验证与审查」里点名的技能在对应场景**同样必须加载并宣布**（该两节另有轻量/标准豁免的从其规定），不得只按本节转述执行。
- 深度流程或按需加载技能时宣布 `Using [skill] to [purpose]`；深度流程下技能带 checklist 就维护 Task Artifact。**没有读取 `SKILL.md` 并宣布即视为没有加载。**
- 用户指名 superpowers、spec/plan、brainstorming（含“头脑风暴”“需求探索”）时，视为要求深度流程完整管线（与定级结果无关）：不得以调研或直接实现替代，不得只写 plan 不写 spec。
