# List Worker Threads Design

Status: planned

Date: 2026-07-10

## Goal

Add a small worker-management tool that lets the agent inspect worker threads owned by the current parent thread.

The harness already supports spawning worker threads, sending messages, reading messages, closing workers, and merging worker results. The missing management view is a deterministic way to list existing workers before deciding whether to send more work, close a worker, or merge results.

## Architecture Decision

Use the existing thread tool path. Do not create a new subagent manager or scheduler.

The feature belongs in current modules:

- `thread/store.py` remains the source of truth for thread records.
- `execution/handlers.py::ThreadHandlers` owns the tool handler.
- `execution/dispatcher.py` routes the approved tool call by `handler_ref`.
- `tools/registry.py` exposes the tool through the unified `Tool` abstraction.
- `runtime/` keeps using the same ReAct tool execution chain.

This preserves the project rule:

```text
Tool = agent-callable capability
```

Worker listing is not an automatic thread-reuse mechanism. It is an explicit read-only management tool.

## Tool Contract

Tool name:

```text
list_worker_threads
```

Kind:

```text
thread
```

Handler ref:

```text
thread.list_workers
```

Input schema:

```json
{
  "type": "object",
  "properties": {
    "status": {"type": "string"}
  },
  "additionalProperties": true
}
```

Behavior:

- list only threads where `thread_kind == "worker"`
- list only workers whose `parent_thread_id` equals the handler's `current_thread_id`
- sort output deterministically by `thread_id`
- if `status` is provided, include only workers with that status
- return an empty successful result if no workers match

Output metadata:

```json
{
  "parent_thread_id": "thread-0001",
  "worker_count": 1,
  "workers": [
    {
      "thread_id": "thread-0002",
      "session_id": "session-1",
      "profile_id": "research",
      "title": "Research",
      "status": "ready",
      "created_at": "...",
      "updated_at": "..."
    }
  ]
}
```

The model-visible `stdout` is a compact newline list:

```text
thread-0002 ready research Research
```

If no workers match:

```text
0 workers
```

## Error Handling

This tool is read-only and should not fail for an empty list.

The handler should not expose sibling or unrelated worker threads. A malformed status filter is treated as a normal string filter, not a validation failure, because thread status values may grow later.

## Tests

Add tests that prove:

1. `ThreadHandlers.list_worker_threads` only returns workers under the current parent thread.
2. status filtering excludes closed workers when `status="ready"`.
3. `ExecutionDispatcher` routes `list_worker_threads` through the unified tool registry path.
4. The ReAct runtime can call `list_worker_threads` as a normal thread tool.

## Deferred

- automatic worker reuse
- worker scheduling
- worker budget aggregation
- recursive worker-tree listing
- cross-session worker discovery
