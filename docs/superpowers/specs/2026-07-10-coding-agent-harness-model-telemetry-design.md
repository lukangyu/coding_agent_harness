# Model Telemetry Design

Status: planned

Date: 2026-07-10

## Goal

Record model usage and cache metrics in telemetry spans.

The model contracts already include `ModelResponse.usage` and `ModelResponse.cache`, and telemetry spans already have `tokens` and `cache` fields. Runtime currently records tool-chain spans but does not record model-call spans. This slice connects the existing contracts.

## Architecture Decision

Keep the change in `runtime/react_runtime.py`.

- `model/` defines provider-neutral response usage/cache fields.
- `telemetry/` stores sidecar spans.
- `runtime/` owns the model call and therefore knows when to emit the model span.

Do not add a new telemetry collector or provider adapter in this slice.

## Behavior

After every successful `model.complete(...)` call, runtime appends a telemetry span:

```text
name = "model.complete"
trace_id = "trace-model-request-0001"
span_id = "model-request-0001-span-model"
latency_ms = 0
tokens = response.usage
cache = response.cache
```

If a provider reports unknown values, the span records those unknown values exactly. If a provider reports concrete metrics, the span persists them unchanged.

## Event Relationship

The existing `ModelResponseReceived` event remains the runtime fact. Telemetry is sidecar diagnostics, not the source of truth.

## Testing Plan

Add an integration test that uses a custom provider returning:

```python
usage={"input_tokens": 10, "output_tokens": 4, "total_tokens": 14}
cache={"cached_input_tokens": 6, "cache_hit": True}
```

Then verify `.coding-agent/telemetry.jsonl` contains a `model.complete` span with those fields.

## Deferred

- real provider adapters
- actual latency measurement
- model error telemetry
- cost accounting
- aggregate run metrics
