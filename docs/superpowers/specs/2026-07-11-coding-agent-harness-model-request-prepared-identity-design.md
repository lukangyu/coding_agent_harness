# Coding Agent Harness Model Request Prepared Identity Design

Status: approved for implementation

Date: 2026-07-11

## Problem

`ModelRequestPrepared` is the replay-safe event emitted before a model provider call. It currently records cache and count diagnostics, but it does not include the configured model identity that is already present in `ModelRequest` and `model.complete` telemetry spans.

This leaves replay reports with enough information to check ordering and payload shape, but not enough to tell which configured provider/model a prepared request targeted.

## Design

Keep the feature in existing modules:

- `runtime/` owns `ModelRequestPrepared` event construction.
- `eval/` owns replay invariant validation for event payload shape.
- `model/` contracts stay unchanged.
- No new module is needed.

Extend the `ModelRequestPrepared` payload with two safe scalar fields:

- `provider_id`
- `model_id`

The event payload remains slim:

- `request_id`
- `provider_id`
- `model_id`
- `cache_prefix_hash`
- `estimated_tokens`
- `selected_blocks`
- `tool_schema_count`

## Replay Invariant

Update the existing `model_request_prepared_payload` invariant so these fields are required and must be strings. The invariant continues to reject:

- `messages`
- `tool_schemas`
- `content`

This keeps replay useful without storing prompt text, context messages, or full tool schemas.

## Testing

Add tests that prove:

1. Runtime `ModelRequestPrepared` events include the configured provider/model identity.
2. Replay payload validation rejects `ModelRequestPrepared` events missing identity fields.
3. Replay payload validation rejects non-string identity fields.

The tests should fail before implementation because runtime events do not include identity fields and replay validation does not require them.

## Non-Goals

- Do not include model request messages in events.
- Do not include tool schemas in events.
- Do not add provider adapters.
- Do not change telemetry span behavior.
