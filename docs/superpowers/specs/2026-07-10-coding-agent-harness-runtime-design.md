# Coding Agent Harness Runtime Design

Date: 2026-07-10

Status: draft for user review

Related documents:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-architecture-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tools-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-events-design.md`

## Purpose

This document specifies the first design pass for the `runtime/` module. It defines the responsibilities of `ReActRuntime`, `TurnCoordinator`, `Supervisor`, and `EventBus`.

The runtime module coordinates the ReAct loop. It does not own tool policy, model protocol details, context projection algorithms, or tool implementations.

## Core Decision

The MVP runtime is turn-coordinated, not fully asynchronous actor-driven.

```text
TurnCoordinator owns the main turn sequence.
EventBus supports hooks, projections, telemetry, and replay consumers.
```

This preserves a clear execution boundary while still allowing event-driven extension points.

## Runtime Responsibilities

`runtime/` owns:

- starting and resuming runs
- coordinating turns
- enforcing run and turn lifecycle state
- checking global stop conditions
- calling adjacent modules in the correct order
- emitting lifecycle events
- coordinating retry/continue/fail outcomes

`runtime/` does not own:

- model provider protocols
- prompt template rendering
- context projection strategy
- decision schema details
- tool registry internals
- governance policy rules
- tool execution internals
- tool-result summarization
- artifact storage
- memory storage
- goal satisfaction logic

## Key Components

### ReActRuntime

`ReActRuntime` is the public runtime entry point for starting or resuming a thread run.

Responsibilities:

- accept a run request
- resolve runtime dependencies
- create or resume run state
- invoke `TurnCoordinator` until stop condition
- return a run result

`ReActRuntime` should stay small. It should not become the place where every mechanism is implemented.

### TurnCoordinator

`TurnCoordinator` owns the ordered sequence for one ReAct turn.

It is the main orchestrator for:

```text
context -> model -> decision -> tool -> governance -> execution -> observation
```

It calls other modules through stable interfaces and records events around each step.

### Supervisor

`Supervisor` enforces runtime-level hard limits and lifecycle state.

It owns:

- max turns
- run timeout
- budget counters
- recursion/worker-thread depth limits
- run state
- turn state
- terminal-state checks
- loop detection hooks, if available

It does not decide whether a specific tool is dangerous. That belongs to `governance/`.

### EventBus

`EventBus` dispatches events to optional subscribers.

Uses:

- projections
- hooks
- telemetry
- eval listeners
- debug consumers

Non-goal:

- The MVP should not let arbitrary subscribers drive the main control flow.
- Tool execution must not happen merely because a subscriber saw a tool-related event.

## Runtime State Model

The runtime should distinguish these state machines.

### RunState

```text
created
running
waiting_approval
waiting_user
finishing
finished
failed
cancelled
budget_exceeded
```

### TurnState

```text
created
context_projected
model_called
decision_parsed
tool_resolved
policy_checked
executing_tool
observed
finished
failed
```

### Stop Reasons

```text
finish_tool
goal_satisfied
user_cancelled
budget_exceeded
max_turns_reached
approval_required
waiting_user
runtime_error
unrecoverable_tool_error
```

Some stop reasons are terminal for the run. Others pause the run.

## One Turn Flow

The default turn flow is:

```text
1. Supervisor checks run can continue.
2. Emit TurnStarted.
3. Ask context/ to project ContextWindow.
4. Emit ContextWindowProjected.
5. Ask model/ to create and send ModelRequest.
6. Emit ModelRequestCreated and ModelResponseReceived or ModelRequestFailed.
7. Ask decision/ to parse and validate response.
8. Emit DecisionParsed / DecisionValidated / DecisionInvalid.
9. If decision is invalid, use repair policy or record invalid-decision observation.
10. Resolve ToolCall through tools/ ToolRegistry.
11. Emit ToolResolved or ToolCallDenied.
12. Ask governance/ to evaluate visibility and execution policy.
13. Emit ToolVisibilityChecked and ToolExecutionPolicyEvaluated.
14. If approval is required, emit ApprovalRequired and pause run.
15. If denied, record denial observation and decide whether to continue.
16. Run pre-hooks through governance/.
17. Execute ApprovedToolCall through execution/.
18. Emit ToolCallExecuted and RawToolResultReceived or ToolExecutionFailed.
19. Ask tool_result/ to process raw output.
20. Emit ToolResultProcessed.
21. Record ObservationRecorded.
22. Ask context/ to append observation block.
23. Emit ContextBlockAppended.
24. Ask eval/ sensors if configured.
25. Supervisor determines next state.
26. Emit TurnFinished or TurnFailed.
```

This sequence can be optimized later, but the MVP should keep it explicit and testable.

## Finish Flow

`finish` is a tool.

Ordinary finish:

```text
finish ToolCall
 -> governance checks
 -> finish handler
 -> RunFinished
```

Goal-supervised finish:

```text
finish ToolCall
 -> governance checks
 -> GoalEvaluationRequested
 -> GoalSatisfied / GoalNotSatisfied / GoalNeedsClarification / GoalBlocked
```

If `GoalNotSatisfied`, runtime appends goal feedback through context and continues unless the supervisor detects a stop condition.

If `GoalNeedsClarification`, runtime pauses as `waiting_user`.

## Approval Flow

If governance returns `ApprovalRequired`, runtime must pause instead of executing.

Flow:

```text
ToolExecutionPolicyEvaluated(approval_required)
 -> ApprovalRequested
 -> RunState waiting_approval
```

When an approval input arrives through `ingress/`, runtime resumes the same thread/run or starts a resumed run according to the session/thread design.

The exact approval expiration model belongs to `governance/` and `session/`, but runtime must respect the paused state.

## Invalid Decision Flow

If the model response cannot be normalized into a valid `ToolCall`:

```text
DecisionInvalid
 -> optional DecisionRepairRequested
 -> DecisionRepaired or DecisionInvalid
```

If repair succeeds, the turn continues.

If repair fails, runtime records an observation describing the invalid decision and may continue to another turn if retry budget allows.

The runtime should not silently invent a tool call.

## Tool Denial Flow

If a tool call is denied:

```text
ToolCallDenied
 -> ObservationRecorded(reason=denial)
 -> ContextBlockAppended
 -> next turn or fail
```

Denials are useful feedback. The runtime should usually continue unless the denial indicates a terminal state.

Examples of terminal denial:

- run is no longer running
- thread is archived
- budget exceeded

Examples of non-terminal denial:

- tool not visible
- approval required
- dangerous command rejected
- invalid path

## Tool Failure Flow

Tool execution failure is not always a runtime failure.

Recoverable failures become observations:

- command non-zero exit code
- tests failed
- patch conflict
- file not found
- timeout within allowed recovery policy

Unrecoverable failures may fail the turn or run:

- event store write failed
- checkpoint restore failed
- invariant violation
- internal programming error

The exact classification belongs partly to `tool_result/`, `execution/`, and `eval/`.

## Event Emission Rules

Runtime should emit lifecycle events, but adjacent modules may emit their own facts.

Runtime-owned event families:

- `RunStarted`
- `RunFinished`
- `RunFailed`
- `RunCancelled`
- `RunBudgetExceeded`
- `TurnStarted`
- `TurnFinished`
- `TurnFailed`
- `TurnLimitReached`

Runtime may coordinate emission of cross-module events, but should not duplicate facts already emitted by the owning module.

## EventBus Rules

The MVP event bus should be simple.

Recommended behavior:

- synchronous in-process dispatch
- subscriber failures are captured as events or telemetry
- subscribers cannot execute tools directly
- subscribers cannot mutate already-written events
- event dispatch should not reorder the main turn sequence

Future versions may add async dispatch, but the MVP should prioritize testability.

## Supervisor Rules

The supervisor should check:

- max turns per run
- max wall-clock duration
- optional token/cost budget if telemetry supports it
- worker-thread depth
- whether the run is paused or terminal
- repeated identical invalid decisions, if easy to detect
- repeated no-progress loop, if easy to detect

MVP hard requirements:

- max turns
- terminal state enforcement
- no tool execution after terminal run state
- worker-thread depth limit interface

## Relationship To Other Modules

### context/

Runtime asks context to project a window and append observations. Runtime does not choose the final block selection algorithm.

### model/

Runtime asks model to complete a request. Runtime does not know provider-specific protocols.

### decision/

Runtime asks decision to parse, validate, and repair model output. Runtime does not parse model-specific JSON itself.

### tools/

Runtime resolves proposed `ToolCall`s through `ToolRegistry`. Runtime does not maintain separate action branches.

### governance/

Runtime asks governance whether a tool is visible, executable, denied, or approval-required. Runtime does not implement guardrail rules.

### execution/

Runtime sends only approved tool calls to execution.

### tool_result/

Runtime sends raw tool results to tool_result and receives processed observations.

### eval/

Runtime may ask eval sensors to run after observations. Replay eval can run outside normal runtime.

### goal/

Runtime invokes goal evaluation only when goal mode is enabled.

## Testing Requirements

Runtime must be testable with mock dependencies and no real LLM.

Tests should cover:

- one successful turn with a mock model and fake tool
- run stops when `finish` tool succeeds
- invalid decision triggers repair or invalid-decision observation
- hidden tool call is denied and not executed
- approval-required tool pauses run
- tool failure becomes observation when recoverable
- max turns stops the run
- no tool executes after run is finished
- goal mode intercepts finish and continues when goal is not satisfied
- event order for a successful tool call follows the expected lifecycle

## MVP Runtime API Shape

Exact Python signatures are deferred, but the runtime should expose concepts equivalent to:

```text
start_run(session_id, thread_id, input)
resume_run(run_id, input)
run_turn(run_id)
cancel_run(run_id)
```

The public API should not expose internal module sequencing details.

## Non-Goals For MVP

The runtime MVP should not implement:

- distributed actors
- remote workers
- async event queues
- speculative parallel tool calls
- multi-tool batching in one model response
- automatic thread reuse
- complex self-reflection loops

Multi-tool decisions can be designed later once single-tool turn semantics are stable.

## Open Questions For Adjacent Modules

These details require later module discussions:

- exact run resume semantics after approval
- exact correlation fields for approval resume with a new `run_id`
- decision repair retry limits
- whether model output can request multiple tool calls later
- exact loop detection strategy
- how eval sensors are configured by profile
- whether context append happens before or after eval sensors
- how terminal observations are represented

## Acceptance Criteria

This runtime design is accepted when:

- `TurnCoordinator` is accepted as the main MVP sequence owner
- runtime does not own policy details
- runtime does not own model protocol details
- runtime only executes approved tool calls
- event emission aligns with the `events/` design
- all runtime behavior can be tested with mocks and no real LLM
