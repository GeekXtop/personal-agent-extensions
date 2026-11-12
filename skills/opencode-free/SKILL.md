---
name: opencode-free
description: 通过 opencode CLI 把任务派发给 opencode zen 免费模型执行(限免期轮换的 *-free 模型,名单以自检命令现查为准)。当用户点名"用免费模型干某事"、要求把低风险机械任务交给免费模型、提到 opencode 委派或免费额度时使用。主会话保留决策与裁定,将 fast 档执行与只读取证委派给 opencode。
---

# opencode 免费模型委派执行

**当前模型**:`opencode/deepseek-v4.1-flash-free`

<!-- 更换免费模型时只改上面这一行;名单自检与换模型试水要求见「模型失效」「质量刻度」两节 -->

适用范围:本技能属于 ZCode 技能体系,仅 ZCode 会话加载;其他 harness 需另放一份。分工:主会话负责决策、拆任务、裁定与验收,委派不改变定级结论;spec/plan/契约类产物与架构取舍永远留在主会话,不派给免费模型;派发判定与执行约束按用户显式委派及 AGENTS.md「子代理与并行」。

## 前置检查

1. `opencode --version` ≥ 2.x(1.x 的参数语义不同,会报 `fetch() URL is invalid`)
2. 凭据以一次最小派发能否跑通为准;`opencode auth list` 的显示不可靠(实测 2026-10-24:console 已登录可跑任务,auth list 仍显示 "No authenticated integrations")。确需登录时让用户跑 `opencode auth login` 走交互选择(provider id 以 `opencode models` 输出的 `opencode/` 前缀为准)
3. 「当前模型」行所写模型存在于 `opencode models`;不存在则按「模型失效」处理
4. 免费档只能在 OpenCode 客户端内使用,直调 zen API 会报 `Generation.FreeTierError`——只能 CLI 桥接,不要配成 API provider

## 派发命令

```bash
timeout -k 10 <秒> opencode run --standalone --model <当前模型> "<任务指令>"      # 施工(可写)
timeout -k 10 <秒> opencode run --standalone --agent plan --model <当前模型> "<任务指令>"   # 只读取证/探索
```

`<当前模型>` = 首部「当前模型」行的值。其余规则:

- 在目标仓库目录下执行(run 子命令没有目录参数;指令内路径要求见「任务指令必须自包含」)。由主会话侧用 `timeout` 控制上限,`-k 10` 保证 TERM 不死时 KILL 兜底——TERM/KILL 两路在 `--standalone` 下均实测可干净终止
- `--standalone` 必加:用私有服务替代共享后台服务。默认模式下 kill 客户端只是断连,任务会在服务端继续跑完并写盘(实测:timeout 杀客户端 16s 后改动落盘);`--standalone` 的私有服务随客户端一起死,可安全终止,并行派发时也天然互相隔离
- `--auto`:自动放行未被显式拒绝的权限。当前不加也能改文件,依赖本机 permission 未收紧;headless 派发一旦卡住或静默失败,加 `--auto` 重试
- `--format json`:验收需要程序化解析输出时使用(NDJSON,每个事件带 `sessionID` 字段,`grep -o '"sessionID":"[^"]*"'` 可提取);拿会话 id 也靠它
- `--agent plan`:只读探查类派发用,不落改动(机制禁写已实测,2026-10-24:plan 档下明示写文件指令被拒、同指令无 plan 落盘成功;plan 档唯一可写出口为 `~/.opencode/plan` 计划文件,不污染仓库,status 核对保留为兜底);承接审查/探索时 brief 须明示仅限库内检索
- `--session <id>` / `--continue`(短 `-s`/`-c`):同一任务追问或打回重派时续用会话,不要重新派发全新任务导致重复改动。id 来源:`--format json` 输出或 `opencode session list`(按当前项目过滤)。**被 timeout 终止的会话不得续用**——核对现场后带说明重新派发
- 会话数据、快照与输出都落在 `~/.local/share/opencode`,不污染仓库

## 任务指令必须自包含

opencode 没有本会话上下文,派发指令必须包含:

1. 绝对路径工作目录
2. 任务目标与验收标准(跑什么命令、看到什么算过)
3. 允许改动的文件清单
4. 明文禁止:`git commit`、`git push`、`git restore`、`git checkout --`、`git clean`、`git reset` 等提交与丢弃性操作
5. 一次派发只含一个任务。并行仅当:各任务文件集不相交,或各自在独立 worktree;否则一律串行
6. 禁止再委派:不得在 opencode 内部再起 opencode 或向外派发任何下级代理;任务需要下级分工时停下并回报主会话

## 取证与验收(硬规则,不可省略)

1. 派发前记录:`git rev-parse HEAD` + `git status --short`
2. 派发返回后比对:新增改动是否全部落在允许清单内
3. 越界或需回滚的改动由主会话亲自处置(回滚属清扫命令,不得让 opencode 或子代理执行);保留与回滚的决定要在派发记录里写明
4. 独立跑验收命令(测试/构建)并确认输出,不信任 opencode 的成功报告
5. 不合格打回时用 `--session` 续用原会话;连续两轮不合格收回由主会话自行实现
6. opencode 交付的报告必须附证据行——跑了什么命令及输出、读了哪些文件、命中哪条要求;无证据行的条目视为未执行

## 质量刻度(经验值,用于拆任务判断)

单次派发建议 ≤3 文件、≤200 行改动,预期 0~1 轮打回。超限就拆成多次派发;不派则按 AGENTS.md「子代理与并行」另择内部具名子代理或由主会话自行实现。适合:批量格式修改、独立小函数、补测试、样板代码;不适合:架构取舍、契约变更、鉴权相关、多轮决策的复杂实现。免费档模型质量参差(多为 flash 级小模型),换模型后先拿小任务试水再派重活。

## 失败面

退出码语义(实测归纳;命令接管道时 `$?` 是管道末命令的退出码,取 opencode 自身退出码须用 `${PIPESTATUS[0]}`):

- `0`:正常完成,进入验收
- `124`/`143`:主会话侧 timeout 触发。**这不等于任务失败**——默认模式下任务可能仍在服务端继续跑;`--standalone` 下已随客户端终止。处置:确认服务端状态(见下),核对现场,再决定重派或收回;不要当普通失败盲目重试
- `1`:opencode 自身失败(如请求被中断)。重试一次(加 `--auto`);再失败报告用户
- 额度耗尽:错误文本 `Free usage limit reached`(退出码未取证,以文本为判据)。不重试——告知用户免费额度已耗尽,由其决定等恢复、订阅或换通道

终止与现场核对:`--standalone` 派发被 timeout 终止后,核对现场两次(终止时一次、确认已停后一次),比对派发前记录的 HEAD 与 status。未加 `--standalone` 的违规派发卡死时才处置共享服务——`opencode service stop` 会连带影响用户自己开着的 opencode 会话,不是常规动作;服务确认已停之前不得跑验收、不得提交

模型失效:

- 「当前模型」行所指模型不存在或报错:用自检命令 `opencode models | grep -i free` 查可用名单(Git Bash,主 agent 默认);PowerShell 用 `opencode models | Select-String free`(pwsh 下写 `2>/dev/null` 会报 `Could not find a part of the path`,没有 grep)。选出替代模型后改「当前模型」行,或报用户选择;免费档全部下线则告知用户限免活动可能已结束,由用户决定换付费渠道(如 OpenRouter)或停用委派。
