# Coding Agent Harness Cancel Request Design

Date: 2026-07-11

## Problem

`SPEC.md` lists `CancelRequested` as an ingress request, but the MVP runtime does not yet expose a cancel entry point. A coding agent harness needs an explicit user/system cancellation path so pending approval, pending user input, or an active thread can be stopped with an auditable event and state projection.

## Design

Add cancellation inside existing modules:

- `ingress/requests.py` defines `CancelRequested`.
- `runtime/react_runtime.py` exposes `submit_cancel()`.
- `runtime/state.py` projects `RunCancelled` as `cancelled`.

This is not a tool. Cancellation is not an agent-callable capability and should not enter `ToolRegistry`, governance, or execution. It is an external control request over the current thread/run.

## Behavior

`CancelRequested.normalize()` requires:

- `request_id`
- optional `session_id`
- optional `thread_id`
- optional `reason`
- metadata dict

If `thread_id` is supplied, it must be non-empty.

`ReActRuntime.submit_cancel()` will:

- reject mismatched thread ids with `CancelRejected` and return `blocked`
- emit `CancelRequested`
- emit `RunCancelled`
- return `RunResult(status="cancelled")`
- update `.coding-agent/runtime-state.json` through the existing state projection

The event payload stores only a bounded `reason_preview`, not an unbounded reason string.

## Testing

Add tests first:

- ingress normalization accepts a valid cancel request
- runtime cancel records `CancelRequested` and `RunCancelled`
- runtime state becomes `cancelled`
- mismatched thread cancellation is rejected without producing `RunCancelled`

Then run targeted tests, full `make test`, and `git diff --check`.
