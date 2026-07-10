# Worker Thread Boundaries Design

Status: planned

Date: 2026-07-10

## Goal

Harden worker-thread tools so a parent thread can only operate on its own worker threads.

The harness already has scoped listing through `list_worker_threads`, but direct operations such as `send_worker_message`, `get_worker_messages`, `close_worker_thread`, and `merge_worker_result` still need the same boundary check. Without this, a tool call that knows another thread id could interact with a sibling worker or a primary thread.

## Architecture Decision

Keep this inside the existing `thread` tool implementation.

Do not add a new permission module for this slice:

- `governance/` decides whether the model may call a thread tool at all.
- `ThreadHandlers` knows the current parent thread id and has access to `ThreadStore`.
- `ThreadStore` remains a simple source of truth and does not need to know who is calling.

The boundary rule is therefore a handler-level domain invariant:

```text
thread.thread_kind == "worker"
thread.parent_thread_id == current_thread_id
```

This keeps the runtime chain unchanged:

```text
ToolCall -> governance -> ExecutionDispatcher -> ThreadHandlers -> RawToolResult -> Observation
```

## Affected Tools

The guard applies before side effects or reads for:

- `send_worker_message`
- `get_worker_messages`
- `close_worker_thread`
- `merge_worker_result`

The guard is already implicit in `list_worker_threads` because it filters by parent thread.

## Behavior

If the target thread id is unknown:

```text
ok = false
stderr = "unknown worker thread: <id>"
```

If the target thread exists but is not a worker owned by the current parent:

```text
ok = false
stderr = "worker thread is not owned by current thread: <id>"
```

The failed result includes:

```json
{
  "worker_thread_id": "<id>",
  "current_thread_id": "<current>"
}
```

For denied calls:

- no message is appended
- thread status is not changed
- merge does not copy messages into the parent

## Testing Plan

Add unit tests in `tests/unit/test_execution_tool_result.py`:

1. Direct operations reject a sibling worker thread.
2. Direct operations reject a primary/non-worker thread.
3. Rejections do not mutate messages or thread status.

Existing happy-path worker tests should continue to pass.

## Deferred

- cross-session worker sharing
- recursive worker trees
- worker ACLs
- automatic worker reuse
- runtime-level worker scheduling
