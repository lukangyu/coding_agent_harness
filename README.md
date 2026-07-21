# Coding Agent Harness

一个面向 AI4SE 课程项目、由本仓库自行实现的 Coding Agent Harness。它不是对现有 Agent 框架的包装，而是从零实现模型调用之外的运行时内核：ReAct 循环、上下文管理、工具调度、权限治理、反馈、记忆、Worker Thread、Goal 监督、事件回放与评测。

可以把本项目理解为：

```text
Coding Agent = LLM + Harness
```

LLM 负责生成下一步决策；Harness 负责决定模型能看到什么、能调用什么、调用是否安全、结果如何反馈、状态如何持久化，以及整个过程能否测试、回放和审计。

## 项目简介

本项目的设计目标是构建一个小而完整、机制可验证的 Coding Agent 内核：

- **自主实现**：不依赖 LangChain `AgentExecutor`、AutoGen、CrewAI、LlamaIndex Agent Runner 或 Coding Agent SDK 代替核心循环。
- **单一运行时**：Coding、Plan、Review、Research 使用同一个 `ReActRuntime`，差异由 Profile 注入的 Context、Tool、Skill、Schema、Hook 和 Policy 表达。
- **确定性机制**：决策解析、工具治理、反馈、记忆、停止条件等由代码实现，而不是只写在 Prompt 中。
- **离线可测试**：核心机制可使用 `MockModelProvider` 验证，无需网络和真实模型凭据。
- **安全优先**：模型决策必须经过可见性、风险分类、Hook、审批和 Sandbox Policy 后才能产生副作用。
- **可追溯**：Context 和 Event 采用 append-only 设计，可进行回放、审计、评测和故障定位。

## 系统架构

项目采用“Session 管理、Thread 驱动、事件溯源的 ReAct Coding Agent Runtime”：

```mermaid
flowchart LR
    I["Ingress<br/>用户、Goal、审批输入"] --> C["ConfigSnapshot"]
    C --> ST["Session / Thread"]
    ST --> R["ReActRuntime"]
    R --> CW["ContextWindow Projection"]
    CW --> M["ModelProvider"]
    M --> D["Decision Parser"]
    D --> T["ToolRegistry"]
    T --> G["Governance"]
    G --> E["Execution / Workspace / Edit"]
    E --> O["Tool Result Processor"]
    O --> R
    R --> EV["Events / Telemetry / Runtime State"]
```

一次普通 Turn 的主链路是：

```text
ContextLedger
  -> ContextWindow
  -> ModelProvider.complete
  -> DecisionParser
  -> ToolCall
  -> ToolRegistry
  -> Governance
  -> ApprovedToolCall
  -> Execution
  -> RawToolResult
  -> Observation
  -> ContextLedger / EventStore / Telemetry
```

### 核心领域模型

| 概念 | 职责 |
| --- | --- |
| `Session` | 面向用户的工作区会话，管理多个 Thread |
| `Thread` | Agent 的一条可恢复、可归档、可复用的工作轨迹 |
| `Run` | 对某个 Thread 的一次启动或恢复执行 |
| `Turn` | 一轮“投影上下文 → 模型决策 → 工具反馈”的 ReAct 循环 |
| `Event` | 最小可记录事实，是回放和审计的依据 |
| `ContextLedger` | 每个 Thread 的 append-only 上下文账本 |
| `ContextWindow` | 从账本投影出的本次模型输入，不等于完整历史 |
| `AgentProfile` | Context、Tool、Skill、Schema、Hook 和 Policy 的组合配置，不是另一套 Runtime |
| `WorkerThread` | 子 Agent 能力的实现形式，拥有独立上下文、预算和事件流 |
| `Goal` | 用户显式启用的目标监督模式，普通 Run 不自动进入 Goal 模式 |

### 模块职责

| 模块 | 主要职责 |
| --- | --- |
| `runtime/` | 单一 ReAct 循环、Turn 协调、预算与停止状态 |
| `session/`、`thread/` | Session/Thread 生命周期、持久化、Worker Thread 关系 |
| `context/`、`prompts/`、`skills/` | append-only Context、窗口投影、压缩、版本化 Prompt 与 SkillContext |
| `model/`、`decision/` | 模型协议端口、Mock/OpenAI 适配、重试、决策解析与修复 |
| `tools/` | 统一 `Tool` 抽象、Schema 和 `ToolRegistry` |
| `governance/` | 可见性、命令风险、Hook、审批状态机和执行策略 |
| `workspace/`、`edit/`、`execution/` | Tool 背后的代码库查询、修改和命令执行实现域 |
| `tool_result/`、`artifact/` | 原始结果脱敏、分类、截断以及大结果持久化 |
| `memory/`、`goal/` | 作用域记忆与可选 Goal 证据监督 |
| `events/`、`eval/`、`telemetry/` | JSONL 事件、回放不变量、Golden Trace 和指标 |
| `config/`、`ingress/` | 不可变配置快照和外部输入边界 |
| `tui/` | Textual 终端界面和 Workspace Backend；只适配输入与展示，不实现另一套 Runtime |

## 目录结构

```text
src/coding_agent_harness/
  runtime/       # 唯一 ReAct 主循环、Turn 协调与 Worker 执行
  model/         # Provider 协议、OpenAI 适配、重试与凭据端口
  decision/      # 模型决策解析、校验、修复与 ToolCall 标准化
  tools/         # 统一 Tool、ToolRegistry 与内置能力元数据
  governance/    # 可见性、命令风险、Hook 与一次性审批状态机
  context/       # Append-only ContextLedger、投影与压缩检查点
  session/       # 用户会话持久化
  thread/        # 主 Thread、WorkerThread 与生命周期服务
  execution/     # 已批准命令分发、Sandbox Policy 与 Handler
  workspace/     # 代码库查询与符号读取
  memory/        # Thread/Session 范围记忆与检索
  goal/          # 显式 GoalSpec、证据评估与继续反馈
  events/        # JSONL 事件存储
  eval/          # Replay invariants 与 Golden Trace
  tui/           # Textual 终端交互界面
tests/
  unit/          # 确定性机制单元测试
  integration/   # Mock LLM、CLI、TUI 与必需机制演示
```

`workspace/`、`execution/`、`thread/` 等是统一 Tool 层背后的实现域，
不是并列能力系统。Runtime 只能通过 `ToolRegistry` 调用这些能力。

## 为什么这样架构

### 一套 Runtime，多种 Profile

Plan、Review、Research 和 Coding 的本质仍然是“根据上下文选择下一步 Tool”。如果为每种模式实现一套状态机，会产生多套循环、停止规则和事件语义。项目因此只保留一个 `ReActRuntime`，通过 Profile 改变可见工具和固定上下文。`ask_user` 等能力也不绑定某个模式，只要 Profile 允许即可使用。

### Tool 是最高层能力抽象

Agent 可调用的一切能力都表示为 `Tool`，一次调用表示为 `ToolCall`，不再引入并列的 Action 子系统。工作区查询、编辑、命令、控制、记忆、Artifact 和 Worker 管理都通过 `ToolRegistry` 统一暴露，再委托给不同实现域。

这样可以保证：

- Agent 只看到一套能力菜单；
- Governance 只治理一个入口；
- Event 和 Telemetry 使用同一种调用模型；
- Mock、Schema 校验和端到端测试可以复用同一链路。

### Thread 不是子 Session

`Session` 是用户概念，下面可以管理多条工作轨迹。主 Agent 和 Worker 都使用 Thread 表达，因此 Thread 可以被用户创建、恢复、归档，也可以被系统按明确策略复用。Worker Thread 与父 Thread 隔离上下文和预算，但不制造另一种会话模型。

### Append-only 与缓存优先

系统不会因 Profile 或模式变化重写已有上下文，而是向 `ContextLedger` 追加带版本和 Hash 的固定块。`ContextWindow` 在调用模型前做投影；稳定的 system/profile/skill 前缀保持不变，有利于模型 Prompt Cache 命中。历史过长时追加 `SummaryCheckpoint`，而不是修改旧记录。

### Governance 必须早于副作用

模型生成的 `ToolCall` 不是执行许可。调用先经过 Tool 可见性、参数校验、命令风险分类、声明式 Hook 和一次性审批状态机，只有 `ApprovedToolCall` 才能进入执行层。这样安全规则可以在无模型、无网络环境中独立测试。

## 软件工程思想

本项目不是为了套设计模式而套模式，而是用模式约束容易失控的变化点：

| 软件工程思想 | 在项目中的体现 | 解决的问题 |
| --- | --- | --- |
| 责任链模式 | Tool 解析 → Governance → Execution → 结果处理 | 每一步职责单一，危险调用无法绕过统一入口 |
| 策略模式 | Profile、Context Projection、Goal Evaluator、Command Risk、Retry Policy | 变化规则可替换，不复制 Runtime |
| 状态机 | Session/Thread/Run 状态、审批 `pending -> approved -> consumed`、Goal 停滞 | 非法跳转和重复副作用可被确定性拒绝 |
| 命令模式 | `ToolCall` 表示一次带 ID、参数和关联信息的调用 | 调用可校验、记录、暂停和恢复 |
| 观察者模式 | Runtime 产生 Event 和 Telemetry | 核心执行与审计、指标解耦 |
| 端口与适配器 | `ModelProvider`、Event Store、Memory Store、Tool Handler | 核心机制不依赖具体模型协议或存储实现 |
| 事件溯源 | JSONL `EventEnvelope` 与 replay invariants | 不重新执行 Tool 即可检查历史行为 |
| 装饰器模式 | Provider Retry 包装 ModelProvider | 重试不侵入 Runtime、Worker 和压缩流程 |
| 注册表模式 | Tool、Profile、Prompt、Skill Registry | 统一发现、校验、版本管理和注入 |

这些边界也落实了 SOLID 中的单一职责、依赖倒置和开闭原则：Runtime 依赖抽象端口，新增 Provider 或 Tool 时不需要改写 ReAct 主循环。

## 已实现功能

### Runtime 与上下文

- 顺序执行、每 Turn 一个 ToolCall 的 `ReActRuntime`；
- Session/Thread 创建、切换、恢复和归档；
- Thread 级持久化 ContextLedger 与 Runtime State；
- Turn budget、`finished`、`blocked`、`cancelled`、`input_required`、`budget_exceeded`、`model_error` 等终止状态；
- 自动上下文压缩、`SummaryCheckpoint`、压缩失败降级；
- system/profile/skill 固定上下文的版本、Hash 与缓存稳定投影。

### Profile、Prompt 与 Skill

- 内置 `coding`、`plan`、`review`、`research` Profile；
- Profile 固定在线程创建时，工作区默认 Profile 只影响后续新 Thread；
- 内置 Prompt 作为包资源进行版本和 Hash 校验；
- Skill Manifest 将 Skill 解析为已有 Tool 集与不可变 `SkillContext`，不会创建第二套能力系统；
- `tools.visible` 只能收窄 Profile 菜单，不能提升权限。

### Model 与决策

- Provider-neutral `ModelProvider` 接口；
- 离线 `MockModelProvider`、官方 OpenAI Responses Provider，以及支持 Chat Completions/Responses 的 OpenAI-compatible 中转站 Provider；
- Provider Factory、模型身份、Token/Latency/Cache 指标；
- 可配置的瞬时错误重试 Decorator，默认关闭；
- TUI 按实际到达顺序展示模型提供的 Thinking、ToolCall 参数预览和 Tool 结果预览，长内容明确省略，并自动滚动到最新消息；
- Decision Schema 校验、标准化和一次有界结构修复；
- 无效决策和 Model Error 转为 Observation，进入正常反馈循环。

### 统一 Tool 系统

- 工作区：`read_file`、`list_files`、`rg_search`、`list_symbols`、`git_status`、`git_diff`、`git_diff_summary`；
- 编辑：`write_file`、`apply_patch`、`rollback_to_checkpoint`；
- 执行：`run_command`，通过 `purpose=test|lint|typecheck|build` 形成客观反馈；
- 控制：`ask_user`、`update_plan`；`finish` 仅在显式 Goal 模式注入，用于请求目标验收；
- Artifact：`read_artifact`、`list_artifacts`；
- 记忆：`write_memory`、`search_memory`、`get_memory`；
- Worker：spawn、run、send、list、close、get messages、merge result 的完整管理链路。

### Governance、安全与反馈

- 隐藏 Tool 拒绝、参数 Schema 校验和 Workspace 路径约束；
- 对破坏性、特权、网络、发布、Shell 组合、动态解释器和未知命令进行确定性风险分类；
- 声明式 `before_tool_call` / `after_tool_call` Hook Chain；
- 跨进程一次性审批，防止同一已存 ToolCall 被重复执行；
- Agent 读取工具禁止访问凭据文件及其符号链接别名；
- Tool 结果先脱敏、分类、截断，再作为 Observation 反馈给模型；
- 大型输出写入 file-backed Artifact，Context 中只保留引用和摘要。

### Memory、Worker 与 Goal

- Thread scratchpad、Thread summary 和 Session summary；
- 按授权 Scope、文本和 Tag 搜索记忆，默认不把全部记忆塞入上下文；
- Worker Thread 使用相同 ReActRuntime，但拥有独立 Profile、Context、Event 和 Turn budget；
- Worker 工具集合是“Worker Profile 菜单 ∩ 父线程可见上限”，且禁止递归创建 Worker；
- Goal 模式仅通过 `goal` 命令显式启动；
- `finish` 只触发 Goal 评估，不能通过复述目标自行宣布成功；
- Goal 根据成功 Tool Observation 和精确 `fact:` 证据验收，缺失证据会自动注入反馈并继续运行；
- 连续无进展会进入 `blocked`，避免无限循环。

### 回放、评测与分发

- JSONL Event Store 和每 Thread 的 Runtime State Projection；
- 15 类 replay invariants，检查 Tool 生命周期、模型顺序、Goal、Hook、预算和敏感载荷；
- Golden Trace 基于事件类型序列和 Hash，不保存原始 Prompt；
- Tool/Model/Compression Telemetry spans；
- Python wheel、`coding-agent-harness` Console Script 和 Docker 应用镜像；
- GitLab CI `unit-test` 与 `container-build` Job；
- GitHub Actions Python 矩阵测试、Wheel 构建、GHCR 镜像发布和版本 Release。

## 作业要求对应关系

课程要求的六个 Harness 维度都具有可运行最小实现：

| 维度 | 本项目实现 |
| --- | --- |
| Decision | 模型无关请求、Decision Parser、Schema 校验、修复和标准化 |
| Tools | 统一 Tool/ToolCall/ToolRegistry、分域 Handler 和结构化结果 |
| Memory | Scratchpad、Thread/Session Summary、按 Scope 搜索与读取 |
| Governance | Visibility、Command Risk、Hook、Sandbox Policy、一次性审批 |
| Feedback | 命令退出码与测试分类、失败 Observation、Goal 证据反馈 |
| Configuration | TOML 加载、不可变 ConfigSnapshot、Profile/Provider/Policy 注入 |

本项目选择 **Governance** 作为深入贡献维度，因为它既是 Coding Agent 的核心风险边界，又可以完全使用确定性代码验证。仓库提供三项无需真实 LLM 的机制演示：

1. 危险 ToolCall 在执行前被 Guardrail 拦截；
2. 注入的测试失败进入 Context 后，Observation-aware Stub Provider 改变下一次 ToolCall；
3. 隐藏 Tool 拒绝和一次性审批等 Governance 深度行为。

作业交付物包括 `SPEC.md`、`PLAN.md`、`SPEC_PROCESS.md`、`AGENT_LOG.md`、`REFLECTION.md`、源代码、Mock LLM 测试、机制演示、CI 与分发资产。完整课程基线见 `docs/assignment_requirements.md`。

## 安装

需要 Python 3.11 或更高版本。

```bash
git clone git@github.com:lukangyu/coding_agent_harness.git
cd coding_agent_harness
python -m venv .venv
. .venv/bin/activate
python -m pip install .
```

开发与测试安装：

```bash
python -m pip install -e ".[dev]"
```

安装后可直接使用 `coding-agent-harness`；也可以在源码环境中使用 `python -m coding_agent_harness.cli`。

## 运行

推荐先运行离线 Mock 流程确认安装和工作区权限，再配置真实 Provider。

## 快速开始

下面的示例使用确定性的 Mock Model，不需要网络或 API Key。先创建临时工作区和两轮模型脚本：

```bash
workspace=$(mktemp -d)
cat > "$workspace/model.json" <<'JSON'
[
  {"decision": {"tool_name": "list_files", "args": {"path": "."}}},
  {"final_message": "workspace inspected"}
]
JSON

coding-agent-harness run \
  --workspace "$workspace" \
  --message "inspect this workspace" \
  --model-script "$workspace/model.json"
```

终端将返回类似结果：

```json
{"final_message":"workspace inspected","session_id":"workspace-session-0001","status":"finished","thread_id":"workspace-thread-0001"}
```

不重新调用模型和 Tool，直接回放并验证事件流：

```bash
coding-agent-harness replay \
  --events "$workspace/.coding-agent/events.jsonl" \
  --check
```

默认 `model.provider = "mock"`，因此 `run`、`goal` 和 `answer` 需要 `--model-script`。非 Mock Provider 则拒绝该参数。

## TUI 交互界面

安装后，在任意项目目录中直接执行：

```bash
little_code
```

`little_code` 默认使用当前目录作为 Workspace。也可以显式指定其他目录：

```bash
little_code --workspace /path/to/project
```

默认 Mock Provider 可以附带确定性模型脚本：

```bash
little_code --model-script model.json
```

原有完整命令入口仍然保留：

```bash
coding-agent-harness tui --workspace .
```

默认 Mock Provider 需要提供确定性模型脚本：

```bash
coding-agent-harness tui --workspace . --model-script model.json
```

TUI 是现有 Harness 的交互适配器，不是另一套 Agent。它与 CLI 共用 Session/Thread Store、ContextLedger、Runtime 装配、Governance、审批和 Goal Governor。

界面采用类似 Codex CLI 的单列对话布局，并提供：

- 顶部状态行：显示 Workspace、Profile、Provider、Model 与 Runtime 状态；
- 单列 Conversation：连续显示用户消息、Tool Observation、Goal Feedback、摘要与 Agent 输出；
- Slash Command Palette：输入 `/` 即可查看并按前缀过滤当前命令；
- Session 对话：`/new` 创建新 Session，`/resume` 按标题恢复历史 Session；用户不直接管理 Thread；
- Worker 查看：`/agents` 只读显示当前 Session 中的子 Agent，不允许用户切换到 Worker Thread；
- 底部 Composer：普通输入默认为 Run，使用 `/mode goal` 显式进入 Goal 模式；
- Goal 输入：填写 Objective 和一条或多条 Success Criteria，不会从普通消息自动推断 Goal；
- 审批操作条：危险 ToolCall 暂停时显示 Tool 与原因，可执行 `Allow` 或 `Deny`；
- 提问恢复：`ask_user` 暂停时，Composer 自动切换为回答入口；
- 后台执行：模型和 Runtime 调用在线程 Worker 中运行，终端输入循环不会被冻结；
- 窄屏模式：80×24 终端仍保留状态行、Conversation、Composer 和审批/回答操作。

Composer 支持以下本地命令。这些命令不会发送给模型：

| 命令 | 作用 |
| --- | --- |
| `/help` | 显示全部命令 |
| `/new` | 创建并切换到新的用户 Session |
| `/resume` | 从历史 Session 列表恢复对话 |
| `/agents` | 只读查看当前 Worker/Subagent |
| `/skills` | 查看当前 Profile 注入的 Skill |
| `/compact` | 手动调用 Runtime 上下文压缩并写入 SummaryCheckpoint |
| `/mode run` | 切换为普通运行模式 |
| `/mode goal` | 显式切换为 Goal 模式 |

常用快捷键：

| 快捷键 | 操作 |
| --- | --- |
| `Enter` | 发送消息、回答或执行 Slash Command |
| `Shift+Enter` | 在输入框中插入换行 |
| `Ctrl+R` | 刷新 Workspace |
| `Ctrl+C` | 提交当前运行的取消请求 |
| `Ctrl+Q` | 退出 TUI |

使用 OpenAI 时不传 `--model-script`，凭据仍通过 `credentials set --secret-stdin` 配置。TUI 只显示稳定错误码，不把异常文本、模型原始载荷或 Secret 写入通知。

## 常用命令

```bash
# 配置与回放
coding-agent-harness config-check --workspace .
coding-agent-harness replay --events .coding-agent/events.jsonl --check
coding-agent-harness golden create --trace-id basic --events .coding-agent/events.jsonl --store tests/golden_traces
coding-agent-harness golden check --trace-id basic --events .coding-agent/events.jsonl --store tests/golden_traces

# Session 与 Thread
coding-agent-harness session status --workspace .
coding-agent-harness thread list --workspace .
coding-agent-harness thread create --workspace . --profile plan --title "Plan work"
coding-agent-harness thread use --workspace . --thread-id workspace-thread-0002
coding-agent-harness thread archive --workspace . --thread-id workspace-thread-0001

# 普通 Run 与显式 Goal
coding-agent-harness run --workspace . --message "inspect README" --model-script model.json
coding-agent-harness goal --workspace . --message "finish the task" --objective "tests pass" --criteria "fact:classification:test_passed" --model-script model.json

# 恢复、回答和取消
coding-agent-harness approve --workspace . --approval-id approval-0001 --decision approved
coding-agent-harness answer --workspace . --question-id question-0001 --answer "Use pytest" --model-script next.json
coding-agent-harness cancel --workspace . --reason "user stopped the run"
```

普通 Run 复用当前 Primary Thread 及其持久化 Context。风险调用会返回 `approval_id`；`approve` 从工作区记录中恢复原 ToolCall，将批准后的执行结果或拒绝结果作为关联 ToolResult 返回给模型，并自动继续 ReAct。`ask_user` 会返回 `question_id`；`answer` 作为该 ToolCall 的 ToolResult 返回，而不是额外的 user message。TUI 使用 Markdown 渲染 Agent 最终答案和实时回答文本，Thinking、ToolCall 与 ToolResult 保持纯文本。

## 配置

工作区配置位于 `.coding-agent/settings.toml`，启动时加载为不可变 `ConfigSnapshot`。例如：

```toml
[agent]
profile = "coding"

[model]
provider = "mock"
model = "mock-model"

[runtime]
max_turns = 12

[tools]
visible = "all"
```

默认值为 `max_turns = 50`；上例展示如何为成本敏感的工作区主动收紧预算。

启用 Provider Retry：

```toml
[model.retry]
enabled = true
max_attempts = 3
base_delay_ms = 250
max_delay_ms = 2000
```

启用自动上下文压缩：

```toml
[context]
max_tokens = 200000

[context.compression]
enabled = true
trigger_ratio = 0.8
target_ratio = 0.5
min_blocks = 2
prompt_id = "builtin.compression.context-summary"
prompt_version = "1"
```

配置声明式 Governance Hook：

```toml
[[governance.hooks]]
id = "review-shell"
version = "1"
point = "before_tool_call"
tools = ["run_command"]
effect = "require_approval"
reason = "workspace policy requires shell review"

[[governance.hooks]]
id = "mark-reads"
point = "after_tool_call"
tools = ["read_file", "rg_search"]
effect = "annotate"
annotations = { reviewed_by = "workspace-policy" }
```

配置文件不可读、非 UTF-8 或 TOML 格式错误时，CLI 会在 Runtime 和 Provider 构造前以退出码 `2` 返回稳定的 `configuration_invalid` JSON，不输出解析器细节、源码内容或本地路径。

## 首次配置模型凭据

Mock 运行和全部测试都不需要 API Key。使用最小 OpenAI Provider 时，先配置 Provider，再通过标准输入写入凭据：

```bash
mkdir -p .coding-agent
printf '[model]\nprovider = "openai"\nmodel = "gpt-5.2"\n' > .coding-agent/settings.toml
printf "%s" "$OPENAI_API_KEY" | coding-agent-harness credentials set --workspace . --provider openai --secret-stdin
coding-agent-harness run --workspace . --message "inspect README and report risks"
```

检查状态不会显示 Secret：

```bash
coding-agent-harness credentials status --workspace . --provider openai
```

再次执行 `credentials set` 可以更新已存凭据；不再使用时应主动清除：

```bash
coding-agent-harness credentials clear --workspace . --provider openai
```

默认情况下，凭据保存在**操作系统 Keyring**，服务名为
`coding-agent-harness`。macOS 使用 Keychain，Windows 使用 Credential
Locker，Linux 使用 Secret Service；工作区凭据使用规范化工作区路径的 Hash
隔离，全局凭据使用独立账户名。程序不会把 Key 写入项目文件、ConfigSnapshot、
事件、Observation、Telemetry 或 Artifact。`--secret-stdin` 避免 Secret
出现在命令参数中；若系统没有可用的安全后端，CLI 会返回稳定的
`credential_store_unavailable`，不会静默降级为明文。

无 Secret Service 的最小容器或无桌面服务器可以显式选择兼容模式。该模式是
Owner 权限限制的**明文回退存储**，安全性低于 Keyring：

```bash
printf "%s" "$OPENAI_API_KEY" | coding-agent-harness credentials set \
  --workspace . --provider openai --secret-stdin --plaintext-fallback
LITTLE_CODE_PLAINTEXT_CREDENTIALS=1 \
  coding-agent-harness run --workspace . --message "inspect README"
```

只有 `--plaintext-fallback` 或
`LITTLE_CODE_PLAINTEXT_CREDENTIALS=1` 明确出现时，程序才会读取
`.coding-agent/credentials.json`。文件应保持 `0600` 且绝不能提交 Git。

### 0.2.0 凭据迁移

`0.2.0` 将公开的 `ModelCredentialStore` 从路径参数明文存储升级为 Keyring
存储，这是有意的安全 API 变更。嵌入方若确实需要旧行为，应显式改用
`PlaintextFileCredentialStore(path)`。CLI 用户可重新执行默认
`credentials set` 把 Key 写入 Keyring，再清除旧文件。

状态中的 `secret_ref` 会区分 `keyring:workspace:*`、
`keyring:global:*`、`plaintext:workspace:*` 和 `plaintext:global:*`。如果环境
长期设置了 `LITTLE_CODE_PLAINTEXT_CREDENTIALS=1`，可用 `--keyring` 临时
覆盖它，分别检查或清除两个 backend：

```bash
coding-agent-harness credentials status --global --provider openai --keyring
coding-agent-harness credentials clear  --global --provider openai --keyring
coding-agent-harness credentials status --global --provider openai --plaintext-fallback
coding-agent-harness credentials clear  --global --provider openai --plaintext-fallback
```

## OpenAI 兼容中转站

模型配置支持用户级全局配置。默认位置为：

```text
~/.config/little_code/settings.toml
操作系统 Keyring：service = coding-agent-harness，scope = global
```

优先级为：内置默认值 < 全局配置 < 当前项目 `.coding-agent/settings.toml`。
因此通常只需全局配置一次；个别项目需要不同模型时再添加项目配置覆盖。

全局 API Key 使用以下命令设置，不需要在每个项目重复配置：

```bash
read -s API_KEY
printf "%s" "$API_KEY" | coding-agent-harness credentials set \
  --global \
  --provider openai_compatible \
  --secret-stdin
unset API_KEY
```

检查或清除全局凭据：

```bash
coding-agent-harness credentials status --global --provider openai_compatible
coding-agent-harness credentials clear --global --provider openai_compatible
```

使用 `--workspace PATH` 设置的项目凭据优先于全局凭据，适合某个项目需要
单独账号的情况。全局和项目 Secret 不会被自动复制。

仅在显式接受明文风险时，也可以在全局 `settings.toml` 中填写：

```toml
[model]
provider = "openai_compatible"
api_key = "在这里填写 API Key"
```

该字段只允许出现在用户级全局配置中，项目 `.coding-agent/settings.toml`
出现 `api_key` 会被拒绝。ConfigLoader 会在创建 ConfigSnapshot 前删除该
字段，因此它不会进入配置 Hash、Runtime、事件或 Telemetry。但文件仍是
本地明文，拥有相应文件系统权限的进程可以读取；使用后请确保权限为
`0600`。运行时还必须显式设置
`LITTLE_CODE_PLAINTEXT_CREDENTIALS=1`，否则该字段不会被读取。若使用这种
方式，清除凭据需要手工删除 `api_key` 行。

支持使用 OpenAI-compatible 中转站、自定义模型名称和两种 OpenAI 请求格式。创建或修改 `.coding-agent/settings.toml`：

```toml
[model]
provider = "openai_compatible"
protocol = "chat_completions"
base_url = "https://relay.example.com/v1"
model = "relay-model-id"
timeout_seconds = 60
stream = true
```

字段说明：

- `provider = "openai_compatible"`：启用中转站适配器；
- `protocol = "chat_completions"`：请求 `/chat/completions`，适合大多数 OpenAI 格式中转站；
- `protocol = "responses"`：请求 `/responses`，适合支持 OpenAI Responses API 的服务；
- `base_url`：填写 API 根地址，例如 `https://relay.example.com/v1`，不要包含 `/chat/completions` 或 `/responses`；
- `model`：中转站提供的模型 ID 或别名，Harness 会原样发送；
- `timeout_seconds`：请求超时，允许 `1` 到 `600` 秒。
- `stream = true`：启用 SSE 流式输出；默认 `false`，便于兼容不支持流式响应的中转站。

流式模式支持官方 OpenAI Responses、OpenAI-compatible Responses 和 Chat
Completions。TUI 会区分显示文本增量与模型提供的 reasoning 增量，并在
Tool 执行阶段显示脱敏、有长度上限的 ToolCall 参数和 Tool 结果预览；长
内容明确标记省略。函数名和参数会在 Provider 内部完整缓冲，只有流结束且
JSON/Decision 校验通过后才允许执行 Tool。增量内容不逐片写入
ContextLedger 或 EventStore，最终完整 Tool 结果仍由 Observation/Artifact
机制管理并可确定性回放。

通过安全凭据入口设置中转站 API Key：

```bash
printf "%s" "$RELAY_API_KEY" | \
  coding-agent-harness credentials set \
  --workspace . \
  --provider openai_compatible --secret-stdin
```

检查配置状态，不显示 Key：

```bash
coding-agent-harness credentials status --workspace . --provider openai_compatible
```

之后在当前项目目录启动：

```bash
little_code
```

也可以让兼容服务使用 Responses 格式：

```toml
[model]
provider = "openai_compatible"
protocol = "responses"
base_url = "https://relay.example.com/v1"
model = "custom-responses-model"
```

配置会在网络请求前验证。无效 URL、URL 中嵌入的用户名/密码、Query、Fragment、未知协议、空模型或越界超时都会以 `provider_configuration_invalid` 拒绝。API Key 不应写入 TOML。

## 持久化数据

运行状态默认保存在工作区 `.coding-agent/`：

```text
.coding-agent/
  sessions.jsonl
  threads.jsonl
  thread-messages.jsonl
  context/<thread_id>.jsonl
  runtime-state/<thread_id>.json
  events.jsonl
  telemetry.jsonl
  approvals.jsonl
  user-inputs.jsonl
  memory.jsonl
  artifacts/
```

Session/Thread 文件是 append-only 的最新快照日志；Context Block 是不可变有序记录；Event Log 是回放事实源；Runtime State 只是便于恢复和检查的投影视图。

## 测试与评测

运行全部测试：

```bash
make test
```

测试使用 Mock Model 或 Fake Transport，不需要网络与真实凭据。课程要求的三个确定性机制演示位于 `tests/integration/test_required_demos.py`：

```bash
pytest tests/integration/test_required_demos.py -q
```

测试覆盖 ReAct、Decision、Tool Dispatch、Governance、审批恢复、失败反馈、Memory、Worker、Goal、Context Compression、Provider Retry、Replay、Golden Trace、Credential 和 CLI 分发流程。

## 分发

### Docker、Wheel 与 GHCR

项目支持 Python wheel/Console Script 和应用容器两种分发路径：

```bash
docker build -t coding-agent-harness .
docker run --rm coding-agent-harness --help
docker run --rm \
  -v "$PWD:/workspace" \
  coding-agent-harness \
  config-check --workspace /workspace
docker run --rm -it \
  -v "$PWD:/workspace" \
  coding-agent-harness \
  tui --workspace /workspace
```

GitHub `main` 分支流水线成功后，也可以直接获取发布到 GHCR 的镜像：

```bash
docker pull ghcr.io/lukangyu/coding_agent_harness:latest
docker run --rm ghcr.io/lukangyu/coding_agent_harness:latest --help
```

GHCR Package 的可见性由 GitHub Packages 设置决定。若镜像保持 Private，先用
具有 `read:packages` 权限的 GitHub Token 执行 `docker login ghcr.io`；若希望
上面的匿名拉取命令直接可用，需要在 Package Settings 中将镜像设为 Public。

`.github/workflows/ci-cd.yml` 在每次 Push 和 Pull Request 上执行 Python
3.11/3.12 的 `make test`，随后构建 Wheel、源码包与 Docker 镜像。普通分支
和 Pull Request 只验证、不发布；`main` 推送发布 `latest`、`main` 和 SHA
镜像标签；推送 `v*` Git Tag 会发布对应镜像，并创建附带 Wheel/源码包的
GitHub Release。发布使用 GitHub 自动生成的 `GITHUB_TOKEN`，不需要配置
模型 API Key 或额外 Registry Secret。

当前课程提交版本：[GitHub Release v0.2.0](https://github.com/lukangyu/coding_agent_harness/releases/tag/v0.2.0)。

镜像只复制 Python 包输入，默认入口为 `coding-agent-harness`。Docker 构建需要能够访问 Docker Hub 获取 `python:3.11-slim`；Wheel/Console 安装路径已经过离线 Mock Quick Start 验证。

注意：Docker 在这里是**分发资产，不是安全 Sandbox**。以上 Bind Mount 默认可写，Agent 允许的编辑和命令会修改宿主目录；镜像也没有自动提供只读文件系统、禁用网络、Rootless 或强化 Seccomp。处理不可信代码时需要在部署层额外配置这些隔离措施。

## 安全边界

- Governance、审批与 Sandbox Policy 可以拦截已识别风险，但不能等价于 OS 级隔离；
- `run_command` 在宿主进程执行，允许的测试或构建命令仍可能执行工作区代码并访问宿主资源；
- Tool 读取路径受到 Workspace 边界和凭据保护，Shell 进程不受同一文件读取策略完全约束；
- Risk Classifier 对未知命令采取请求审批策略，但它不是通用 Shell 安全证明；
- Approval 的 at-most-once 语义建立在单工作区单 Writer 假设上；
- Event 和 Tool Result 会脱敏与限长，但使用者仍应避免把真实 Secret 放入工作区文件和 Prompt。

## 已知限制

- 当前真实 Provider 支持官方 OpenAI Responses 和 OpenAI-compatible Chat Completions/Responses，并可选择 SSE 流式输出；Anthropic、Provider Fallback 和复杂 Model Routing 尚未实现；
- Runtime 当前顺序执行，每 Turn 一个 ToolCall；Worker 同步运行，不支持并发、嵌套 Worker 和完整取消传播；
- 没有 Docker/OS 强 Sandbox，`run_command` 仍是宿主进程；
- Memory 为文件型 Scope Memory，没有 Embedding、Vector/RAG 和跨 Session 长期语义记忆；
- `list_symbols` 使用 Python AST，不是完整 LSP 索引；
- Hook 只支持受限声明式效果，不执行工作区 Python/Shell 插件；
- JSONL Store 假设一个 Workspace 只有一个 Writer，没有文件锁和跨文件事务；
- Context Compression 使用当前 Turn Provider，没有独立模型路由或分层摘要；
- `apply_patch` 不支持二进制 Patch、Rename、Mode Change 和 Fuzzy Match；
- Goal 使用确定性 Observation 证据，不包含语义 Judge、外部 CI Adapter 和任意验证命令；
- Web UI、Remote MCP、动态 Plugin/Skill 热加载尚未实现。

这些限制是刻意保留的工程边界：MVP 优先把核心 Agent 机制做成可运行、可测试、可解释的代码，而不是过早引入分布式 Actor、向量数据库或复杂插件平台。

## 第三方依赖与许可证

本项目 Harness 主循环、Tool 分发、Governance、Context、Memory、Goal 和
Replay 机制均由仓库自行实现，没有使用现成 Agent Runner。直接运行时依赖：

| 依赖 | 用途 | 许可证 |
| --- | --- | --- |
| Python | 语言与标准库 | PSF License |
| Textual | TUI 渲染与交互 | MIT License |
| Keyring | 操作系统安全凭据接口 | MIT License |
| SecretStorage | Linux Secret Service 后端 | BSD-3-Clause License |

测试与构建工具包括 pytest、pytest-asyncio 和 setuptools；各依赖仍受其自身
许可证约束。项目未复制第三方 Agent Framework 或 Agent Loop 源代码。

## 项目文档

- `SPEC.md`：功能、架构、安全、机制与验收规范；
- `PLAN.md`：TDD 实现任务与完成状态；
- `SPEC_PROCESS.md`：Spec 形成过程和课程证据；
- `AGENT_LOG.md`：实现过程记录；
- `REFLECTION.md`：设计反思、主要贡献和限制；
- `docs/assignment_requirements.md`：课程要求的规范化基线；
- `docs/cold_start_validation.md`：独立冷启动审查证据。
