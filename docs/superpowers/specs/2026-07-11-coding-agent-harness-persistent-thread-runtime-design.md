# Coding Agent Harness Persistent Thread Runtime Design

Status: implemented

Date: 2026-07-11

## Goal

Make Session and Thread real persisted user/runtime concepts so CLI runs, approvals, user-input resumes, and explicit thread reuse continue the same append-only work trajectory across processes.

```text
workspace Session
  -> active/referenced Thread
  -> thread profile + ContextLedger + event stream
  -> one or more Runs
  -> ReActRuntime resumes existing trajectory
```

This closes the gap between the architecture contract and the current process-local runtime objects.

## Pre-Implementation Gap

Current behavior persists approvals, pending user questions, events, memory, artifacts, and a state snapshot, but not the owning session/thread/context trajectory:

- `SessionStore` and `ThreadStore` are in-memory only
- every CLI process creates `runtime-session` and `runtime-thread-0001`
- every CLI process starts an empty `ContextLedger`
- `answer` can reload a question but not the context that produced it
- approval/input records do not carry explicit session/thread targets
- initial runs do not emit `RunStarted`
- runtime run/request ids restart across processes
- `RunResult.events` can include unrelated thread events from the workspace log
- users cannot create, select, list, or archive primary threads

The repeated deterministic ids hide these defects in single-thread tests.

## Module Decision

Extend existing modules and add one domain service:

```text
session/store.py       file-backed Session snapshots
thread/store.py        file-backed Thread and ThreadMessage snapshots
thread/service.py      cross-store lifecycle and target rules
context/ledger.py      file-backed per-thread append-only context
runtime/react_runtime.py  explicit target/run identity and resume
cli.py                 command parsing and dependency assembly
```

`thread/service.py` is justified because create/use/archive/resolve coordinates both `SessionStore` and `ThreadStore`. Putting those rules in either store would couple storage to cross-aggregate policy; putting them in CLI would duplicate domain behavior across commands.

Do not add a database repository layer, actor system, workflow runtime, or generic unit-of-work abstraction.

## Persistence Layout

Workspace-local files:

```text
.coding-agent/sessions.jsonl
.coding-agent/threads.jsonl
.coding-agent/thread-messages.jsonl
.coding-agent/context/<thread_id>.jsonl
.coding-agent/runtime-state/<thread_id>.json
.coding-agent/events.jsonl
.coding-agent/approvals.jsonl
.coding-agent/user-inputs.jsonl
```

Session/thread files use append-only latest-snapshot records. Mutations append a complete replacement snapshot; loaders replay in order and retain the latest record per id. Context records are immutable append-only blocks and are never replaced.

The MVP assumes one process mutates a workspace at a time. File locking, transactional multi-file commits, crash recovery journals, and compaction are deferred and documented as limits.

## Deterministic ID Continuation

`DeterministicIdProvider` gains a monotonic `reserve(kind, count)` operation. File-backed stores seed counters from loaded ids before creating new records.

Rules:

- persisted session/thread/message ids never repeat after process restart
- malformed ids do not lower or reset counters
- direct in-memory tests preserve current deterministic ids
- run and model-request counters derive from existing per-thread events, not process-local counters

Run ids remain scoped by thread and use `runtime-run-NNNN`. Model request ids remain `model-request-NNNN`, with the next number derived from prior `ModelRequestPrepared` events for that thread. This preserves current first-run ids while preventing duplicates on resume.

## SessionStore

`SessionStore(ids, path=None)` remains usable in memory and adds:

- load/persist latest snapshots
- `list_sessions()`
- `set_active_thread(session_id, thread_id | None)`
- one workspace-root session bootstrap through the lifecycle service

The current MVP supports one user-facing Session per workspace. Multiple-session selection is deferred, but the record/store format remains plural.

## ThreadStore

`ThreadStore(ids, path=None, message_path=None)` adds:

- load/persist Thread snapshots
- load/persist immutable ThreadMessage records
- deterministic id continuation
- existing create/get/list/status/message APIs unchanged

Primary thread statuses:

```text
ready -> archived
archived -> ready  (explicit use/resume)
```

Worker statuses retain their existing ready/closed behavior. User thread selection rejects worker threads.

## ThreadLifecycleService

Add `ThreadLifecycleService` in `thread/service.py` with:

- `ensure_workspace_session(workspace_root)`
- `create_primary_thread(profile_id, title, make_active=True)`
- `resolve_primary_thread(default_profile_id, requested_thread_id=None)`
- `use_primary_thread(thread_id)`
- `archive_primary_thread(thread_id)`
- `list_threads(include_workers=True)`
- `status()`

Invariants:

- selected threads belong to the workspace session
- worker threads cannot become the user's active primary thread
- archived threads are only resumed by explicit `use`
- resolving with no active thread creates one using the configured default profile
- once created, `ThreadRecord.profile_id` is authoritative; later workspace profile config changes do not mutate an existing thread
- archiving the active thread clears the session pointer

Errors expose stable codes through `ThreadLifecycleError`, without raw file content.

## Per-Thread ContextLedger

`ContextLedger(thread_id, path=None)` loads and appends serialized `ContextBlock` values.

Load validation requires:

- matching `thread_id`
- contiguous sequences beginning at `1`
- deterministic block ids for the thread/sequence
- valid content hashes
- object metadata

Corrupt ledgers fail closed with `ContextLedgerError(code="context_ledger_invalid")`.

Runtime receives the resolved ledger instead of always constructing an empty one. On a new ledger it appends pinned system/profile prompts. On an existing ledger it validates that the first pinned prompt ids/versions/hashes match the selected thread profile. Mismatch fails with `thread_context_incompatible`; it never silently rewrites profile context.

## Runtime Target Contract

`ReActRuntime` receives explicit optional dependencies:

```python
session_id
thread_store
thread_id
context_ledger
state_store
```

Low-level tests may omit them and retain isolated in-memory behavior.

When supplied:

- primary thread is loaded, not recreated
- thread/session/profile ids must agree
- thread handlers share the same persistent `ThreadStore`
- all emitted events include `session_id`, `thread_id`, current `run_id`, and current `turn_id` where applicable
- `RunResult.events` contains only the active thread stream
- state snapshots use a per-thread path

## Run And Turn Lifecycle

Every entry that starts model work creates a run:

- `run_user_message`
- `run_goal_message`
- `submit_user_input` after valid input
- future approval continuation only if it invokes another model turn

Initial messages now emit `RunStarted`; current approval resume emits it before executing the stored call as it already does.

Runtime derives the next run number from prior `RunStarted` events in the active thread. Each model turn gets a deterministic turn id and globally-next per-thread model request id. Parsed `ToolCall` values are enriched with session/thread/run/turn/response correlation before governance and persistence.

Model-provided explicit tool call ids remain intact; the runtime-generated default is advanced per tool proposal rather than repeating `tool-call-0001` each turn.

## Approval And User Input Correlation

Extend records with:

```text
session_id
thread_id
run_id
```

`ToolExecutionCoordinator` supplies these fields when requesting approval/input. Existing JSONL records lacking them remain loadable for backward compatibility, but automatic multi-thread routing requires a target.

CLI `approve` and `answer` first load the record, resolve its thread, then construct the runtime and ledger for that exact target. An explicit `--thread-id` must match the record or fail safely.

Answers append to the original ledger before the model resumes. Approval observations append to the original ledger after the approved tool executes.

## CLI Commands

Add lifecycle commands:

```text
session status --workspace PATH
thread list --workspace PATH
thread create --workspace PATH [--profile ID] [--title TEXT]
thread use --workspace PATH --thread-id ID
thread archive --workspace PATH --thread-id ID
```

Add optional `--thread-id` to `run` and `goal`. Existing commands without it use the active thread, creating a default thread if needed.

Now that profile is persisted on `ThreadRecord`, `thread create --profile` is safe. There is still no mid-thread profile switch.

CLI run-result JSON includes `session_id` and `thread_id`. Lifecycle commands output stable JSON records without context content.

## Event And Replay Behavior

The global workspace event file remains the event store; sequence is per thread. Runtime result projection always filters by active thread.

Historical events without session/run/turn envelope fields remain replayable. Newly produced runtime events include available identity fields. Replay invariants continue to operate over one or many thread streams without executing tools.

## Tests

### Store Tests

- session/thread/message snapshots reload after process reconstruction
- counters continue without duplicate ids
- status and active-thread updates replay latest values
- malformed persisted records fail closed

### Context Tests

- blocks reload byte-for-byte with contiguous sequences and hashes
- append after reload continues sequence/id
- corruption and thread mismatch fail closed
- existing pinned profile prefix is reused, not appended twice
- incompatible prompt/profile identity fails safely

### Lifecycle Tests

- first resolve creates one session and active primary thread
- subsequent service instances resolve the same target
- create/use/archive transitions persist
- workers cannot be selected as primary
- thread profile remains immutable across workspace config changes

### Runtime Tests

- two runtime instances share one thread/context and continue run/request ids
- result events are thread-scoped
- tool calls carry session/thread/run/turn correlation
- persistent worker messages survive reconstruction

### CLI Process Tests

- two `run` processes reuse the active thread and append context
- `thread create/list/use/archive` are user-manageable
- `answer` resumes the original thread and sees original context
- `approve` executes and appends observation on the original thread
- explicit mismatched thread ids fail safely
- archived threads are not silently reused

All tests use mock providers and require no network access.

## Documentation

Update `SPEC.md`, `PLAN.md`, `README.md`, and `AGENT_LOG.md`. Correct existing claims that approval/input already preserve a true cross-process thread when only their pending record was persisted.

## Acceptance Criteria

- Session and Thread records survive process restart
- one Session manages user-selectable primary and worker Threads
- ContextLedger is persisted per thread and remains append-only
- run/goal/answer/approve target the correct thread
- profile and pinned prompt context remain stable per thread
- run/request/tool correlation does not reset within a thread
- users can create, list, use, and archive primary threads
- runtime events/results/state are thread-scoped
- existing single-process tests remain compatible
- deterministic cross-process tests and `make test` pass

## Non-Goals

- multiple user sessions per workspace CLI selection
- automatic thread reuse/ranking
- concurrent writers and file locking
- database or distributed persistence
- JSONL compaction/migrations beyond backward-compatible optional fields
- thread forking or primary-thread merge
- changing profile within an existing thread
- full worker-agent execution loops
- remote thread synchronization
