# Coding Agent Harness Tool Event Payload Invariant Design

Date: 2026-07-11

## Problem

Tool lifecycle events are replayable facts and should stay slim. Runtime currently emits compact payloads, but replay invariants only check lifecycle order. A future change could accidentally write tool arguments, shell commands, file contents, or observation content into tool lifecycle events.

## Design

Extend existing `eval/replay.py` with `tool_event_payload` checks.

For these tool lifecycle events:

- `ToolCallProposed`
- `ToolCallResolved`
- `PolicyEvaluated`
- `ToolExecutionStarted`
- `RawToolResultReceived`
- `ObservationCreated`
- `ToolResolutionFailed`
- `ToolValidationFailed`

Reject payloads containing high-risk fields:

- `args`
- `cmd`
- `command`
- `content`
- `stdout`
- `stderr`

The check reads JSONL event facts only. It does not inspect artifacts, execute tools, or re-run hooks.

## Testing

Add tests first:

- compact tool lifecycle payloads pass
- `ToolCallProposed` with `args` fails
- `RawToolResultReceived` with `stdout` fails

Then update invariant count, run targeted tests, full `make test`, and `git diff --check`.
