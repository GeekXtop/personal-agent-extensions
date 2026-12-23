## 子 Agent 算力分级调度

调 `invoke_subagent` 必传显式 `Model` 并简述选型（勿用 `"flash"`/`"flash_lite"`/`"pro"`）；未定义 `TypeName` 默认 `"self"`（生图用内置）。

- **轻量探针**：`Gemini Helium (Low)`，大面只读检索/定位/日志粗排（见「子代理与并行」）。
- **Browser**：`TypeName: "browser"` 传 `Gemini Helium (Medium)`（覆盖默认 `"flash"`）。
- **常规主力**：`Gemini Helium (High)`，常规编码/单测/文档/调研、SDD Implementer（R1~R3）/ Task Reviewer。
- **重型/终审**：`Gemini Helium (XHigh)`，重型执行及本地终审（整分支终审默认外置网页，见 `workflow-governance`；显式「本地终审」或连续做完时用本档）。
- **旗舰升舱**：`Gemini Neon (High)`，命中 1) 锁/竞态/内存泄漏；2) 鉴权/加解密/资金/越权；3) 核心 DB、跨 5+ 模块抽象、协议/AST；4) Helium 连败 3 轮（第 4 轮起）。
  - **跨模型 / Swarm**：需切 Claude（`Claude Medium` 优先）或显式 `/swarm` 先 `swarm(action="models", all=true)` 查额度——**常规工位显式指定 Helium 勿继承主模型**，仅命中 1–4 用旗舰；只读 `"inherit"`、写码 `"share"`、不加 `swarm_monitor`，耗尽 `swarm(action="model")` 换挡，合入后 `kill`。
- **子 Agent 铁律**：仅按委派执行并汇报；豁免定级与管线加载，禁再调 `invoke_subagent`/`swarm`（禁 commit/清扫同上）。
