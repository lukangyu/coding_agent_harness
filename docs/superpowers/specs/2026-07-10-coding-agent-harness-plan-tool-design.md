# Coding Agent Harness Plan Tool Design

Date: 2026-07-10

Status: design draft for incremental implementation

Related documents:

- `SPEC.md`
- `PLAN.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tools-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-context-prompt-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-runtime-design.md`

## Purpose

This document specifies the next coding-agent capability: a model-callable planning tool.

The feature lets the agent maintain a compact, structured task plan during long coding runs. It improves resumability, context compression, and human inspectability without adding a second runtime or a heavyweight workflow engine.

## Problem

The harness already supports a sequential ReAct loop, tools, observations, memory, worker threads, goal supervision, and runtime state projection. However, long coding tasks still need an explicit way to preserve the agent's current work plan.

Without a structured plan, the model must infer progress from prior messages, tool results, and summaries. That is fragile after context compression and makes it harder to explain why the agent chose the next step.

## Design Decision

Add planning as a normal unified tool:

```text
Tool name: update_plan
ToolKind: control
Handler owner: execution/runtime support code through the existing dispatcher path
Persistent source of truth: ContextLedger blocks
Projection surface: ContextWindow and runtime state summary
```

Planning is not a new top-level module in the MVP. The capability belongs to the existing tool lifecycle:

```text
decision -> tools -> governance -> execution -> tool_result -> context/events/telemetry
```

The plan state should be recoverable from append-only context blocks and events. No mutable hidden global plan should become a second source of truth.

## Alternatives Considered

### Option A: Store plan only in memory

This is simple, but it makes planning look like scratchpad memory instead of run-critical state. It also makes replay and compression less clear.

Rejected for MVP.

### Option B: Add a dedicated planning module

This would make the boundary explicit, but it is too heavy for the current project. The feature can be explained through the existing Tool, ContextLedger, EventStore, and runtime state projection.

Deferred until the plan model becomes complex enough to deserve its own module.

### Option C: Implement `update_plan` as a control tool

This keeps the architecture small and consistent. The agent sees planning as one of its normal callable capabilities. Governance, events, telemetry, tests, and observations stay unified.

Chosen for MVP.

## Tool Contract

MVP tool:

```text
update_plan(items)
```

Suggested input shape:

```json
{
  "items": [
    {"step": "Inspect current design docs", "status": "completed"},
    {"step": "Write failing tests", "status": "in_progress"},
    {"step": "Implement handler", "status": "pending"}
  ]
}
```

Valid statuses:

```text
pending
in_progress
completed
blocked
```

Rules:

- `items` must be a non-empty list.
- Each item needs a non-empty `step` and a valid `status`.
- At most one item may be `in_progress`.
- The tool replaces the current visible plan with the submitted ordered list.
- The tool result returns a concise plan summary, not a verbose echo of hidden state.

## Context Design

Each successful `update_plan` call appends a model-visible `ContextBlock`:

```text
source: tool_result
kind: plan_update
content: compact structured plan summary
```

The block is append-only. Older plan blocks remain in history. Projection may include only the latest plan block to keep context compact and cache-friendly.

Compression prompts should preserve the latest unresolved plan state:

```text
pending items
in-progress item
blocked item and reason when present
completed items only when needed for continuity
```

## Runtime Behavior

Runtime does not become a workflow engine. It only coordinates the normal tool chain.

Expected lifecycle:

1. Model calls `update_plan`.
2. Decision parser validates the call shape enough to produce `ToolCall`.
3. `ToolRegistry` resolves the tool and validates schema.
4. Governance approves by default because the tool has no external side effect.
5. Execution records the new plan as a raw result.
6. Tool result processing emits a compact observation.
7. Context ledger appends the observation.
8. Runtime state projection may store the latest plan summary for CLI inspection.

## Relationship To Goal Mode

Goal mode may use the plan, but it does not own the plan.

Ordinary coding, plan, review, and research profiles may use `update_plan` when visible. Goal mode can additionally use the latest plan state to decide whether a stopped run has unresolved work, but explicit goal success still belongs to `GoalGovernor`.

## Visibility Policy

Recommended default visibility:

```text
Coding profile: visible
Plan profile: visible
Review profile: visible when reviewing multi-step changes
Research profile: visible when doing multi-step investigation
Goal mode: visible
```

The feature should remain controlled by the same `tools.visible` config override used by other tools.

## Event And Telemetry Requirements

The existing event chain should record:

- tool call requested
- policy decision
- tool execution result
- observation appended

Telemetry should record the tool span like any other tool. No special telemetry schema is required for MVP.

## Testing Plan

Add tests before implementation:

1. Unit test that `ToolRegistry` exposes `update_plan` as `ToolKind.CONTROL`.
2. Unit test that invalid plan input is rejected before execution.
3. Unit test that dispatcher/runtime handler returns a compact plan observation.
4. Integration test that ReAct runtime executes `update_plan`, appends the latest plan observation, and then finishes.
5. Integration test that two plan updates keep the latest plan visible without breaking append-only history.

## Non-Goals

MVP does not implement:

- automatic decomposition
- model-independent task scheduling
- Gantt-style planning
- persistent project management database
- plan merging across worker threads
- autonomous goal continuation based only on plan state

## Implementation Placement

Expected implementation files:

```text
src/coding_agent_harness/tools/registry.py
src/coding_agent_harness/execution/dispatcher.py
src/coding_agent_harness/execution/handlers.py
src/coding_agent_harness/tool_result/processor.py
src/coding_agent_harness/runtime/react_runtime.py
tests/unit/test_tools_registry.py
tests/unit/test_execution_tool_result.py
tests/integration/test_react_runtime.py
```

No new top-level package is required for the MVP.

## Acceptance Criteria

- `update_plan` is registered as a unified `Tool`.
- Invalid statuses and multiple `in_progress` items are rejected deterministically.
- Successful calls produce bounded observations.
- The latest plan can be recovered from context/events after replay-style inspection.
- `make test` passes without network access.
