# Coding Agent Harness Model Request Order Invariant Design

Date: 2026-07-11

## Problem

Runtime emits `ModelRequestPrepared` before calling the provider, followed by either `ModelResponseReceived` or `ModelErrorReceived`. Replay checks currently do not verify this ordering, so malformed traces can claim a model response/error without an auditable request preparation event.

## Design

Extend the existing `eval/replay.py` invariant set. Do not add a new module.

Add `model_request_order`:

- `ModelRequestPrepared` increments a pending model request count per thread.
- `ModelResponseReceived` consumes one pending request for the same thread.
- `ModelErrorReceived` consumes one pending request for the same thread.
- If response/error appears with no pending request, report a failure.

The invariant does not inspect prompt text, tool schemas, or provider payloads.

## Testing

Add tests first:

- valid request -> response trace passes
- valid request -> error trace passes
- response without request fails with `model_request_order`

Then update the invariant count, run targeted tests, full `make test`, and `git diff --check`.
