# Coding Agent Harness TUI Design

## Status

Accepted for implementation on 2026-07-11 after review against `SPEC.md`, the
single-Runtime rule, the unified Tool boundary, and the append-only Thread
model.

Revised after the first implementation review: the original three-column
dashboard was functionally complete but did not match the requested Codex CLI
interaction model. The accepted presentation is now conversation-first and
single-column. This revision changes only the Textual adapter, not the Backend
contract or Harness mechanisms.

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
| CODING AGENT       Main · coding · finished        openai / gpt-5.2      |
| /workspace/project                                      [Threads] [New] |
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
| Run  Write a message...                                            [↑] |
| ^Enter send   ^T threads   ^N new   / for commands                     |
+--------------------------------------------------------------------------+
```

The transcript owns the available height. User messages, Tool observations,
Goal feedback, summaries, and Agent output appear in one chronological stream.
There are no persistent Thread or details sidebars. A compact header shows the
active Thread, Profile, status, provider/model, and workspace.

`Ctrl+T`, the Threads header command, or `/threads` opens a modal picker. Thread
rows show title, Profile, kind, and status. Primary Threads can be selected or
archived; Worker rows open as read-only transcript inspection. New Threads use
a second small modal and require a title plus one built-in Profile.

The composer has two explicit modes:

- Run: one user message
- Goal: message, objective, and one-or-more success criteria

Goal is never inferred from message text. A pending `ask_user` request changes
the composer action to Answer. A pending approval shows the Tool name and
reason with Allow and Deny commands. UI buttons become disabled while a
Runtime call is in flight.

The composer recognizes local slash commands before Runtime submission:

- `/threads`
- `/new`
- `/archive`
- `/mode run`
- `/mode goal`
- `/help`

Slash commands are TUI navigation commands, not Agent Tools and not model
context.

The package exposes `little_code` as the ergonomic interactive entry point.
With no arguments it launches the TUI in the current directory. The existing
`coding-agent-harness tui --workspace PATH` command remains the explicit
automation-compatible form.

## Adapter Contract

`TuiBackend` is a typed protocol consumed by the Textual application. It
returns presentation records rather than exposing Store internals:

- `snapshot()` returns workspace, provider/model, active Thread, Thread list,
  selected Thread history, and Runtime state
- `select_thread(thread_id)`
- `create_thread(title, profile_id)`
- `archive_thread(thread_id)`
- `run(message, thread_id)`
- `run_goal(message, objective, criteria, thread_id)`
- `submit_approval(approval_id, decision)`
- `submit_answer(question_id, answer)`
- `cancel(thread_id)`

The production `WorkspaceTuiBackend` delegates to existing composition and
domain services. Runtime results are converted into a small `TuiRunOutcome`.
Context history is read from the selected Thread's persisted ContextLedger and
maps only user, assistant/final, Tool observation, Goal feedback, plan, and
summary blocks into display entries. Pinned system/profile/skill text is not
shown in full by default.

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
3. Thread create/select/archive uses persistent lifecycle services.
4. Normal and Goal submission call the same Runtime assembly as CLI.
5. Runtime execution does not block the Textual message loop.
6. Approval and answer resume existing persisted requests.
7. History and terminal status survive app restart.
8. Mock backend pilot tests cover interaction without network access.
9. The complete deterministic Harness suite still passes.
10. Thread navigation is available through a modal and slash command without
    reducing transcript width.
