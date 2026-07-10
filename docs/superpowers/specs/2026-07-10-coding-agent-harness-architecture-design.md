# Coding Agent Harness Architecture Design

Date: 2026-07-10

Status: draft for user review

## Purpose

This document captures the current architecture design for the AI4SE Coding Agent Harness project. It fixes the system shape, vocabulary, module boundaries, and major data flow before the detailed module specifications are written.

It intentionally does not finalize every module's internal API. Those details will be discussed and specified module by module after this architecture is accepted.

## Design Goal

Build a self-coded coding-agent harness kernel:

```text
Agent = LLM + Harness
```

The LLM provides step-level decisions. The harness provides the software engineering machinery around it:

- runtime loop
- context construction
- model abstraction
- decision validation
- tool dispatch
- governance and approval
- sandboxed execution
- tool-result processing
- feedback loop
- memory
- event replay
- evaluation

The delivered harness must not use an existing agent framework as its own runtime loop. Host coding agents and Superpowers may help develop the project, but the delivered kernel must be implemented in this repository.

## Core Architecture

The system is a:

```text
Session-managed, Thread-based, Event-sourced ReAct Coding Agent Harness
```

There is one core runtime:

```text
ReActRuntime
```

Different behaviors such as Coding, Plan, Review, Research, and Plan-and-Execute are not separate runtimes. They are `AgentProfile` configurations that inject prompts, tools, schemas, hooks, and policy presets into the same ReAct loop.

## Core Hierarchy

The project uses this hierarchy:

```text
Session -> Thread -> Run -> Turn -> Event
```

### Session

A `Session` is the user-facing workspace conversation. It can manage multiple threads and hold user-visible approval state.

### Thread

A `Thread` is an agent work trajectory. Threads are user-manageable and may be created, resumed, archived, forked, merged, or reused.

Subagent-style work is represented as a worker thread, not as a child session.

### Run

A `Run` is one start or resume execution of a thread.

### Turn

A `Turn` is one ReAct cycle:

```text
context -> model -> decision -> tool call -> observation
```

### Event

An `Event` is the smallest recorded fact. Events are persisted for replay, evaluation, debugging, and projections.

## Unified Tool Abstraction

`Tool` is the highest-level capability abstraction.

```text
Tool = anything the agent can call
ToolCall = one runtime invocation of a tool
ToolKind = category of tool
```

The runtime does not treat control actions, memory writes, thread spawning, or finish requests as separate top-level concepts. They are all tools.

Examples:

```text
read_file            -> workspace
search_text          -> workspace
git_status           -> workspace
apply_patch          -> edit
write_file           -> edit
rollback             -> edit
run_command          -> execution
run_tests            -> execution
ask_user             -> control
finish               -> control
update_plan          -> control
write_memory         -> memory
read_memory          -> memory
spawn_worker_thread  -> thread
merge_thread_result  -> thread
submit_goal          -> goal
evaluate_goal        -> goal
```

`Action` may appear as a lightweight implementation name for a parsed model intent, but it is not a core domain abstraction. The core runtime object is `ToolCall`.

## Tool Lifecycle

All capabilities follow one lifecycle:

```text
ModelResponse
 -> Decision parser
 -> ToolCall
 -> ToolRegistry
 -> Governance
 -> ApprovedToolCall
 -> Tool execution
 -> RawToolResult
 -> ToolResultProcessor
 -> Observation
 -> ContextLedger
 -> EventStore
```

This keeps the model menu, governance, event model, testing, and replay logic unified.

## Top-Level Runtime Flow

The main runtime flow is:

```text
User input
 -> Ingress
 -> Session/Thread resolved or created
 -> RunStarted
 -> TurnCoordinator
 -> ContextWindow projected
 -> ModelProvider called
 -> ModelResponse received
 -> Decision parsed and validated
 -> ToolCall resolved through ToolRegistry
 -> VisibilityPolicy evaluated
 -> ExecutionPolicy evaluated
 -> Hooks evaluated
 -> ApprovedToolCall executed
 -> RawToolResult received
 -> ToolResult processed
 -> Observation recorded
 -> ContextLedger appended
 -> EventStore appended
 -> next turn or finish
```

The MVP uses `TurnCoordinator` to preserve a clear turn boundary. The project may use an event bus for hooks, projections, telemetry, and replay, but the MVP should not become a fully asynchronous actor system where control flow is hard to reason about.

## Goal Mode

Goal mode is opt-in.

Normal runs can finish when the `finish` tool succeeds. If a user explicitly enables goal mode, `finish` becomes a proposal that must be checked by `GoalGovernor`.

Goal-supervised finish flow:

```text
finish ToolCall
 -> GoalEvaluationRequested
 -> GoalSatisfied / GoalNotSatisfied / GoalNeedsClarification / GoalBlocked
```

If the goal is not satisfied, the goal module appends feedback to context and the run continues. Normal runs do not pay this cost.

## Context And Prompt Separation

The project separates prompt assets from runtime context.

### prompts/

`prompts/` manages prompt templates and versions:

- system prompts
- profile prompts
- worker-thread prompts
- compression prompts
- decision repair prompts
- goal evaluation prompts

Prompt assets should have stable identifiers, versions, and content hashes.

### context/

`context/` manages runtime context:

- append-only `ContextLedger`
- `ContextBlock`
- `ContextWindow` projection
- checkpoints
- compression strategy
- cache policy

The `ContextLedger` is append-only. The `ContextWindow` is a projection sent to the model. Compression should append checkpoints rather than rewrite history.

## Events And Context Are Different

`EventStore` and `ContextLedger` are related but distinct.

```text
EventStore    = facts about what happened
ContextLedger = model-visible context blocks selected for reasoning
```

Events support replay and evaluation. Context supports model input construction and prompt-cache-friendly append-only behavior.

## Module Boundary Overview

### ingress/

Handles user messages, goal inputs, approval inputs, and external triggers. It resolves or creates the session and thread to receive the input.

### config/

Loads project rules, settings, profile defaults, permission defaults, and model configuration.

### session/

Owns user-facing session state and approval state. A session may contain many threads.

### thread/

Owns agent work trajectories. It manages thread lifecycle, worker threads, archive/resume behavior, merge behavior, and future reuse policy.

### runtime/

Owns `ReActRuntime`, `TurnCoordinator`, supervisor state, and runtime-level flow control. It coordinates a turn but does not own policy decisions.

### events/

Defines event envelopes, event types, event store interfaces, and JSONL replay.

### agent/

Defines `AgentProfile` and built-in profiles such as Coding, Plan, Review, and Research. Profiles inject behavior; they are not separate runtimes.

### prompts/

Owns prompt templates, rendering, versioning, and content hashing.

### context/

Owns append-only context ledgers, context blocks, context window projection, checkpointing, compression, and cache policy.

### model/

Owns model provider interfaces, mock provider, protocol adapters, model routing, streaming normalization, usage metrics, and cache metrics.

### decision/

Parses, validates, repairs, and normalizes model responses into `ToolCall` objects.

### tools/

Owns `Tool`, `ToolCall`, `ToolKind`, `ToolRegistry`, built-in tool metadata, and tool schemas.

`ToolRegistry` is the runtime's only capability entry point.

### governance/

Owns visibility policy, execution policy, approval flow, hook chain, trust rules, and deterministic guardrails.

Governance is the only place that decides whether a tool is visible or executable.

### execution/

Executes approved tool calls. It owns sandbox scope, process management, timeouts, workspace checkpoints, and raw command execution.

Execution does not decide whether a call is allowed.

### workspace/

Provides read/index/query services over the codebase:

- file tree
- text search
- git status
- diff summary
- future diagnostics and symbol index

This is an implementation domain behind tools, not a separate tool system.

### edit/

Provides file-change services:

- patch application
- write operations
- conflict detection
- formatting hooks
- rollback

This is an implementation domain behind tools, not a separate tool system.

### tool_result/

Processes raw tool output before it becomes an observation:

- redaction
- classification
- truncation
- summarization
- artifact extraction
- context projection

### artifact/

Stores durable large outputs by reference:

- diffs
- patches
- test logs
- terminal logs
- plans
- reports
- trace bundles

### memory/

Owns MVP memory behavior:

- scratchpad
- thread summary
- persistent memory interface

The MVP should not start with complex vector memory.

### goal/

Owns opt-in goal supervision:

- `GoalSpec`
- goal evaluation
- goal feedback
- clarification requests

### eval/

Owns replay evaluation, invariants, golden traces, and deterministic mechanism demonstrations.

### telemetry/

Owns runtime metrics and traces:

- trace identifiers
- latency
- token usage
- model usage
- cache hit metrics
- cost estimates

Telemetry does not affect business state.

## Implementation Domains Behind Tools

The system exposes tools through `ToolRegistry`. Internally, tool handlers delegate to implementation domains.

```text
ToolRegistry
  read_file      -> workspace service
  search_text    -> workspace service
  git_status     -> workspace service
  apply_patch    -> edit service
  write_file     -> edit service
  rollback       -> edit service
  run_command    -> execution service
  run_tests      -> execution service
  finish         -> control handler
  write_memory   -> memory service
  spawn_worker   -> thread service
```

This keeps runtime, governance, events, and tests centered on one capability model.

## Governance And Feedback As Main Contribution

The main contribution is:

```text
A deterministic governance and feedback kernel for coding-agent actions.
```

This means:

- tools have visibility policies
- tool calls have execution policies
- dangerous calls are denied or require approval
- tool execution is checkpointed when appropriate
- raw outputs are redacted, truncated, summarized, and converted into observations
- feedback sensors can drive the next turn
- replay invariants can prove no unauthorized call executed

The mechanism must be demonstrable under mock LLMs without network access.

Required deterministic demonstrations:

1. A dangerous tool call is intercepted.
2. An injected failure is converted into feedback and changes the next model-driven tool call.
3. A main-contribution behavior is replayed or checked through deterministic invariants.

## Software Engineering Patterns

The architecture intentionally uses common software engineering patterns.

### Facade

`ToolRegistry` is the facade for all agent-callable capabilities.

### Chain Of Responsibility

Used in:

- visibility policy chain
- execution policy chain
- hook chain
- tool-result processing pipeline

### Strategy

Used in:

- agent profiles
- context projection
- model routing
- retry behavior
- tool-result processing
- thread reuse policy

### State Machine

Used for:

- session state
- thread state
- run state
- turn state
- approval state

### Command

`ToolCall` and `ApprovedToolCall` represent command-like executable requests.

### Observer

The event bus supports hooks, projections, telemetry, and replay consumers.

### Ports And Adapters

Used for:

- model providers
- event stores
- artifact stores
- filesystem access
- process execution
- credential storage

### Event Sourcing

The `EventStore` persists facts for replay, evaluation, and projections.

## MVP Must Implement

The MVP must implement at least the following:

- `ingress/`: `UserMessageSubmitted`, `RunRequested`, optional `GoalSubmitted`
- `config/`: project rules and basic settings
- `session/`: one user session managing threads
- `thread/`: create, resume, archive
- `runtime/`: `ReActRuntime`, `TurnCoordinator`, supervisor limits
- `events/`: `EventEnvelope`, JSONL store, replay stream
- `agent/`: built-in Coding, Plan, Review, Research profiles
- `prompts/`: prompt registry, built-in prompts, version/hash metadata
- `context/`: append-only ledger, blocks, window projection, checkpoint interface
- `model/`: provider interface, mock provider, usage/cache metrics schema
- `decision/`: schema, validator, normalizer, repair interface
- `tools/`: tool registry, tool call model, tool kinds, built-in tools
- `governance/`: visibility policy, execution policy, approval states, hook interface
- `execution/`: local read/write/command execution, sandbox scope, timeout, checkpoint interface
- `tool_result/`: redaction, truncation, summary interface, observation projection
- `artifact/`: file-backed artifact store and references
- `workspace/`: file tree, search, git status, diff summary
- `edit/`: apply patch and rollback interface
- `memory/`: scratchpad and thread summary interface
- `goal/`: opt-in goal spec and governor interface
- `eval/`: replay invariants and golden trace test
- `telemetry/`: trace id, token, latency, cache hit fields

## Deferred Or Interface-Only In MVP

The MVP should not overbuild:

- real OpenAI/Anthropic providers beyond interface or optional adapter
- complex thread reuse
- full plugin marketplace
- remote MCP
- Docker sandbox
- LSP symbol index
- vector/RAG memory
- distributed actor runtime
- Web UI
- long-term memory database
- complex automatic goal repair
- complete hook trust sandbox

## Overdesign Constraints

The project should avoid these traps:

1. Do not turn `runtime/` into a fully asynchronous actor system for the MVP.
2. Do not automatically reuse threads until contamination risks are well specified.
3. Do not run `GoalGovernor` unless goal mode is explicitly enabled.
4. Do not build prompt A/B infrastructure; prompt version and hash metadata is enough.
5. Do not use complex artifact storage in the MVP; file-backed artifacts are enough.
6. Do not start with vector memory; scratchpad and summaries are enough.

## Open Details For Later Design

The following details still need module-level discussion before implementation planning:

- exact event names and payload schemas
- `Tool` and `ToolCall` Python data model
- built-in tool list and schemas
- dangerous command specifications
- path boundary rules
- approval state machine
- context block taxonomy
- prompt template metadata
- model response schema
- decision repair behavior
- tool-result processing pipeline order
- artifact storage layout
- thread merge semantics
- goal satisfaction criteria
- eval invariant list
- CLI command surface
- credential storage implementation
- distribution format

## Acceptance Of This Architecture

This architecture is accepted when:

- the user agrees that `Tool` is the top-level capability abstraction
- the user agrees that `ToolRegistry` is the only runtime capability entry point
- the user agrees that workspace/edit/execution are implementation domains behind tools
- the user agrees that the MVP is turn-coordinated rather than fully async actor-driven
- the user agrees that module internals will be specified later before implementation
