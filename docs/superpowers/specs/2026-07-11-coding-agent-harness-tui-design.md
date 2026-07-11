# Coding Agent Harness TUI Design

## Status

Accepted for implementation on 2026-07-11 after review against `SPEC.md`, the
single-Runtime rule, the unified Tool boundary, and the append-only Thread
model.

Revised after the second implementation review: the initial conversation-first
revision still exposed Thread lifecycle operations to the user. The accepted
presentation is a command-first conversation surface. Threads are internal
Runtime work trajectories: users may inspect workers but cannot create,
select, or archive Threads from the TUI.

## Problem

The Harness is usable through individual CLI commands, but ordinary Coding
Agent work requires repeatedly inspecting Thread ids, reading JSON output, and
issuing separate resume commands. A terminal interface should make the same
mechanisms usable as one continuous workspace without hiding or replacing
them.

## Boundary

The TUI is an application adapter. It owns layout, keyboard input, transient UI
state, and presentation mapping. It does not own:

- ReAct turns or stopping rules
- model decisions or Context projection
- Tool visibility, validation, governance, or execution
- approval transitions
- Goal evaluation
- Session/Thread persistence

Those operations continue through the existing services and stores. This
prevents the TUI and CLI from becoming behaviorally different Agent products.

## User Experience

The first screen is the working conversation, not a dashboard or landing page:

```text
+--------------------------------------------------------------------------+
| CODING AGENT       coding · finished               openai / gpt-5.2      |
| /workspace/project                                                     |
+--------------------------------------------------------------------------+
| › Inspect this repository                                             |
|                                                                        |
| • list_files                                                           |
|   README.md  src/  tests/                                              |
|                                                                        |
| Found two issues in the runtime boundary.                              |
|                                                                        |
| ! Approval required: run_command                         [Allow] [Deny] |
+--------------------------------------------------------------------------+
| Write a message...                                                [↑] |
| Enter send   Shift+Enter newline   / for commands                      |
+--------------------------------------------------------------------------+
```

The transcript owns the available height. User messages, Thinking deltas,
ToolCalls, Tool results, Goal feedback, summaries, and Agent output appear in
one chronological stream. Live entries retain arrival order across reasoning
and Tool boundaries; only adjacent deltas of the same kind may coalesce. Tool
calls use an 800-character preview and Tool results use a 1,200-character
preview, both with an explicit truncation marker. Every redraw scrolls to the
newest entry.
There are no persistent Thread or details sidebars. A compact header shows the
active Profile, status, provider/model, and workspace without exposing Thread
identifiers or lifecycle controls.

Thread lifecycle is Runtime-owned. `/agents` displays current WorkerThreads and
their states as read-only information. A user conversation maps to a Session:
`/new` creates and activates a new Session, while `/resume` activates an
existing Session. Each Session manages its own primary and Worker Threads; the
UI does not expose Thread ids, profile pickers, selection, or archive actions.

The composer has two explicit modes selected through `/mode`:

- Run: one user message
- Goal: message, objective, and one-or-more success criteria

Goal is never inferred from message text. A pending `ask_user` request changes
the composer action to Answer. A pending approval shows the Tool name and
reason with Allow and Deny commands. UI buttons become disabled while a
Runtime call is in flight.

The composer recognizes local slash commands before Runtime submission:

- `/help`
- `/agents`
- `/skills`
- `/resume` opens a conversation picker and resumes the selected conversation
- `/compact` manually requests context compression through the active Runtime
- `/new`
- `/mode [run|goal]`

`/compact` reuses the Runtime's compression policy, model compressor, events,
and append-only SummaryCheckpoint mechanism. It reports `compacted`,
`not_needed`, `disabled`, or `failed` deterministically and never performs a
TUI-local summary.

`/resume` exposes user Sessions, not Threads: rows contain only a conversation
title and resumable status. Selecting one activates that Session, after which
its active primary Thread is resolved internally. Worker trajectories never
appear in this picker and remain visible only through `/agents`.

Slash commands are TUI commands, not Agent Tools and not model context. Typing
`/` opens a prefix-filtered command palette beneath the composer. `Enter`
submits a message or complete command; `Shift+Enter` inserts a newline.

The package exposes `little_code` as the ergonomic interactive entry point.
With no arguments it launches the TUI in the current directory. The existing
`coding-agent-harness tui --workspace PATH` command remains the explicit
automation-compatible form.

## Adapter Contract

`TuiBackend` is a typed protocol consumed by the Textual application. It
returns presentation records rather than exposing Store internals:

- `snapshot()` returns workspace, provider/model, active trajectory, workers,
  active history, and Runtime state
- `start_new_conversation()` creates and activates a Session
- `resume_conversation(session_id)` activates an existing workspace Session
- `compact_context(thread_id)` invokes Runtime manual compression
- `run(message, thread_id)`
- `run_goal(message, objective, criteria, thread_id)`
- `submit_approval(approval_id, decision)`
- `submit_answer(question_id, answer)`
- `cancel(thread_id)`

The production `WorkspaceTuiBackend` delegates to existing composition and
domain services. Runtime results are converted into a small `TuiRunOutcome`.
Context history is read from the selected Thread's persisted ContextLedger and
maps user, assistant/final, `model_tool_call`, correlated Tool observation,
Goal feedback, plan, and summary blocks into display entries. ToolCall and Tool
result blocks preserve ledger order and reuse the live preview limits. Pinned
system/profile/skill text is not shown in full by default.

## Concurrency

Textual workers run blocking Runtime calls on a worker thread. Exactly one
operation may be active per TUI instance. UI updates happen after the worker
returns, then the selected Thread snapshot is reloaded from persistent state.
The existing repository-wide one-writer assumption remains unchanged.

## Error And Secret Handling

Known typed errors are displayed by stable code. Unexpected exceptions are
mapped to `tui_operation_failed`; raw exception strings, model payloads,
commands, credentials, and local secret content are not shown in a toast or
written to a new TUI log.

## Technology

Textual is allowed because it supplies terminal rendering and input handling,
not an Agent loop. It is a normal runtime dependency. Core tests must continue
to import and run the Harness without constructing a Textual App.

## Acceptance

1. Installed CLI exposes `tui --workspace` and starts without a model call.
2. Initial render shows a compact session header, one chronological transcript,
   an inline pending-control area, and a bottom composer with no sidebars.
3. `/new` and `/resume` create or activate persistent Sessions; no Thread
   lifecycle operation is exposed to the user.
4. Normal and Goal submission call the same Runtime assembly as CLI.
5. Runtime execution does not block the Textual message loop.
6. Approval and answer resume existing persisted requests.
7. History and terminal status survive app restart.
8. Mock backend pilot tests cover interaction without network access.
9. The complete deterministic Harness suite still passes.
10. Session resume is available through a modal without reducing transcript
    width; Worker inspection remains read-only through `/agents`.
