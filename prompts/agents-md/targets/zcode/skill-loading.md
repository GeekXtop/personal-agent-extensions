## 技能加载

本节提到的技能名一律按 `superpowers:<name>` 调用（插件命名空间）。`superpowers:using-superpowers` 的 1% 规则**只管加载、不管跑完整套**（覆盖技能）：先加载，判定不适用可以不用；其「宣布 + 建 todo」也属加载协议，本节照用。

- 纯问答、方案评估、代码解释（不产生代码改动的请求）：**不适用本节定级**，不加载技能，直接回答。
- **轻量流程不加载流程技能**（覆盖技能；管线技能即「深度流程必须加载」那组）；标准流程按 1% 规则加载相关技能。
- **深度流程必须加载**：`superpowers:brainstorming`（第 1 步）、`superpowers:writing-plans`（第 3 步）、`superpowers:subagent-driven-development` 或 `superpowers:executing-plans`（第 4 步）、`superpowers:using-git-worktrees`（执行前）、`superpowers:finishing-a-development-branch`（收尾）。
- 「通用规则」与「验证与审查」里点名的技能在对应场景**同样必须加载并宣布**（该两节另有轻量豁免的从其规定），不得只按本节转述执行。
- 加载时宣布 `Using [skill] to [purpose]`；技能带 checklist 就为每项建 todo。**没有宣布即视为没有加载。**
- 用户指名 superpowers、spec/plan、brainstorming（含“头脑风暴”“需求探索”）时，视为要求深度流程完整管线（与定级结果无关）：不得以调研或直接实现替代，不得只写 plan 不写 spec。
