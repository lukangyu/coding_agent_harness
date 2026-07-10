# Coding Agent Harness Model Response Request Correlation Design

Status: approved for implementation

Date: 2026-07-11

## Problem

`ModelResponseReceived` currently records only `response_id`. `ModelErrorReceived` already records `request_id`, and model telemetry also records request identity, but successful response events cannot be correlated to the exact `ModelRequestPrepared` event during replay.

The replay invariant only checks that a response happened after some prepared request in the same thread. It cannot detect a missing response `request_id` or a response that references a request id that was never prepared.

## Design

Keep the change inside existing modules:

- `runtime/` owns model response event payload construction.
- `eval/` owns replay invariant checks.
- `model/` contracts stay unchanged.
- No new module is needed.

Extend `ModelResponseReceived` payload:

```text
{
  "response_id": "...",
  "request_id": "model-request-0001"
}
```

The payload remains replay-safe because it contains only stable ids. It must not include model content, raw provider payloads, prompt text, context messages, or tool schemas.

## Replay Invariant

Strengthen the existing `model_request_order` invariant:

- Record prepared request ids by thread.
- `ModelResponseReceived` must contain a non-empty string `request_id`.
- `ModelErrorReceived` must contain a non-empty string `request_id`.
- Response/error request ids must reference a prepared request id in the same thread.

This keeps the invariant focused on event causality without executing model calls.

## Testing

Add tests that prove:

1. Runtime `ModelResponseReceived` includes the current `request_id`.
2. Replay rejects a response missing `request_id`.
3. Replay rejects a response whose `request_id` was not prepared.
4. Existing valid replay samples include matching request ids and still pass.

The tests should fail before implementation because successful response events currently omit `request_id`, and replay order validation does not require it.

## Non-Goals

- Do not include model response content in events.
- Do not change `ModelResponse` or provider contracts.
- Do not add provider adapters.
- Do not add cross-thread request correlation.
