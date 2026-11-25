## 子 Agent 算力分级调度

调 `invoke_subagent` 必传 `Model` 并简述选型；未定义 `TypeName` 默认 `"self"`（浏览器/生图用内置）。

- **默认主力**：纯 `Hydrogen`/`Flash` 主会话传 `"inherit"`；`Orchestrator`/`Neon`/`Claude`/不确定传 `"flash"`。用于常规编码/单测/文档/调研、Builder Check、SDD Implementer（R1~R3）/ Task Reviewer。
- **轻量探针**：`Model: "flash_lite"`，用于大面只读检索/定位/日志粗排（见「子代理与并行」）。
- **旗舰升舱**（`Claude Medium` 优先、耗尽改 `Neon High`）：命中 1) 锁/竞态/内存泄漏；2) 鉴权/加解密/资金/越权；3) 核心 DB、跨 5+ 模块抽象、协议/AST；4) `flash` 连败 3 轮（第 4 轮起）。
  - **路由**：`Neon`/`Claude` 主会话直扛规划与审计，确需独立强执行或命中 4) 用 `invoke_subagent(..., Model: "pro")`；显式 `/swarm`（或 `Hydrogen`/`Flash` 需跨模型升舱）先 `swarm(action="models", all=true)` 查额度再派工——**常规工位显式指定 `Hydrogen`/`Flash` 勿继承主模型**，仅命中 1–4 才用旗舰；只读 `"inherit"`、写码 `"share"`、不加 `swarm_monitor`，耗尽用 `swarm(action="model")` 原地换挡，合入后 `kill`（不可嵌套回退 `"pro"`）。
- **子 Agent 铁律**：仅按委派执行并汇报；豁免定级与管线加载，禁再调 `invoke_subagent`/`swarm`（禁 commit/清扫同上）。
