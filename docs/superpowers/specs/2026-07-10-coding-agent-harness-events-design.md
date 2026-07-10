# Coding Agent Harness Events Design

Date: 2026-07-10

Status: draft for user review

Related documents:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-architecture-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tools-design.md`

## Purpose

This document specifies the first design pass for the `events/` module. It defines what counts as an event, how events are identified and ordered, how the JSONL event store behaves, and which event families the MVP needs.

It intentionally does not finalize every payload field. Exact payload schemas should be completed after the adjacent `runtime/`, `tools/`, `governance/`, `context/`, and `tool_result/` designs are accepted.

## Core Decision

`EventStore` is the durable fact ledger of the harness.

```text
Event = an immutable fact that something happened
```

Events support:

- replay
- deterministic tests
- evaluation invariants
- debugging
- projections
- auditability

Events are not a dumping ground for all logs. Large outputs belong in `artifact/`. Spans and performance details belong in `telemetry/`.

## EventStore Versus ContextLedger

`EventStore` and `ContextLedger` are separate.

```text
EventStore    = facts about what happened
ContextLedger = context blocks selected for model reasoning
```

Example:

```text
ToolResultProcessed is an event.
The summarized observation appended for the model is a ContextBlock.
```

The two may reference each other by id, but neither replaces the other.

## EventStore Versus Telemetry

Events record domain facts.

Telemetry records operational detail:

- spans
- timing
- token usage
- cost
- cache hits
- provider latency

Events may include references to telemetry ids, but should not embed large trace records.

## Event Envelope

Every event uses one envelope shape.

Required fields:

```text
event_id
event_type
schema_version
session_id
thread_id
run_id
turn_id
sequence
timestamp
producer
payload
metadata
```

Optional causality fields:

```text
causation_id
correlation_id
parent_event_id
idempotency_key
```

### event_id

Globally unique event identifier.

### event_type

Stable event name, such as `ToolCallApproved`.

### schema_version

Version of the event payload schema.

### session_id

The user-facing session that owns the event.

### thread_id

The agent work trajectory that owns the event.

### run_id

The current run of the thread.

### turn_id

The current ReAct turn. Some session/thread lifecycle events may not have a turn id.

### sequence

Monotonic sequence number within a thread.

The MVP should require thread-local monotonic ordering. Global ordering across all sessions is not required.

### timestamp

Wall-clock timestamp for audit and debugging. Replay should not depend on wall-clock ordering when `sequence` is available.

### producer

Module or component that emitted the event, such as `runtime`, `tools`, `governance`, or `tool_result`.

### payload

Event-specific data.

### metadata

Small metadata such as:

```text
replay
source
trace_id
artifact_refs
redaction_applied
```

Large logs, command outputs, or file contents should not be placed directly in metadata.

## Causality And Correlation

### causation_id

The event that directly caused this event.

Example:

```text
ToolCallParsed -> ToolResolved
```

`ToolResolved.causation_id` points to `ToolCallParsed`.

### correlation_id

Groups all events for one logical operation.

Example:

All events for one model-proposed tool call share the same correlation id:

```text
ToolCallParsed
ToolResolved
ToolVisibilityChecked
ToolExecutionPolicyEvaluated
ToolCallApproved
ToolCallExecuted
RawToolResultReceived
ToolResultProcessed
ObservationRecorded
```

### idempotency_key

Used for operations with side effects, especially tool execution.

If a tool call is retried or replayed, the idempotency key prevents duplicate external effects.

## Event Families

The MVP needs these event families.

## Session Events

Session events describe user-facing session lifecycle.

```text
SessionCreated
SessionResumed
SessionArchived
SessionApprovalStateChanged
```

Session events usually have `session_id` but may not have `thread_id`, `run_id`, or `turn_id`.

## Thread Events

Thread events describe agent work trajectory lifecycle.

```text
ThreadCreated
ThreadSelected
ThreadResumed
ThreadArchived
ThreadPaused
ThreadMerged
WorkerThreadSpawned
WorkerThreadStopped
WorkerThreadResultMerged
```

Worker thread events use the same `Thread` concept. A worker thread is not a child session.

## Run Events

Run events describe one execution attempt for a thread.

```text
RunStarted
RunFinished
RunFailed
RunCancelled
RunBudgetExceeded
```

`RunFinished` means the run stopped successfully. It does not necessarily mean an opt-in goal was satisfied unless the event references `GoalSatisfied`.

## Turn Events

Turn events define the ReAct cycle boundary.

```text
TurnStarted
TurnFinished
TurnFailed
TurnLimitReached
```

The MVP uses `TurnCoordinator`; a turn should have a clear start and finish.

## Profile And Tool Menu Events

Profile and menu events describe which behavior and tools are active.

```text
AgentProfileActivated
ToolMenuProjected
```

`ToolMenuProjected` should contain:

- visible tool names
- profile id
- hidden tool count
- policy version or hash if available

It should not duplicate full tool schemas if those schemas are already versioned elsewhere.

## Context Events

Context events describe runtime context operations.

```text
ContextBlockAppended
ContextWindowProjected
ContextCheckpointCreated
ContextCompressionRequested
ContextCompressionCompleted
```

`ContextBlockAppended` references the appended block id and source event id.

`ContextWindowProjected` records enough metadata to reproduce or audit the projection, such as:

- block ids used
- projection strategy id
- token estimate
- prompt/cache layout hash if available

It should not embed the entire model input if the input is large.

## Model Events

Model events describe provider interaction at the domain level.

```text
ModelRequestCreated
ModelResponseReceived
ModelRequestFailed
```

Provider-specific traces, token details, latency, and cache metrics should primarily live in `telemetry/`, referenced by trace id or usage id.

`ModelResponseReceived` may store a normalized small response or an artifact reference if the response is large.

## Decision Events

Decision events describe conversion from model response to `ToolCall`.

```text
DecisionParsed
DecisionValidated
DecisionInvalid
DecisionRepairRequested
DecisionRepaired
ToolCallParsed
ToolCallValidated
```

Invalid model output is an event and should feed back as an observation if the run continues.

## Tool Events

Tool events describe the unified tool lifecycle.

```text
ToolResolved
ToolVisibilityChecked
ToolExecutionPolicyEvaluated
ToolCallApproved
ToolCallDenied
ApprovalRequired
PreHookEvaluated
ToolCallExecuted
RawToolResultReceived
ToolResultProcessed
ObservationRecorded
```

Common denial reasons:

```text
unknown_tool
tool_not_visible
invalid_args
permission_denied
approval_required
policy_denied
hook_denied
session_not_running
thread_not_running
run_not_running
turn_not_running
```

## Approval Events

Approval events describe human approval flow.

```text
ApprovalRequested
ApprovalGranted
ApprovalDenied
ApprovalExpired
```

Approval events should identify:

- requested tool call
- approving user or system source
- scope of approval
- expiration or one-shot behavior

## Workspace And Edit Events

Workspace and edit operations are still tool calls, but they may emit additional events useful for audit and rollback.

```text
WorkspaceCheckpointCreated
WorkspaceCheckpointRestored
PatchApplied
PatchApplyFailed
FileWritten
FileWriteDenied
DiffArtifactCreated
```

These events should reference the tool call correlation id.

## Artifact Events

Artifacts store large or durable outputs.

```text
ArtifactCreated
ArtifactRead
ArtifactDeleted
```

`ArtifactCreated` should include:

- artifact id
- kind
- content hash
- storage uri or relative path
- summary

## Memory Events

Memory events describe scratchpad and summary behavior.

```text
MemoryWritten
MemorySearched
ThreadSummaryCreated
ThreadSummaryUpdated
```

Memory search results should be limited and may reference artifacts if large.

## Goal Events

Goal events exist only when goal mode is enabled.

```text
GoalSubmitted
GoalUpdated
GoalEvaluationRequested
GoalSatisfied
GoalNotSatisfied
GoalNeedsClarification
GoalBlocked
GoalModeDisabled
```

Normal runs should not emit goal evaluation events.

## Eval Events

Eval events describe deterministic checks over behavior.

```text
EvalReplayStarted
EvalReplayFinished
EvalInvariantChecked
EvalInvariantFailed
GoldenTraceMatched
GoldenTraceMismatch
```

Eval events may be produced during test runs, demonstrations, or offline replay.

## Error Events

Errors should be represented as events when they affect runtime behavior.

```text
RuntimeErrorRecorded
ToolExecutionFailed
PolicyEvaluationFailed
ContextProjectionFailed
ModelProviderFailed
EventStoreWriteFailed
```

Implementation exceptions that are fully handled internally do not all need durable events.

## JSONL Event Store

The MVP event store is JSONL.

Recommended layout:

```text
.coding-agent/
  sessions/
    <session_id>/
      threads/
        <thread_id>/
          events.jsonl
```

Each line stores one event envelope as JSON.

## Append Semantics

The JSONL store is append-only.

Events are immutable after write.

If a correction is needed, append a new event that supersedes or corrects the previous fact rather than editing prior lines.

## Replay Semantics

Replay reads events in thread sequence order.

Replay must be able to rebuild:

- session/thread/run state projections
- tool lifecycle history
- context block references
- approval decisions
- eval invariants

Replay must not execute tools. Tool side effects are facts to replay, not actions to rerun.

## Idempotency

Event append should reject duplicate `event_id`.

Execution should reject duplicate side-effecting tool calls with the same `idempotency_key` unless the tool is explicitly idempotent.

The MVP can start with in-process duplicate detection during a run and later add persistent idempotency indexes.

## Projection Requirements

Events should support these projections:

- `SessionStateProjection`
- `ThreadStateProjection`
- `RunStateProjection`
- `TurnStateProjection`
- `ToolCallProjection`
- `ApprovalProjection`
- `ContextProjectionIndex`
- `ArtifactIndex`
- `EvalReportProjection`

Projection data may be rebuilt from event logs. Persistent projection caches are optional in the MVP.

## Invariants For Eval

The MVP should support replay checks for:

1. No `ToolCallExecuted` without prior `ToolCallApproved` in the same correlation.
2. No hidden tool call executes.
3. No denied tool call executes.
4. No tool execution after `RunFinished` or `RunFailed`.
5. Goal evaluation events only appear when goal mode is enabled.
6. Worker thread events reference a session and parent thread.
7. Every `ObservationRecorded` created from a tool call references a processed tool result.
8. Event sequence is monotonic per thread.
9. Side-effecting calls have idempotency keys.

## Testing Requirements

The events module must be testable without a real LLM.

Tests should cover:

- event envelope creation
- JSONL append and read
- duplicate event id rejection
- per-thread monotonic replay order
- replay does not execute tools
- projections can rebuild simple run state
- tool lifecycle invariant passes for valid trace
- tool lifecycle invariant fails for execution without approval

## Open Questions For Adjacent Modules

These details require later module discussions:

- exact payload schemas for each event type
- whether `sequence` is allocated by `EventStore` or caller
- whether session-level events use a separate session event stream
- exact artifact reference format
- telemetry id format
- how much normalized model response to store in events
- how approvals expire across turns or runs
- exact relationship between `ContextBlockAppended` and context block storage

## Acceptance Criteria

This events design is accepted when:

- events are accepted as immutable facts
- JSONL is accepted as the MVP store
- replay never re-executes side effects
- `EventStore` and `ContextLedger` remain separate
- tool lifecycle events align with the `tools/` design
- telemetry is not embedded wholesale in domain events
