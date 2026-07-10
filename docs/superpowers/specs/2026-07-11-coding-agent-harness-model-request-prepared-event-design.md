# Coding Agent Harness Model Request Prepared Event Design

Date: 2026-07-11

## Problem

Runtime now builds provider-neutral `ModelRequest` values from `ContextWindowProjection`, but the event stream only records `ModelResponseReceived` after the provider returns. Replay and diagnostics cannot see which cache prefix, context-window size, or visible tool menu was sent into a model call.

## Design

Emit a slim `ModelRequestPrepared` event immediately before `ModelProvider.complete()`.

The event payload includes only replay-safe diagnostics:

```json
{
  "request_id": "model-request-0001",
  "cache_prefix_hash": "...",
  "estimated_tokens": 12,
  "selected_blocks": 1,
  "tool_schema_count": 2
}
```

It must not include message content, tool argument values, raw prompt text, or full tool schemas.

## Boundaries

- `runtime/` emits the event because it orchestrates model requests.
- `context/` still owns projection and diagnostics.
- `events/` remains a generic JSONL append-only store.
- `model/` remains provider-neutral and does not know event storage.

## Testing

Add an integration test assertion that a normal run emits `ModelRequestPrepared` before `ModelResponseReceived`, with cache/context/tool counts and without message content. Then run targeted tests, full `make test`, and `git diff --check`.
