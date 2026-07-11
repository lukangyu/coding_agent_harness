# Coding Agent Harness Worker ReAct Execution Design

Status: implemented

Date: 2026-07-11

## Goal

Turn an existing WorkerThread from a passive message container into a real, bounded agent trajectory while preserving one ReAct runtime implementation and one governed Tool abstraction.

```text
parent ReAct turn
  -> governed run_worker_thread ToolCall
  -> existing WorkerThread target
  -> child ReActRuntime on the worker profile/context/event stream
  -> bounded worker result
  -> ThreadMessage + parent Observation
  -> parent ReAct loop continues
```

This is synchronous worker execution. The parent waits for the bounded worker run. Async scheduling, distributed actors, and parallel model calls are non-goals.

## Current Gap

The harness can create, list, message, merge, and close WorkerThreads, but it cannot execute one. Existing tests simulate a worker by having the parent send both task and result messages. That proves Thread storage and ownership, not subagent behavior.

The missing mechanism is deterministic orchestration that:

- runs the same ReAct loop against the WorkerThread
- uses the worker's immutable profile and a separate append-only context
- enforces a worker-specific tool menu and turn budget
- records worker events under the worker thread id
- returns a bounded result to the parent without copying the full worker context
- remains mock-model-testable without network access

## Module Decision

Extend existing boundaries and add one focused runtime coordinator:

```text
tools/registry.py          declare run_worker_thread as ToolKind.THREAD
skills/manifest.py         expose it through the existing worker_threads skill
execution/dispatcher.py    route the approved handler_ref
execution/handlers.py      own worker ownership/status/message transitions
runtime/worker.py          adapt a WorkerThread to one existing ReActRuntime run
runtime/react_runtime.py   compose child runtime dependencies, never a second loop
thread/store.py            query inbound/outbound worker conversation
```

`runtime/worker.py` is justified because child-runtime composition does not belong in storage or low-level execution handlers. It is not a new runtime: it accepts a factory/port for constructing the existing runtime and converts its `RunResult` into a bounded worker execution result.

Do not add a `subagent/` top-level subsystem, actor framework, job queue, or parallel Tool abstraction.

## Tool Contract

Add one tool:

```text
run_worker_thread
kind: thread
args:
  worker_thread_id: string, required
  task: string, required
  max_turns: integer, optional, default 5
```

The Tool goes through normal registry resolution, schema validation, visibility policy, hooks, events, telemetry, and result processing. It is visible only where the `worker_threads` skill is visible.

The task must be non-empty. `max_turns` must be between 1 and the parent runtime's configured maximum. The harness clamps the worker budget rather than allowing a child to expand its supervisor budget.

## Worker Runtime Rules

The target must:

- exist
- have `thread_kind == "worker"`
- have `parent_thread_id` equal to the active parent Thread
- have status `ready`, `completed`, or `blocked`

Closed or currently running workers cannot start. A completed or blocked worker may receive another explicit run, continuing its existing context and run counters.

Before execution:

1. append a `task` ThreadMessage from parent to worker
2. set worker status to `running`
3. construct the existing `ReActRuntime` on the worker id and persisted ledger/state
4. inject the worker profile's prompts and tool menu

Worker visible tools are the intersection of the worker profile projection and the parent runtime's configured visible-tool ceiling, narrowed further by these rules:

- remove all worker-management tools, including `run_worker_thread`
- retain normal workspace/edit/execution/memory/artifact/control tools from the profile
- governance and sandbox rules remain active

The child can never recover a tool hidden by parent configuration, even if that tool is present in the worker profile.

This prevents recursive worker spawning in the MVP without introducing a special worker loop.

## Completion Mapping

Map child `RunResult.status` deterministically:

| Child status | Worker status | Tool result |
| --- | --- | --- |
| `finished` | `completed` | successful observation with final message |
| `budget_exceeded` | `blocked` | failed observation with budget classification |
| `input_required` | `blocked` | failed observation; worker cannot ask the user directly in this MVP |
| `blocked` | `blocked` | failed observation with approval/policy classification |
| `model_error` or other failure | `failed` | failed observation with stable classification |

On every non-crash result, append one `result` or `failure` ThreadMessage from worker to parent. The message contains only the bounded final/diagnostic text, not worker ledger blocks or raw model output.

Unexpected coordinator exceptions set the worker to `failed` and return a stable failed `RawToolResult`; they do not crash the parent loop.

## Conversation Semantics

`ThreadStore.list_messages(thread_id)` keeps its existing target-inbox behavior for compatibility. Add `list_conversation(thread_id)` to return messages where the thread is either source or target in persisted order.

Parent worker tools use the conversation view for `get_worker_messages` and `merge_worker_result`, so real worker outbound results are visible. Ownership checks remain unchanged.

## Cache And Context

Each WorkerThread uses:

```text
.coding-agent/context/<worker_thread_id>.jsonl
.coding-agent/runtime-state/<worker_thread_id>.json
```

The worker profile prefix is pinned once and reused on later runs. The parent receives only the processed worker Tool observation, preserving separate cache-friendly append-only prefixes.

## Deterministic Test Strategy

Tests use one scripted mock provider. Script order is deterministic:

1. parent proposes `spawn_worker_thread`
2. parent proposes `run_worker_thread`
3. worker performs one or more tool calls and finishes
4. parent consumes the worker observation and finishes

Required tests:

- registry/skill exposure and schema validation
- ownership, status, and budget rejection without model calls
- worker executes the existing ReAct loop with its profile menu
- worker context/events use the worker thread id
- parent resumes after worker completion and receives a bounded observation
- worker result persists as an outbound ThreadMessage
- get/merge reads real outbound worker results
- worker cannot call worker-management tools
- worker failure/budget status is deterministic
- a persisted worker can run again without resetting context/run ids

## Security And Limits

- All child tools still pass normal governance and sandbox checks.
- Worker tool visibility is a strict subset of its profile menu.
- Parent ownership is checked before any task message or state mutation.
- Worker execution is sequential and bounded.
- Worker approval and user-input continuation are not exposed through CLI in this slice; such runs become `blocked` and can be inspected or explicitly rerun/closed.
- Concurrent workers, background jobs, cancellation propagation, model routing per worker, and nested workers are deferred.

## Acceptance Criteria

- `run_worker_thread` is a normal governed Tool
- it executes the existing ReActRuntime rather than a new loop
- WorkerThread has separate persisted context, state, events, profile, and run ids
- ownership and status failures are side-effect free
- worker-management tools are hidden inside workers
- result/failure is written from worker to parent and projected as a bounded observation
- parent ReAct execution continues after a completed worker
- all behavior is deterministic under mock providers
- `make test` passes without network access
