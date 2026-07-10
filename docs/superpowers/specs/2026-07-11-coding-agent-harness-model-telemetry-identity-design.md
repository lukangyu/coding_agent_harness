# Coding Agent Harness Model Telemetry Identity Design

Status: approved for implementation

Date: 2026-07-11

## Problem

The runtime now sends configured model identity in every provider-neutral `ModelRequest`, but the model telemetry span still records only token and cache data. When a run uses multiple model identities over time, or when CLI settings change between runs, telemetry cannot show which provider/model produced a span.

This weakens diagnostics without improving privacy, because provider id and model id are already non-secret request metadata.

## Design

Keep the feature in existing modules:

- `telemetry/` owns the serializable span contract.
- `runtime/` owns model-call span creation.
- `model/` contracts stay unchanged.
- No new module is needed.

Extend `TelemetrySpan` with a defaulted metadata map:

```text
metadata: dict[str, Any] = {}
```

Runtime model spans include:

- `request_id`
- `provider_id`
- `model_id`

For successful calls, those fields come from the runtime's configured model identity. For `ModelError`, they still describe the configured request identity; the existing safe error object in the `cache` field continues to carry the provider id reported by the exception when available.

## Safety Boundary

Telemetry metadata must not include:

- prompt text
- context messages
- tool schemas
- stdout or stderr
- raw provider responses
- raw provider error messages
- secrets or credentials

This slice only records stable ids and configured model identity.

## Testing

Add integration coverage proving:

1. A successful `model.complete` span includes `metadata.request_id`, `metadata.provider_id`, and `metadata.model_id`.
2. A failed `ModelError` `model.complete` span includes the same configured identity metadata while preserving the existing safe error cache payload.

The tests should fail before implementation because telemetry spans currently do not serialize a `metadata` field.

## Non-Goals

- Do not add real model provider adapters.
- Do not change `ModelRequest` or `ModelResponse`.
- Do not add telemetry exporters.
- Do not store prompt or provider payload content in telemetry.
