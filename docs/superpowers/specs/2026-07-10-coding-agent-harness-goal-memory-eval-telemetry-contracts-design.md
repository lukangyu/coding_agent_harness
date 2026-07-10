# Coding Agent Harness Goal, Memory, Eval, And Telemetry Contracts Design

Date: 2026-07-10

Status: draft for user review

Related documents:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-memory-goal-eval-telemetry-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-core-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-event-payload-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-context-prompt-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-runtime-design.md`

## Purpose

This document specifies detailed contracts for `goal/`, `memory/`, `eval/`, and `telemetry/`.

These modules support the ReAct loop without becoming alternative runtimes:

```text
memory   -> lightweight scratchpad and summaries
goal     -> explicit opt-in goal supervision
eval     -> deterministic replay and golden trace checks
telemetry -> sidecar measurements for diagnostics
```

## Core Decisions

1. Memory is file-backed and lightweight in the MVP.
2. Memory scopes are `scratchpad`, `thread_summary`, and `session_summary`.
3. Goal mode is explicit and opt-in.
4. Ordinary runs do not invoke `GoalGovernor`.
5. `finish` in goal mode triggers goal evaluation before terminal completion.
6. Goal criteria are text or text-list in the MVP.
7. Eval validates mechanisms with replay and golden traces, not model intelligence.
8. Telemetry is stored as sidecar JSONL and does not drive runtime control flow.

## MemoryStore Contract

MVP storage:

```text
.coding-agent/
  memory/
    memory.jsonl
```

Required behavior:

```text
write(record) -> MemoryRecord
search(query, scope=None, max_results=None) -> list[MemoryRecord]
get(memory_id) -> MemoryRecord | not_found
list(scope=None, thread_id=None, session_id=None) -> list[MemoryRecord]
```

Rules:

- storage is deterministic and inspectable
- no vector database in MVP
- records are JSON serializable
- search is simple deterministic text/tag matching
- context decides which memory records enter `ContextWindow`

## MemoryRecord Contract

Core fields are defined in core contracts.

Additional rules:

- `scope` is required
- `content` is bounded
- `hash` covers normalized content
- `tags` are optional strings
- `thread_id` is required for `scratchpad` and `thread_summary`
- `session_id` is required for all records

MVP scopes:

```text
scratchpad
thread_summary
session_summary
```

## MemorySearchQuery Contract

Recommended fields:

```text
query
scope
session_id
thread_id
tags
max_results
metadata
```

MVP search behavior:

```text
case-insensitive substring match over content and tags
deterministic ordering by updated_at then memory_id
bounded result count
```

Semantic ranking is deferred.

## Memory Tool Contracts

### write_memory

Input:

```text
scope
content
tags
```

Result:

```text
memory_id
scope
content_hash
tags
```

Memory writes require governance like any other tool. MVP default may require approval for durable session-level writes.

### search_memory

Input:

```text
query
scope
max_results
```

Result:

```text
returned_memory_ids
result_count
truncated
```

### summarize_thread

Input:

```text
thread_id
source_range
```

Result:

```text
summary_memory_id
covered_event_range
summary_hash
```

MVP summary generation can use deterministic mock summaries in tests.

## GoalSpec Contract

Core fields are defined in core contracts.

MVP success criteria format:

```text
text
text_list
```

Recommended normalized fields:

```text
goal_id
objective
success_criteria
constraints
max_turns
max_runtime_seconds
budget
created_by
session_id
thread_id
created_at
metadata
schema_version
```

Structured executable acceptance tests are deferred.

## Goal Start Contract

Goal mode starts only through explicit input:

```text
GoalSubmitted ingress event
RunRequested(goal_mode_enabled=true, goal_id=...)
submit_goal tool when visible
```

Normal user messages do not start goal mode.

`GoalSubmitted` should create a `GoalSpec` and associate it with a thread.

## GoalState Contract

MVP states:

```text
created
active
evaluating
satisfied
not_satisfied
needs_clarification
blocked
cancelled
budget_exceeded
```

Goal state is separate from run state.

## GoalGovernor Contract

Required behavior:

```text
evaluate(input) -> GoalDecision
```

Input:

```text
goal_spec
finish_tool_call
thread_projection
recent_observations
context_summary
budget_state
attempt
```

Goal governor runs only when goal mode is active and the agent attempts `finish`.

## GoalDecision Contract

Recommended fields:

```text
goal_id
decision
reason
missing_criteria
satisfied_criteria
feedback
question
continue_allowed
created_at
metadata
schema_version
```

Decision values:

```text
satisfied
not_satisfied_continue
needs_clarification
blocked
budget_exceeded
```

## GoalFeedback Contract

Goal feedback becomes a context block through runtime.

Recommended fields:

```text
goal_id
decision
reason
missing_criteria
suggested_next_focus
context_block_id
```

Feedback must be bounded and model-visible.

## Goal Stop Contract

Goal mode stops when:

- goal is satisfied
- user cancels
- max turns reached
- runtime timeout
- budget exceeded
- clarification is needed
- blocked threshold is reached

MVP blocked threshold:

```text
3 repeated blocked evaluations
```

## EvalReplay Contract

Required behavior:

```text
replay(event_stream, options) -> ReplayResult
```

Rules:

- replay reads events in sequence order
- replay never executes tools
- replay can rebuild projections
- replay can run invariants
- replay can compare against golden traces

## ReplayResult Contract

Recommended fields:

```text
replay_id
source_event_stream
start_sequence
end_sequence
status
checked_invariant_count
failed_invariant_count
failures
duration_ms
metadata
schema_version
```

## Invariant Contract

Recommended fields:

```text
invariant_id
description
severity
check_name
enabled
metadata
```

MVP invariants:

- no tool execution without approval
- hidden tools do not execute
- denied tools do not execute
- replay does not execute side effects
- context ledger sequence is append-only
- one `ToolCall` per turn
- raw tool results are not context blocks
- goal governor events appear only in goal mode
- approval-required calls pause before execution

## GoldenTrace Contract

MVP format:

```text
JSON fixture
```

Recommended path:

```text
tests/golden_traces/*.json
```

Recommended fields:

```text
golden_trace_id
description
input_fixture
expected_event_types
payload_assertions
forbidden_event_types
metadata
schema_version
```

`payload_assertions` should be selective, not full event snapshots.

## GoldenTraceResult Contract

Recommended fields:

```text
golden_trace_id
replay_id
status
matched_event_count
mismatches
metadata
```

Status values:

```text
matched
mismatch
invalid_fixture
```

## TelemetryStore Contract

MVP storage:

```text
.coding-agent/
  telemetry/
    telemetry.jsonl
```

Required behavior:

```text
record(span) -> TelemetryRecord
list(trace_id=None, run_id=None) -> list[TelemetryRecord]
```

Telemetry is sidecar data. Events may reference `telemetry_span_id`.

Replay must not depend on telemetry records.

## TelemetryRecord Contract

Core fields are defined in core contracts.

Additional rules:

- unknown token/cache metrics are explicit `unknown`
- span ids are stable enough for event references
- telemetry records are JSON serializable
- no raw tool output in telemetry
- no provider SDK objects in telemetry

## Telemetry Phase Values

MVP phases:

```text
context_projection
model_request
decision_parse
decision_validate
governance_policy
tool_execution
tool_result_processing
context_append
goal_evaluation
eval_replay
```

## Metrics Contract

MVP metrics:

```text
duration_ms
input_tokens
output_tokens
cached_input_tokens
cache_write_tokens
cache_hit_ratio
retry_count
turn_count
tool_name
status
error_type
```

Missing provider metrics:

```text
unknown
```

Do not use zero unless the provider explicitly reports zero.

## Events Required By This Contract

Required or coordinated events:

```text
MemoryWritten
MemorySearched
ThreadSummaryCreated
ThreadSummaryUpdated
GoalSubmitted
GoalEvaluationRequested
GoalSatisfied
GoalNotSatisfied
GoalNeedsClarification
GoalBlocked
EvalReplayStarted
EvalReplayFinished
EvalInvariantChecked
EvalInvariantFailed
GoldenTraceMatched
GoldenTraceMismatch
TelemetrySpanRecorded
```

Payload shapes are defined in the event payload contracts document.

## Relationship To Context

Memory and goal outputs become context only through runtime appending context blocks.

Telemetry does not enter model context by default.

Eval inspects context projections but does not mutate them.

## Relationship To Runtime

Runtime coordinates:

- invoking goal evaluation after `finish` in goal mode
- appending goal feedback
- recording telemetry spans around phases
- invoking eval hooks during tests or replay

These modules do not own the main loop.

## MVP Requirements

The MVP must implement contracts for:

- `MemoryStore`
- `MemoryRecord`
- `MemorySearchQuery`
- memory tool results
- `GoalSpec`
- `GoalState`
- `GoalGovernor`
- `GoalDecision`
- `GoalFeedback`
- goal stop rules
- `EvalReplay`
- `ReplayResult`
- invariants
- `GoldenTrace`
- `GoldenTraceResult`
- `TelemetryStore`
- `TelemetryRecord`
- telemetry phase values

The MVP may defer:

- vector/RAG memory
- cross-session long-term memory database
- semantic memory ranking
- model-graded goal evaluation
- executable goal criteria
- statistical eval suite
- production telemetry exporter
- metrics dashboard

## Testing Requirements

Goal/memory/eval/telemetry contract tests should cover:

- memory write/read/search is deterministic
- memory search is bounded
- thread summary writes a `thread_summary` memory record
- normal run does not invoke `GoalGovernor`
- goal mode finish invokes `GoalGovernor`
- unsatisfied goal appends bounded feedback and continues when allowed
- clarification goal decision pauses for user input
- blocked threshold stops goal mode
- replay does not execute tools
- invariant failure points to event id and sequence
- golden trace matches expected event types
- golden trace mismatch reports expected and actual
- telemetry sidecar records spans
- telemetry unknown metrics are `unknown`, not zero
- events reference telemetry span ids without embedding full telemetry

## Open Questions For Implementation Planning

These details can be finalized during implementation planning:

- exact memory JSONL record path
- exact summary generation fixture format
- exact memory approval defaults by scope
- exact goal spec file or event storage form
- exact golden trace assertion syntax
- exact telemetry id prefix
- exact blocked threshold configurability

## Acceptance Criteria

This goal/memory/eval/telemetry contracts design is accepted when:

- memory remains lightweight and file-backed
- goal mode is explicit and opt-in
- ordinary runs do not evaluate goals
- goal feedback flows through context blocks
- eval is deterministic and replay-based
- telemetry is sidecar diagnostic data
- no contract requires real LLMs or network access
