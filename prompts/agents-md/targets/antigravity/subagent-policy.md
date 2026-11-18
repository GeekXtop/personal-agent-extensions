## 子 Agent 算力分级调度 (Subagent Model Policy)

调 `invoke_subagent` 必传 `Model` 并一句话说明选型；未定义 `TypeName` 默认 `"self"`（浏览器/生图用内置）。

- **默认主力**：纯 `Hydrogen`/`Flash` 主会话用 `Model: "inherit"`；`Orchestrator`/`Argon`/`Claude`/不确定用 `Model: "flash"`（防误烧高价池/继承复合调度）。适用：常规编码/CRUD/单测/文档/调研、`brainstorming` Builder Check、SDD Implementer（R1~R3）/ Task Reviewer。
- **轻量探针**：`Model: "flash_lite"`（`TypeName: "research"`），用于大面积只读检索/定位/日志粗排。
- **旗舰升舱**（`claude-opus-5-5-medium` 优先，`"0%"` 用 `gemini-4-argon-medium`）：命中 1) 锁/死锁/竞态/内存泄漏；2) 鉴权/Token、加解密、资金、越权审计；3) 核心 ORM/DB、跨 5+ 模块抽象、协议与 AST 解析；4) `flash` 连续 3 轮未过（第 4 轮起）。
  - 路由（覆盖 `swarm` 同模型约定）：`swarm(action="models", all=true)` 查额度后，`swarm(action="add", model=..., workspace=...)` 派单工（只读 `"inherit"`、写码 `"share"`，不加 `swarm_monitor`，`swarm_wait` 收结果合入后 `kill`；耗尽改 `swarm(action="model", model="gemini-4-argon-medium")` 续跑；不可嵌套时回退 `invoke_subagent(..., Model: "pro")` 或上报）。
- **子 Agent 铁律**：仅按委派范围执行并汇报；豁免「定级规则」与「管线技能加载」，严禁再调 `invoke_subagent`/`swarm`、`git commit` 或清扫命令。
