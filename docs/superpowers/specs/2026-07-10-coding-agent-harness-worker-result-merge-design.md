# Coding Agent Harness Worker Result Merge Design

Date: 2026-07-10

Status: design draft for incremental implementation

Related documents:

- `SPEC.md`
- `PLAN.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-session-thread-worker-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tools-design.md`

## Purpose

This document specifies `merge_worker_result`, a thread tool for merging worker-thread results back into the current primary thread.

The goal is to make subagent-style work complete enough for the MVP: a worker can be spawned, messaged, inspected, closed, and then summarized back to the parent thread as a normal tool observation.

## Problem

The harness already supports worker thread creation and message exchange:

```text
spawn_worker_thread
send_worker_message
get_worker_messages
close_worker_thread
```

However, the primary agent does not have a dedicated tool that treats worker messages as a completed result and records that result in the parent thread. Without this, subagent output remains something the model must manually inspect and copy.

## Design Decision

Add a unified thread tool:

```text
merge_worker_result(worker_thread_id, max_messages=None)
```

The tool belongs to the existing `thread/` and `execution/` boundaries:

```text
ToolRegistry -> governance -> ExecutionDispatcher -> ThreadHandlers -> RawToolResult -> Observation
```

No new subagent runtime, session hierarchy, or DDD layer is required.

## Behavior

`merge_worker_result` should:

1. Load messages for the worker thread.
2. Build a compact line-based summary from the most recent messages.
3. Append that summary as a `result` message from the worker thread to the current thread.
4. Return a `RawToolResult` with:

```text
tool_name: merge_worker_result
ok: true
stdout: compact summary
metadata:
  worker_thread_id
  merged_message_id
  merged_message_count
  source_message_ids
```

Suggested stdout:

```text
merged worker <thread_id>
- task: inspect docs
- result: found pytest config
```

## Error Handling

If the worker thread has no messages, return `ok=false`:

```text
worker has no messages to merge: <thread_id>
```

Unknown worker ids should follow existing `ThreadStore.get_thread` behavior for now. A later hardening increment can normalize unknown thread errors.

## Testing Plan

Write tests before implementation:

1. Unit test: dispatcher can merge worker messages and append a result message to the parent thread.
2. Unit test: merging an empty worker thread returns `ok=false`.
3. Integration test: runtime can execute `merge_worker_result` after worker spawn/send.

## Non-Goals

MVP does not implement:

- automatic worker execution
- semantic result synthesis by a model
- conflict resolution across workers
- cross-session worker merging
- recursive worker trees

## Acceptance Criteria

- `merge_worker_result` is registered as a unified `ToolKind.THREAD` tool.
- The dispatcher routes it to `ThreadHandlers`.
- The tool summarizes worker messages and appends a parent-visible result message.
- Runtime observations include the merged summary.
- `make test` passes without network access.
