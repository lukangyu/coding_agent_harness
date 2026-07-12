# 反思报告

本项目的收获，是理解 Coding Agent 的可靠性主要来自模型之外的确定性机制。最终系统采用 Session 管理、Thread 驱动的单一 ReAct Runtime；模型只给出决策，解析、工具调度、危险调用拦截、反馈、记忆和停止均由本仓库负责。

## Superpowers 技能

作用最大的是 brainstorming。它迫使我回答：不同模式是否需要不同运行时，subagent 属于 Session 还是 Thread，Action 与 Tool 是否并列。项目因此从偏重 DDD、多运行时和父子 Session，收敛为一个 ReActRuntime、统一 Tool、WorkerThread 和可选 Goal。

“形式大于实质”的部分，是为小增量也生成完整设计稿，并机械记录每次红灯、绿灯和提交号。AGENT_LOG 后期很长，关键决策反而难找。所有任务采用同等重量的流程，会使工程纪律退化为留痕纪律。

## TDD：阻碍还是放大器

在 AI 协作下，TDD 总体是放大器。模型能快速产出貌似完整的代码，也容易越界。失败测试为每个短周期建立可执行护栏：凭据保护覆盖直接读取、符号链接、列表、搜索和 ContextLedger 泄漏；审批测试 `pending -> approved -> consumed`，防止重复副作用。Mock Provider 又使主循环、治理、反馈和停止语义完全离线可测。

但 TDD 放大的是当前契约。早期反馈演示写死第二个响应，测试虽通过，只证明顺序，不能证明失败观察改变决策。审查后改用 ObservationAwareProvider：只有请求包含失败类型、目标和工具结果时，桩才改变调用。SPEC 未稳定时，TDD 也会固化错误设计。

## Subagent 与任务颗粒度

项目实际使用实现型 subagent 较少。C27 中，worker Gauss 独立完成可注入 Keyring 核心及确定性测试，主智能体负责 CLI、文档和集成。此类输入输出稳定、文件边界清晰的任务，subagent 能自主完成一个红绿重构周期而不偏题；跨 runtime、thread、governance、context 的大任务则容易局部合理、全局冲突。

最优颗粒度不是“一个模块”，而是“一个可验证行为切片”：一至三个主要文件，一个明确的失败测试，一条验证命令，并写清禁止新增的边界。太小则协调成本过高，太大则 agent 会自行补全架构。能够在一次上下文中讲清目标、约束、验收和非目标，并可由 Mock 独立验证的任务最合适。

## SPEC / PLAN 的影响

SPEC 决定系统朝哪里生长，PLAN 决定能否逐步到达。具体偏离案例是 subagent：早期方案倾向父子 Session，且 PLAN 一度要求在核心 Runtime 前完成 Worker ReAct 执行。冷启动审查发现 C8/C9 循环依赖；若照此委派，subagent 很可能另写一套循环。修订后，C8 只做 WorkerThread 持久化、归属、消息和执行端口，C9 先实现唯一 ReActRuntime，再复用于 Worker。

另一个缺口是早期 worker 只能创建、发消息和合并，测试由父线程同时模拟任务与结果，只证明存储而非自主执行。规约明确后才加入薄的 `runtime/worker.py` 适配器，没有新增 `subagent/` 系统。可见 SPEC 必须写所有权、依赖方向和禁止项；过期 PLAN 比没有 PLAN 更危险，因为它给偏离披上“按计划执行”的外衣。

## Prompt / Context 策略

最有效的策略是提供“局部任务包”：目标、相关文件、架构不变量、失败测试、验证命令和非目标，而不是塞入全部历史。长期约束放在 SPEC 和 AGENTS.md，当前步骤放在 PLAN，事实进入 append-only ContextLedger；模型只接收固定 system/profile/skill 前缀、近期观察和必要摘要。这样既降低噪声，又保持缓存前缀稳定。对 subagent，明确“复用唯一 Runtime”“不得新增 Action 或 subagent 顶层系统”等负约束，也比笼统要求“遵循架构”有效。

## 凭据与分发

凭据要求迫使我区分“秘密不打印”和“秘密不可达”。日志脱敏不能阻止 Agent 通过符号链接或搜索读取凭据，因此授权必须位于规范路径检查和 SandboxPolicy。owner-only 明文文件也不等于安全存储，最终改为默认 OS Keyring、可注入后端、仅显式开启明文 fallback，并提供 set/update/status/clear，status 永不返回秘密。

分发要求迫使我验证：wheel 是否有入口，Docker context 是否带入凭据，镜像是否启动应用，CI 是否真正构建产物。Docker 镜像只是交付方式，不是命令沙箱。本地无法拉取基础镜像，也让我把“离线测试通过”和“联网构建门禁”分开记录。

## 重做与批判

如果重做，我会更早确定深挖治理，先完成最小端到端切片，再扩展 TUI、流式传输和兼容协议；从第一天维护唯一的当前 PLAN，将历史计划归档；subagent 只接契约稳定的切片，并返回测试证据与边界说明。

Superpowers 隐含假设需求可预先澄清、任务可干净切分、测试能准确表达意图、评审成本较低。这些假设在确定性 Harness 内核中大体成立，在 TUI 体验、真实供应商差异和新安全路径上只部分成立。它还容易把“有设计稿、有测试、有日志”误当成机制正确。真正有效的不是仪式，而是允许证据推翻计划：固定 Mock 被因果 Provider 替换，父子 Session 被 WorkerThread 替换，明文凭据被 Keyring 替换。方法论应服务于可证伪的工程判断，而不能替代判断。
