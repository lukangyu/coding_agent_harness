# Coding Agent Harness Session And Thread Design

Date: 2026-07-10

Status: draft for user review

Related documents:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-architecture-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-runtime-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-events-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tools-design.md`

## Purpose

This document specifies the first design pass for `session/` and `thread/`. These modules are specified together because their boundary defines how user-facing conversation state maps to agent work trajectories.

It intentionally does not finalize storage classes or CLI commands. Those details should be specified after `ingress/`, `config/`, and `runtime/` designs are accepted.

## Core Decision

`Session` is a user-facing concept.

`Thread` is an agent work trajectory.

```text
Session manages Threads.
Thread owns agent work context.
Run executes a Thread.
Turn is one ReAct step inside a Run.
```

Subagent-style work is represented by worker threads under the same session, not by child sessions.

## Goals

The session/thread model must support:

- user-managed conversations
- multiple agent work tracks in one session
- worker-thread subagent behavior
- pause and resume after approval or user input
- future thread reuse
- event replay per thread
- context isolation between threads
- merging worker-thread results back into parent threads

## Non-Goals

The MVP does not need:

- complex automatic thread reuse
- collaborative multi-user sessions
- remote/distributed worker threads
- UI-level thread management
- full branching/version-control semantics for threads

These can be added after the basic lifecycle is stable.

## Concept Model

### Session

A session is the user-facing workspace conversation.

It owns:

- `session_id`
- workspace root
- active thread id
- thread list
- session-level approval state
- session-level config references
- session lifecycle status

It does not own:

- model-visible context details
- tool execution state
- thread-specific memory
- turn sequencing

### Thread

A thread is an agent work trajectory.

It owns:

- `thread_id`
- `session_id`
- optional `parent_thread_id`
- profile id
- status
- context ledger id
- event stream id
- memory scope
- workspace scope
- budget or limit references
- summary reference
- artifact references

It does not own:

- user credential storage
- global profile registry
- model provider implementation
- raw tool execution implementation

### Run

A run is one start or resume execution of a thread.

Run state is coordinated by `runtime/`, but thread projections should be able to answer:

- latest run id
- whether the thread is running
- whether the thread is paused
- why the thread stopped

### Turn

A turn is one ReAct step within a run.

Thread projections should be able to summarize turn history, but turn sequencing belongs to `runtime/`.

## Session Lifecycle

MVP session states:

```text
created
active
archived
```

Optional future states:

```text
paused
deleted
```

MVP session operations:

```text
create_session(workspace_root)
resume_session(session_id)
archive_session(session_id)
set_active_thread(session_id, thread_id)
list_threads(session_id)
```

Session archiving should not delete event logs or artifacts.

## Thread Lifecycle

MVP thread states:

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

State meaning:

- `created`: metadata exists, no run has started.
- `ready`: can be run or resumed.
- `running`: a run is active.
- `waiting_approval`: paused until approval input arrives.
- `waiting_user`: paused until user input arrives.
- `blocked`: cannot proceed without new information or external change.
- `completed`: finished successfully.
- `failed`: terminal error.
- `cancelled`: stopped by user/system cancellation.
- `archived`: hidden from active work but still replayable.

MVP thread operations:

```text
create_thread(session_id, profile_id, title=None, parent_thread_id=None)
resume_thread(thread_id)
pause_thread(thread_id, reason)
archive_thread(thread_id)
cancel_thread(thread_id, reason)
mark_thread_completed(thread_id, summary)
mark_thread_failed(thread_id, reason)
```

## Worker Threads

Worker threads implement subagent-style work.

A worker thread is a normal thread with:

```text
parent_thread_id
worker=true
worker_task
return_contract
tool_scope
budget
depth
```

Worker thread creation should go through the same tool lifecycle:

```text
spawn_worker_thread ToolCall
 -> governance
 -> thread service
 -> WorkerThreadSpawned
```

Worker threads are isolated:

- separate context ledger
- separate event stream
- separate budget
- restricted tool menu if configured

Worker results return through:

```text
merge_thread_result ToolCall
 -> WorkerThreadResultMerged
 -> ObservationRecorded in parent thread
```

The parent thread should receive a summary and artifact references, not the full worker context.

## Thread Reuse

Thread reuse is a design goal but not an automatic MVP behavior.

MVP behavior:

- user or system may explicitly resume a thread
- automatic reuse is not enabled by default

Future reuse policy should consider:

- same workspace
- compatible profile
- related task or goal
- not archived
- not blocked by unresolved failure
- context not stale
- user did not reject reuse

## Thread Merge

Thread merge combines worker-thread results into a parent thread.

MVP merge strategies:

```text
summary_only
artifact_refs
patch_artifacts
```

The MVP should not merge full worker event logs into the parent context.

The parent can reference worker events by thread id for audit.

## Approval And Resume

Approval state crosses `session/`, `thread/`, `runtime/`, and `governance/`.

Session-level approval state answers:

- who approved
- what scope was approved
- expiration or one-shot behavior

Thread-level state answers:

- which thread is waiting
- which tool call is blocked
- what input is required to resume

Recommended MVP behavior:

```text
ApprovalRequired
 -> thread state waiting_approval
 -> run pauses
 -> user approval arrives through ingress/
 -> same thread resumes
 -> runtime may create a new run id for the resumed execution
```

Whether approval resumes the same `run_id` or creates a new run remains open for `runtime/` and `ingress/`. The safer MVP design is to create a new run id while preserving the blocked tool call correlation.

## User Input And Waiting State

If the agent calls `ask_user`, the thread enters:

```text
waiting_user
```

When user input arrives:

```text
UserMessageSubmitted
 -> ThreadResumed
 -> RunStarted
```

The new user message should be appended to the thread's context through `context/`.

## Event Requirements

Session/thread operations must emit events compatible with `events/`.

Session events:

```text
SessionCreated
SessionResumed
SessionArchived
SessionApprovalStateChanged
```

Thread events:

```text
ThreadCreated
ThreadSelected
ThreadResumed
ThreadPaused
ThreadArchived
ThreadCancelled
ThreadCompleted
ThreadFailed
ThreadMerged
WorkerThreadSpawned
WorkerThreadStopped
WorkerThreadResultMerged
```

Run-related state transitions remain runtime events:

```text
RunStarted
RunFinished
RunFailed
RunCancelled
```

## Relationship To Context

Each thread has its own context ledger.

Thread context isolation prevents:

- worker context polluting parent context
- review/research threads polluting coding threads
- stale assumptions leaking across unrelated tasks

Thread summaries may be used to resume or merge work.

## Relationship To Tools

Thread management is exposed as tools:

```text
spawn_worker_thread
send_thread_message
read_thread_messages
list_threads
stop_thread
merge_thread_result
```

The thread module provides implementation services behind these tools. The runtime sees only `ToolCall`.

## Relationship To AgentProfile

A thread has an active profile.

Examples:

- CodingProfile
- PlanProfile
- ReviewProfile
- ResearchProfile

The profile determines default tool visibility and prompt assets, but it does not create a separate runtime.

Future design may allow profile handoff within a thread. MVP profile changes should be explicit and evented.

## Relationship To Memory

Thread owns memory scope references.

MVP memory scope:

- thread scratchpad
- thread summary
- optional project rules reference

Long-term memory is deferred.

## Relationship To Artifacts

Threads may own artifact references.

Examples:

- patch artifacts
- diff artifacts
- test logs
- review reports
- research notes
- worker summaries

Artifacts are stored in `artifact/` and referenced by id.

## Persistence

The MVP can reconstruct session and thread state from events.

Optional metadata indexes may be maintained for convenience:

```text
.coding-agent/
  sessions/
    <session_id>/
      session.json
      threads/
        <thread_id>/
          thread.json
          events.jsonl
```

If metadata files exist, events remain the source of truth. Metadata can be rebuilt.

## Testing Requirements

Session/thread behavior must be testable without a real LLM.

Tests should cover:

- session creation
- thread creation under session
- selecting active thread
- archiving a thread does not delete events
- worker thread has parent thread id
- worker result merge records summary, not full context
- waiting_approval state pauses thread
- approval input resumes same thread
- waiting_user state resumes after user message
- thread projection rebuilds state from events

## MVP Requirements

The MVP must implement:

- one session managing multiple threads
- create/resume/archive thread
- active thread selection
- worker thread creation interface
- worker thread result merge interface
- thread state projection from events
- waiting approval/user states

The MVP may defer:

- automatic thread reuse
- complex merge strategies
- profile handoff inside a thread
- UI-level thread management
- collaborative sessions

## Open Questions For Adjacent Modules

These details require later module discussions:

- exact CLI commands for session/thread management
- whether resumed approval creates a new run id
- exact approval expiration storage
- worker thread budget model
- worker thread return contract schema
- thread title generation strategy
- profile handoff semantics
- thread reuse scoring
- artifact merge behavior

## Acceptance Criteria

This session/thread design is accepted when:

- `Session` is accepted as the user-facing container
- `Thread` is accepted as the agent work trajectory
- worker threads replace child sessions for subagent behavior
- run and turn execution remain owned by `runtime/`
- each thread has isolated context and event streams
- thread management can be exposed through tools without creating a second tool system
