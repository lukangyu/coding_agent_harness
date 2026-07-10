# Coding Agent Harness Model Error Observation Design

Date: 2026-07-10

## Problem

The runtime currently depends on the provider-neutral `ModelProvider` port, but a provider failure can still escape the ReAct loop as an exception. A coding agent harness should make model failures replayable and model-safe in the same way it already handles invalid decisions and failed tool calls.

## Design

Handle `ModelError` inside the existing `runtime/` loop. Do not add a new module. `model/` already owns the provider-neutral error contract, and `runtime/` owns orchestration and conversion into observations/events.

When `ModelProvider.complete()` raises `ModelError`, runtime will:

- create a failed `Observation` with `tool_name="model"`
- append the observation to the append-only context ledger with `source="model"`
- emit a `ModelErrorReceived` event
- return `RunResult(status="model_error")`

The event payload must stay safe and replayable:

```json
{
  "request_id": "model-request-0001",
  "code": "rate_limited",
  "provider_id": "mock"
}
```

The raw provider message is intentionally not written to the event payload because model/provider errors may contain request snippets, headers, or other sensitive data. The model-visible observation uses the stable error code instead.

## Module Placement

- `model/`: keeps `ModelError` as the provider-neutral exception type.
- `runtime/`: catches `ModelError` and converts it into observation, event, ledger block, and terminal run status.
- `events/`: no schema change; stores the new event type.
- `context/`: no new behavior; receives the failed model observation through the existing ledger append API.

## Testing

Add an integration test with a failing provider. The test should prove that:

- `run_user_message()` does not raise
- result status is `model_error`
- a failed `model` observation exists
- `ModelErrorReceived` is replayable from the run result
- the context ledger contains a model observation block

Then run the targeted integration test, relevant runtime/model tests, full `make test`, and `git diff --check`.
