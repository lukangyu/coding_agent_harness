# Coding Agent Harness Model Event Payload Invariant Design

Status: approved for implementation

Date: 2026-07-11

## Problem

The harness already keeps `ModelRequestPrepared` events slim, and recent work correlates `ModelResponseReceived` and `ModelErrorReceived` by `request_id`. However, replay does not yet validate that response/error model lifecycle events remain slim.

Without an invariant, a future runtime change could accidentally place prompt text, model output content, raw provider payloads, messages, tool schemas, or raw error messages into model lifecycle events.

## Design

Keep this in the existing `eval/` module:

- `runtime/` already emits slim response/error events.
- `eval/replay.py` owns event-shape validation.
- No new module is needed.

Add a replay invariant:

```text
model_event_payload
```

It validates:

- `ModelResponseReceived` contains non-empty string `request_id` and `response_id`.
- `ModelErrorReceived` contains non-empty string `request_id` and `code`.
- Both event types reject dangerous or bulky fields.

Forbidden fields:

- `content`
- `messages`
- `tool_schemas`
- `raw_response`
- `raw_error`
- `message`
- `prompt`
- `stdout`
- `stderr`

This complements, but does not replace, the existing secret-like payload invariant.

## Testing

Add replay tests proving:

1. A valid model response event passes.
2. A valid model error event passes.
3. A response event with `content` fails.
4. An error event with raw `message` fails.
5. Missing required ids fail.

The tests should fail before implementation because replay currently does not validate model response/error payload shapes.

## Non-Goals

- Do not change runtime event payloads.
- Do not add provider adapters.
- Do not inspect or parse model response content.
- Do not execute model calls during replay.
