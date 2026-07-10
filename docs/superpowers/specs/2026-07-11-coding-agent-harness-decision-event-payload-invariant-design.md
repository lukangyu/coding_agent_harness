# Coding Agent Harness Decision Event Payload Invariant Design

Status: approved for implementation

Date: 2026-07-11

## Problem

The replay evaluator already validates slim tool lifecycle events, model request diagnostics, and model response/error events. Decision lifecycle events are still unchecked.

Decision events are close to raw model output. If a future runtime change records a full malformed model response, raw decision object, tool arguments, prompt content, or response content in `InvalidDecisionReceived` or `DecisionRepaired`, the event log could become bulky and unsafe.

## Design

Keep this in the existing `eval/` module:

- `runtime/` continues emitting current decision lifecycle events.
- `decision/` parser contracts stay unchanged.
- `eval/replay.py` owns replay event-shape validation.
- No new module is needed.

Add a replay invariant:

```text
decision_event_payload
```

It validates:

- `InvalidDecisionReceived` contains non-empty string `response_id` and `reason`.
- `DecisionRepaired` contains non-empty string `response_id` and `repair_reason`.
- Both event types reject dangerous or bulky fields.

Forbidden fields:

- `content`
- `messages`
- `raw_response`
- `raw_decision`
- `decision`
- `tool_call`
- `tool_call_id`
- `tool_name`
- `args`
- `prompt`
- `stdout`
- `stderr`

The failure message must not echo the offending payload.

## Testing

Add replay tests proving:

1. Valid invalid-decision and repair events pass.
2. Missing required ids/reasons fail.
3. Raw decision payloads fail without echoing their content.

The tests should fail before implementation because replay currently does not validate decision event payloads.

## Non-Goals

- Do not change parser behavior.
- Do not change runtime decision handling.
- Do not store or inspect raw model response content during replay.
- Do not add a new decision event subsystem.
