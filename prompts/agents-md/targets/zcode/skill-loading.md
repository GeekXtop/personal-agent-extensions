## 技能加载

本节技能名按 `superpowers:<name>` 调用。`superpowers:using-superpowers` 的 1% 规则**只管加载、不管跑完整套**（覆盖技能）：先加载，判定不适用可不用；其「宣布 + 建 todo」也属加载协议，本节照用。

- 纯问答、方案评估、代码解释（不产生代码改动）：**不适用本节定级**，不加载技能，直接回答。
- **轻量流程不加载流程技能**（覆盖技能；管线技能即「深度流程必须加载」那组）；标准流程按 1% 规则加载相关技能。
- **深度流程必须加载**：`superpowers:brainstorming`、`superpowers:writing-plans`、`superpowers:subagent-driven-development` 或 `superpowers:executing-plans`、`superpowers:using-git-worktrees`（执行前）、`superpowers:finishing-a-development-branch`。
- 「通用规则」与「验证与审查」点名的技能同样必须加载并宣布（豁免从其规定），不得只按本节转述执行。
- 加载时宣布 `Using [skill] to [purpose]`；技能带 checklist 就为每项建 todo。**没有宣布即视为没有加载。**
- 用户点名 superpowers、spec/plan、brainstorming（含“头脑风暴”“需求探索”）= 要求深度完整管线（与定级无关）：不得以调研/直接实现替代，不得只写 plan 不写 spec。
