# Coding Agent Harness Memory, Goal, Eval, And Telemetry Design

Date: 2026-07-10

Status: draft for user review

Related documents:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-architecture-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-events-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-runtime-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-session-thread-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-context-prompts-agent-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-model-decision-design.md`

## Purpose

This document specifies the first design pass for `memory/`, `goal/`, `eval/`, and `telemetry/`.

These modules are grouped because they are support systems around the main ReAct loop:

```text
memory/     remembers useful working information
goal/       optionally supervises progress toward a user-declared goal
eval/       verifies behavior through replay and golden traces
telemetry/  records operational metrics and cache behavior
```

They should strengthen the harness without turning the MVP into a large platform.

## Core Decisions

1. Memory starts as scratchpad plus summaries, not a long-term vector database.
2. Goal mode is opt-in only.
3. Ordinary runs do not invoke `GoalGovernor`.
4. `finish` in goal mode triggers goal evaluation before terminal completion.
5. Eval is based on deterministic replay invariants and golden traces.
6. Telemetry records measurements; it does not drive runtime control flow in the MVP.
7. These modules consume events and context but should not become alternative runtimes.

## memory/ Responsibilities

`memory/` owns:

- scratchpad memory interface
- session summary interface
- thread summary interface
- memory search over MVP memory records
- memory write validation
- memory scope metadata
- memory result shaping for context projection

`memory/` does not own:

- vector/RAG database
- context projection ordering
- event persistence
- model provider calls
- tool approval policy
- goal satisfaction logic

## goal/ Responsibilities

`goal/` owns:

- opt-in `GoalSpec`
- goal lifecycle state
- `GoalGovernor`
- finish-attempt evaluation
- goal feedback generation interface
- continuation decision after unsatisfied finish
- goal budget and stop-condition metadata

`goal/` does not own:

- normal run completion outside goal mode
- user session lifecycle
- tool execution
- general runtime loop
- model provider adaptation
- long-term task management outside the active goal

## eval/ Responsibilities

`eval/` owns:

- replay invariants
- golden trace tests
- deterministic fixture scenarios
- event-stream validators
- policy invariant checks
- context projection invariant checks
- no-side-effect replay checks

`eval/` does not own:

- runtime production control flow
- event store persistence
- model provider implementation
- tool handler behavior
- telemetry storage

## telemetry/ Responsibilities

`telemetry/` owns:

- trace id model
- span or phase timing records
- token usage metrics
- cache metrics
- model latency metrics
- tool latency metrics
- retry counters
- outcome tags
- lightweight export interface

`telemetry/` does not own:

- event sourcing
- replay semantics
- context construction
- model routing decisions in the MVP
- policy decisions
- user-facing memory

## Memory Model

The MVP memory model has three scopes:

```text
scratchpad
thread_summary
session_summary
```

### scratchpad

Scratchpad memory stores working notes that the agent or system can use later in the same session or thread.

Examples:

- project conventions noticed during inspection
- user preferences for this project
- known pending tasks
- important file paths

### thread_summary

Thread summary stores condensed progress for one thread.

Examples:

- what was attempted
- what changed
- open issues
- next recommended step

### session_summary

Session summary stores coarse user-facing continuity across threads in one session.

Examples:

- active project focus
- current design decisions
- approved module boundaries

Long-term cross-session memory is deferred.

## Memory Record

Recommended fields:

```text
memory_id
scope
session_id
thread_id
content
tags
source
created_at
updated_at
hash
metadata
```

Memory records should be deterministic and inspectable.

## Memory Tools

The `memory/` domain backs:

```text
write_memory(scope, content, tags=None)
search_memory(query, scope=None, max_results=None)
summarize_thread(thread_id=None)
```

Visibility is governed by profile and policy.

Memory tools may be hidden in profiles that do not need them.

## Memory And Context

Memory search returns candidate memory records.

`context/` decides which memory results enter a `ContextWindow`.

This keeps memory retrieval separate from model-input assembly.

## Goal Mode

Goal mode must be explicitly started.

Entry can come from:

```text
GoalSubmitted ingress event
submit_goal tool if visible
explicit run request with goal mode enabled
```

Normal user messages do not automatically create goal mode.

## GoalSpec

Recommended fields:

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
```

`success_criteria` may be simple text in the MVP.

Complex formal acceptance tests are deferred.

## Goal State

Suggested lifecycle:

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

The runtime may pause or continue based on goal decisions.

## GoalGovernor

`GoalGovernor` evaluates finish attempts in goal mode.

Input:

```text
GoalSpec
latest finish ToolCall
thread state
context summary
recent observations
budget state
```

Output:

```text
GoalDecision
```

Possible decisions:

```text
satisfied
not_satisfied_continue
needs_clarification
blocked
budget_exceeded
```

If the decision is `not_satisfied_continue`, the runtime appends goal feedback into context and continues.

## Goal Feedback

Goal feedback should be explicit and bounded.

Recommended shape:

```text
goal_id
decision
reason
missing_criteria
suggested_next_focus
created_at
metadata
```

It becomes a `goal_feedback` context block through runtime.

## Goal Mode Stop Conditions

Goal mode must respect supervisor limits.

The goal loop cannot continue forever.

Stop conditions include:

- goal satisfied
- user cancellation
- max turns reached
- runtime timeout
- budget exceeded
- needs clarification
- repeated blocked state

The exact blocked threshold belongs to implementation planning.

## Eval Philosophy

Eval should verify the harness mechanisms, not LLM intelligence.

The core test model is:

```text
scripted mock model
deterministic tool fixtures
JSONL event stream
replay invariant checks
```

This matches the assignment requirement that mechanisms be testable without network access.

## Golden Trace

A golden trace is an expected event sequence for a scenario.

Example scenario:

```text
User asks for a small code change.
Mock model calls read_file.
Mock model calls apply_patch.
Mock model calls run_command with purpose=test.
Mock model calls finish.
```

The golden trace should verify:

- event ordering
- policy checks
- context block append
- tool result processing
- no unexpected side effects during replay

## Replay Invariants

Important invariants:

- replay does not re-run tools
- hidden tools never execute
- denied tools never execute
- approval-required calls pause before execution
- context ledger append order is preserved
- summary checkpoints do not delete ledger history
- one `ToolCall` per turn in MVP
- raw tool results are not appended directly to context
- model cache metrics can be unknown without breaking
- goal governor runs only in goal mode

## Telemetry Model

Telemetry should record operational facts that help debug and measure the harness.

Recommended fields:

```text
trace_id
span_id
parent_span_id
session_id
thread_id
run_id
turn_id
phase
started_at
ended_at
duration_ms
provider
model
input_tokens
output_tokens
cached_input_tokens
cache_write_tokens
cache_hit_ratio
tool_name
status
error_type
metadata
```

Missing provider cache metrics should be represented as `unknown`, not zero.

## Telemetry Versus Events

Events are authoritative facts for replay.

Telemetry is measurement data for diagnostics.

They may reference each other:

```text
EventEnvelope.metadata.telemetry_span_id
TelemetryRecord.event_id
```

Replay should not depend on telemetry.

## Metrics To Track In MVP

The MVP should track:

- model latency
- tool latency
- token usage
- cache usage fields
- retry count
- turn count
- run outcome
- policy outcome
- truncation/redaction count

This is enough for explaining cache-first design and debugging agent loops.

## Relationship To tools/

Memory and goal capabilities are exposed as tools:

```text
write_memory
search_memory
summarize_thread
submit_goal
evaluate_goal
```

They still pass through `ToolRegistry`, governance, execution, and tool-result processing.

## Relationship To runtime/

Runtime coordinates when these modules are called.

Examples:

- runtime invokes goal evaluation after `finish` in goal mode
- runtime records eval hooks after turns if configured
- runtime attaches telemetry spans to phases
- runtime appends memory or goal observations through context

These modules do not own the main ReAct loop.

## Relationship To context/

Memory and goal outputs become context blocks only through runtime.

Telemetry does not enter model context by default.

Eval may inspect context projections but does not mutate them.

## Relationship To events/

These modules should produce or coordinate facts such as:

```text
MemoryWritten
MemorySearched
ThreadSummarized
GoalSubmitted
GoalEvaluationRequested
GoalSatisfied
GoalNotSatisfied
GoalNeedsClarification
GoalBlocked
EvalReplayStarted
EvalReplayFinished
EvalInvariantFailed
TelemetrySpanRecorded
```

Events remain the replay source of truth.

## MVP Requirements

The MVP must implement:

- scratchpad memory interface
- session summary interface
- thread summary interface
- memory search interface
- memory tools backing handlers
- opt-in `GoalSpec`
- `GoalGovernor` interface
- finish-attempt goal evaluation interface
- goal feedback context block shape
- replay invariant definitions
- golden trace fixture format
- telemetry record schema
- token/cache/latency fields

The MVP may defer:

- vector/RAG memory
- long-term memory database
- semantic memory ranking
- complex automatic goal repair
- model-graded goal evaluation
- distributed tracing backend
- metrics dashboard
- statistical eval suite
- production observability export

## Testing Requirements

Memory, goal, eval, and telemetry behavior must be testable without real LLMs.

Tests should cover:

- memory write creates scoped memory record
- memory search returns bounded deterministic results
- thread summary can be stored and retrieved
- ordinary run does not invoke goal governor
- goal mode finish invokes goal governor
- unsatisfied goal appends feedback and continues when budget allows
- goal needing clarification pauses the run
- golden trace verifies expected event order
- replay does not execute tools
- invariant failure is reported with event location
- telemetry records model tokens when present
- cache metrics can be unknown
- latency fields are recorded for model and tool phases

## Open Questions For Adjacent Modules

These details require later module discussions:

- exact memory storage location
- exact summary generation strategy
- whether memory writes require approval by default
- exact goal start API
- exact goal success criteria format
- exact golden trace file format
- telemetry export format
- whether telemetry records are stored in event metadata or a sidecar file

## Acceptance Criteria

This memory/goal/eval/telemetry design is accepted when:

- memory remains lightweight in the MVP
- goal mode is explicit and opt-in
- normal runs do not evaluate goals
- goal-supervised finish can continue with feedback
- eval focuses on deterministic mechanism tests
- telemetry captures tokens, latency, and cache fields without controlling runtime
- all model-facing effects still flow through context blocks
