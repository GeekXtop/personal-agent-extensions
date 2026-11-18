## 子 Agent 算力分级调度 (Subagent Model Policy)

调用 `invoke_subagent` 必须显式传 `Model`，按「默认主力 / 旗舰升舱 / 轻量探针」分流并一句话说明选型；`TypeName` 未定义默认 `"self"`（浏览器/生图按内置类型）。

### 默认主力（未命中旗舰红线）
纯 `Hydrogen`/`Flash` 主会话用 `Model: "inherit"`；`Orchestrator`/`Argon`/`Claude` 或不确定用 `Model: "flash"`（防误烧高价池/继承复合调度）。场景：常规业务编码、CRUD、单测、文档、调研。Superpowers 映射：`brainstorming` Builder Check、SDD Implementer（R1~R3）、Task Reviewer。

### 旗舰升舱：优先 `claude-opus-5-5-medium`，无额度改 `gemini-4-argon-medium`（命中任一）
锁/死锁/竞态/内存泄漏；鉴权/Token、加解密、资金账目、越权审计；核心 ORM/DB、跨 5+ 模块抽象、协议与 AST 解析；`flash` 连续 3 轮未过验证（第 4 轮起）。

派发路由（覆盖 `swarm` 同模型约定）：先 `swarm(action="models", all=true)` 查额度，非 `"0%"` 选 `claude-opus-5-5-medium` 否则 `gemini-4-argon-medium`；经 `swarm(action="add", model=..., workspace=...)` 单工派发（只读 `"inherit"`、写码 `"share"`），不加 `swarm_monitor`，`swarm_wait` 收结果合入后立即 `kill`；中途耗尽改 `swarm(action="model", model="gemini-4-argon-medium")` 续跑；已在子代理/Swarm 内无法嵌套时回退 `invoke_subagent(..., Model: "pro")` 或上报重派。

### 轻量探针：`Model: "flash_lite"`（配合 `TypeName: "research"`）
大面积只读检索、文件/符号定位、日志粗排等纯探索任务。

被委派子 Agent（执行方）铁律：自身作为子 Agent 时仅按主 Agent 委派范围执行编码与验证并汇报；豁免本文件「定级规则」与「管线技能加载」，严禁再调 `invoke_subagent`/`swarm` 套娃委派，严禁执行 `git commit` 或清扫类命令。
