# Coding Agent Harness Model Error Telemetry Design

Date: 2026-07-11

## Problem

Runtime records `model.complete` telemetry spans when a provider returns `ModelResponse`, but a `ModelError` path currently returns before telemetry is written. That makes failed model calls visible in events and context, but missing from the trace sidecar.

## Design

Use the existing `telemetry/` store and `runtime/` orchestration. Do not add a new module.

When `ModelProvider.complete()` raises `ModelError`, runtime will append a `model.complete` span with:

- the same trace/span id format as successful model calls
- unknown token and cache fields
- a small safe error marker in existing fields

Because `TelemetrySpan` is intentionally small and has no metadata field, the MVP will encode the safe error marker in `cache`:

```json
{"error": {"code": "rate_limited", "provider_id": "mock"}}
```

The raw provider message must not be written to telemetry.

## Boundaries

- `runtime/` decides when to record success or failure spans.
- `telemetry/` remains a simple JSONL sidecar.
- `model/` stays provider-neutral and does not know telemetry.

## Testing

Add a runtime integration test assertion that a failing provider writes a `model.complete` span with unknown tokens and safe error cache metadata. Then run targeted tests, full `make test`, and `git diff --check`.
