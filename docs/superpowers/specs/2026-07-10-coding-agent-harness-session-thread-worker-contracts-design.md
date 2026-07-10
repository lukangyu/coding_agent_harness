# Coding Agent Harness Session, Thread, And Worker Contracts Design

Date: 2026-07-10

Status: draft for user review

Related documents:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-session-thread-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-runtime-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tool-policy-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-event-payload-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-context-prompt-contracts-design.md`

## Purpose

This document specifies detailed contracts for `session/`, `thread/`, and worker-thread behavior.

The goal is to make the user-facing session boundary and the agent work trajectory boundary precise:

```text
Session -> Thread -> Run -> Turn
```

Worker-thread behavior is the harness's subagent mechanism. It uses normal threads under the same session.

## Core Decisions

1. `Session` is user-facing.
2. `Thread` is the agent work trajectory.
3. A session manages multiple threads.
4. Worker threads are normal threads with `parent_thread_id` and worker metadata.
5. Worker threads do not create a separate session.
6. Run and turn orchestration remain owned by `runtime/`.
7. Approval resume creates a new `run_id` in the same thread.
8. Thread state can be rebuilt from events.
9. Automatic thread reuse is deferred.

## SessionRecord Contract

Recommended fields:

```text
session_id
workspace_id
workspace_root
active_thread_id
status
created_at
updated_at
archived_at
config_snapshot_id
metadata
schema_version
```

Session status values:

```text
created
active
archived
```

Session records are convenience metadata. Events remain the source of truth.

## ThreadRecord Contract

Recommended fields:

```text
thread_id
session_id
parent_thread_id
thread_kind
profile_id
title
status
context_ledger_id
event_stream_id
memory_scope_id
workspace_scope
budget
depth
created_at
updated_at
archived_at
summary_ref
artifact_refs
metadata
schema_version
```

Thread kind values:

```text
primary
worker
review
research
planning
```

Only `worker` requires `parent_thread_id`.

## Thread Status Contract

MVP thread statuses:

```text
created
ready
running
waiting_approval
waiting_user
blocked
completed
failed
cancelled
archived
```

Status transitions should be evented.

Invalid transitions should produce structured errors, not silent state mutation.

## RunRecord Contract

`runtime/` owns run state, but session/thread projections should expose run metadata.

Recommended fields:

```text
run_id
thread_id
session_id
profile_id
status
start_reason
previous_run_id
resumed_from_run_id
resume_correlation_id
goal_id
created_at
finished_at
stop_reason
metadata
schema_version
```

Run status values follow the runtime design:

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

## TurnReference Contract

Thread projections may store lightweight turn references.

Recommended fields:

```text
turn_id
run_id
thread_id
turn_index
status
started_at
finished_at
last_observation_id
```

Full turn sequencing belongs to `runtime/`.

## SessionStore Contract

Required behavior:

```text
create_session(input) -> SessionRecord
get_session(session_id) -> SessionRecord
archive_session(session_id, reason) -> SessionRecord
set_active_thread(session_id, thread_id) -> SessionRecord
list_threads(session_id, filter=None) -> list[ThreadRecord]
```

Rules:

- archiving a session does not delete threads, events, context, or artifacts
- active thread must belong to the session
- session metadata can be rebuilt from events

## ThreadStore Contract

Required behavior:

```text
create_thread(input) -> ThreadRecord
get_thread(thread_id) -> ThreadRecord
update_thread_status(thread_id, status, reason) -> ThreadRecord
archive_thread(thread_id, reason) -> ThreadRecord
list_by_session(session_id, filter=None) -> list[ThreadRecord]
```

Rules:

- thread belongs to exactly one session
- worker thread belongs to the same session as its parent
- each thread has its own context ledger
- each thread has its own event stream

## ThreadTargeting Contract

Ingress should target threads through a clear request.

Recommended fields:

```text
session_id
thread_id
profile_id
create_if_missing
reuse_policy
reason
```

MVP reuse policy:

```text
explicit_only
```

Automatic scoring is deferred.

## Approval Resume Contract

Approval resume is now fixed for the MVP:

```text
same session_id
same thread_id
new run_id
correlation to approval_id
correlation to blocked tool_call_id
previous_run_id recorded
```

Flow:

```text
ApprovalRequired
 -> Thread status waiting_approval
 -> ApprovalGranted
 -> ThreadResumed(resume_reason=approval_granted)
 -> RunStarted(new run_id, previous_run_id=blocked run)
```

This avoids mutating a paused run in place.

## User Resume Contract

When waiting for user input:

```text
ask_user ToolCall
 -> Thread status waiting_user
 -> UserMessageSubmitted
 -> ThreadResumed(resume_reason=user_message)
 -> RunStarted(new run_id)
```

The user message is appended to the same thread's context ledger.

## WorkerTask Contract

`spawn_worker_thread` creates a worker task.

Recommended fields:

```text
worker_task_id
parent_thread_id
session_id
task
profile_id
tool_scope
budget
depth
context_refs
merge_instructions
created_at
metadata
schema_version
```

`context_refs` should include summaries or selected artifacts, not the full parent context by default.

## Worker Thread Creation Contract

`spawn_worker_thread` result should include:

```text
worker_thread_id
worker_task_id
parent_thread_id
session_id
profile_id
tool_scope
budget
status
```

Creation must pass through:

```text
ToolCall -> governance -> ApprovedToolCall -> execution/thread handler
```

Worker creation should emit `WorkerThreadSpawned`.

## Worker Budget Contract

Recommended fields:

```text
max_turns
max_runtime_seconds
max_tool_calls
max_tokens
max_artifacts
depth_limit
```

MVP defaults should be conservative.

Worker depth limit prevents unbounded worker spawning.

## Worker Tool Scope Contract

Recommended values:

```text
workspace_readonly
review_only
research_only
custom_tool_names
```

Default worker tool scope:

```text
workspace_readonly
```

Edit and execution tools require explicit governance approval.

## ThreadMessage Contract

Thread tools can send and read messages.

Recommended fields:

```text
message_id
session_id
thread_id
source_thread_id
target_thread_id
message_type
content
artifact_refs
created_at
metadata
schema_version
```

Message types:

```text
task
status
result
question
answer
cancel
```

Messages may become context blocks in the target thread through runtime/context coordination.

## WorkerResult Contract

Worker result should be bounded.

Recommended fields:

```text
worker_thread_id
parent_thread_id
status
summary
artifacts
changed_paths
open_questions
risks
confidence
recommended_next_steps
metadata
schema_version
```

The parent receives this result as an observation or context block.

The parent does not ingest the full worker context ledger.

## MergeThreadResult Contract

`merge_thread_result(thread_id, strategy=None)` merges worker output into the parent thread.

MVP strategies:

```text
summary_only
artifact_refs
patch_artifacts
```

Recommended merge result fields:

```text
merge_id
worker_thread_id
parent_thread_id
strategy
worker_result_ref
observation_id
context_block_id
artifact_refs
changed_paths
created_at
metadata
schema_version
```

Merge emits `WorkerThreadResultMerged`.

## StopWorker Contract

`stop_thread(thread_id, reason=None)` can stop a worker thread.

Recommended result:

```text
thread_id
previous_status
new_status
reason
stopped_by
```

Stopping a worker should not cancel the parent thread unless policy explicitly does so.

## ThreadProjection Contract

Thread state should be rebuildable from events.

Projection inputs:

```text
session events
thread events
run events
turn events
approval events
worker events
```

Projection outputs:

```text
SessionRecord
ThreadRecord
latest RunRecord
waiting state
worker relationships
artifact refs
summary refs
```

## Event Stream Contract

MVP default:

```text
one JSONL stream per thread
session-level events may use a session stream or thread_id=null
```

Worker threads have separate event streams.

Parent events may reference worker thread ids for audit.

## Context Isolation Contract

Each thread has its own:

```text
ContextLedger
event stream
memory scope
budget
profile
```

Parent context may include worker summaries and artifact references after merge.

Parent context should not automatically include full worker messages, events, or observations.

## Artifact Merge Contract

Worker artifacts remain owned by artifact storage.

Merge result references artifact ids.

Parent thread may add artifact references to its context through observation/context blocks.

No artifact bytes are copied into parent context by default.

## Profile Handoff Contract

Profile handoff inside one thread is deferred.

MVP behavior:

```text
thread profile is set at creation
explicit profile override may create a new thread
```

This keeps context and tool visibility stable.

## Thread Title Contract

MVP title generation:

```text
explicit title if provided
otherwise deterministic fallback from first user message or task preview
```

Model-generated titles are deferred.

## Events Required By This Contract

Required or coordinated events:

```text
SessionCreated
SessionResumed
SessionArchived
ThreadCreated
ThreadSelected
ThreadResumed
ThreadPaused
ThreadArchived
ThreadCancelled
ThreadCompleted
ThreadFailed
WorkerThreadSpawned
WorkerThreadStopped
WorkerThreadResultMerged
RunStarted
RunFinished
RunFailed
ApprovalRequired
ApprovalGranted
UserMessageSubmitted
```

Payload shapes are defined in the event payload contracts document.

## Relationship To Runtime

Runtime owns:

- run state machine
- turn state machine
- model/tool loop
- stop conditions

Session/thread owns:

- session and thread metadata
- active thread selection
- worker relationship
- waiting state projection
- resume target resolution

## Relationship To Tools

Thread tools are still normal tools:

```text
spawn_worker_thread
send_thread_message
read_thread_messages
list_threads
stop_thread
merge_thread_result
```

They pass through registry, governance, execution, events, and observations.

## MVP Requirements

The MVP must implement contracts for:

- `SessionRecord`
- `ThreadRecord`
- `RunRecord` projection
- `ThreadTargeting`
- approval resume with new run id
- user-input resume with new run id
- `WorkerTask`
- worker thread creation result
- worker budget
- worker tool scope
- `ThreadMessage`
- `WorkerResult`
- `MergeThreadResult`
- `ThreadProjection`

The MVP may defer:

- automatic thread reuse scoring
- model-generated thread titles
- profile handoff inside a thread
- remote workers
- full branch-style thread merging
- collaborative multi-user sessions

## Testing Requirements

Session/thread/worker contract tests should cover:

- session creates and lists threads
- active thread belongs to session
- thread has isolated context ledger id
- worker thread has same session id and parent thread id
- worker thread has separate event stream id
- approval resume creates new run id in same thread
- user-message resume creates new run id in same thread
- merge result adds summary/artifact refs, not full worker context
- stopping worker does not cancel parent by default
- thread projection rebuilds waiting_approval state from events
- thread projection rebuilds worker relationships from events

## Open Questions For Implementation Planning

These details can be finalized during implementation planning:

- exact session metadata file layout
- exact thread metadata file layout
- exact deterministic title fallback length
- exact worker default budget values
- exact worker message storage
- exact maximum worker depth
- exact thread list filtering options

## Acceptance Criteria

This session/thread/worker contracts design is accepted when:

- session is the user-facing container
- thread is the agent work trajectory
- worker threads replace subagent sessions
- worker threads are ordinary threads with parent metadata
- approval resume uses a new run id in the same thread
- user resume uses a new run id in the same thread
- worker merge is bounded and reference-based
- thread state is rebuildable from events
