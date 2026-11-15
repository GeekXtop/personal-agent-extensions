## 子 Agent 算力分级调度 (Subagent Model Policy)

调用 `invoke_subagent` 时**必须显式传入 `Model`**，按「默认主力 / 旗舰升舱 / 轻量探针」分流，调用前一句话说明选型依据。`TypeName` 未另行定义时默认 `"self"`（浏览器/生图按内置类型）。

### 🔹 默认主力（未命中以下红线时使用）
- **模型选择**：主会话确认为 `Hydrogen` / `Flash` 系列时用 `Model: "inherit"`（零开销直跑主会话同档模型）；主会话为 `Argon` / `Claude` 或不确定时用 `Model: "flash"`（严防误烧高价池）。
- **适用场景**：常规业务编码、CRUD、单测编写、文档整理、技术调研。
- **Superpowers 映射**：`brainstorming` Builder Check、SDD **Implementer（R1~R3）**、SDD **Task Reviewer**。

### 🔸 旗舰升舱：`claude-opus-5-5-medium` 优先，无额度改用 `gemini-4-argon-medium`（命中任一条件）
1. **底层并发与内存**：锁、死锁、竞态条件排查、内存泄漏分析。
2. **安全与核心资产**：鉴权/Token、加解密、资金账目、权限越界审计。
3. **深层架构重构**：核心 ORM/DB 改造、跨 5+ 模块抽象变更、协议与 AST 解析。
4. **连续失败攻坚**：`flash` 下连续 3 轮未通过验证（第 4 轮起）。
5. **全局合并终审**：合并 main 前的跨文件 Review（如 `requesting-code-review`）。

**派发路由**（覆盖 `swarm` 同模型约定）：
- 先调 `swarm(action="models", all=true)` 查 `claude-opus-5-5-medium` 的 `quota_remaining`；
- **非 `"0%"` 选 `claude-opus-5-5-medium`，否则选 `gemini-4-argon-medium`**，通过 `swarm(action="add", model=..., workspace=...)` 派发**单工**（只读用 `"inherit"`，写代码用 `"share"`），不加 `swarm_monitor`，`swarm_wait` 收结果并合入后立即 `kill`；中途耗尽则 `swarm(action="model", model="gemini-4-argon-medium")` 续跑。
- 若当前已处于子代理/Swarm 内无法嵌套 `swarm`，回退 `invoke_subagent(..., Model: "pro")`（或上报由协调者重派）。

### ▫️ 轻量探针：`Model: "flash_lite"`（配合 `TypeName: "research"`）
- **适用场景**：大面积只读检索、文件/符号定位、日志粗排等纯探索任务。

**被委派子 Agent（执行方）铁律**：自身作为子 Agent 运行时，仅按主 Agent 委派的范围执行编码与验证并汇报；**豁免本文件的「定级规则」与「管线技能加载」，严禁再次调用 `invoke_subagent` / `swarm` 套娃委派，严禁执行 `git commit` 或清扫类命令**。
