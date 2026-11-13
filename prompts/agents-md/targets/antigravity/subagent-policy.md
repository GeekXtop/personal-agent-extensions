## 子 Agent 算力分级调度 (Subagent Model Policy)

调用 `invoke_subagent` 时，**严禁省略 `Model` 参数或使用 `inherit`**（除非用户明确要求）。必须遵循**“默认 `flash`，按需升/降级”**原则，并在调用前用一句话说明选型依据。`TypeName` 除下述专用探针外，未另行 `define_subagent` 定义专用角色时默认使用 `"self"`（浏览器/生图任务按系统内置类型）。

### 🔹 默认主力：`Model: "flash"`（未命中以下红线时一律使用）
- **适用场景**：常规业务编码、CRUD、单测编写、文档整理、技术调研。
- **Superpowers 映射**：
  - `brainstorming` 的 Spec / Builder Check 审查
  - SDD 模式的 **Implementer（第 1~3 轮实现与修复）**
  - SDD 模式的 **Task Reviewer（单任务局部 Diff 审查）**

### 🔸 旗舰升舱：`Model: "pro"`（仅限命中以下任一高危/攻坚条件时使用）
1. **底层并发与内存**：多线程/协程锁、死锁与竞态条件（Race Condition）排查、内存泄漏分析。
2. **安全与核心资产**：鉴权/Token 校验、加解密算法、资金账目交易、权限越界审计。
3. **深层架构重构**：核心 ORM/数据库改造、跨 5+ 模块的公共抽象变更、协议与 AST 解析器实现。
4. **连续失败攻坚**：同一任务在 `flash` 下**连续 3 轮修复未通过验证**（第 4 轮起升舱）。
5. **全局合并终审**：主分支合并前的全工程跨文件 Review（如 `requesting-code-review`）。

### ▫️ 轻量探针：`Model: "flash_lite"`（配合 `TypeName: "research"`）
- **适用场景**：大面积只读检索、文件/符号定位、日志粗排等纯探索任务。

**被委派子 Agent（执行方）铁律**：自身作为子 Agent 运行时，仅按主 Agent 委派的范围执行编码与验证并汇报；**豁免本文件的「定级规则」与「管线技能加载」，严禁再次调用 `invoke_subagent` 套娃委派，严禁执行 `git commit` 或清扫类命令**。
