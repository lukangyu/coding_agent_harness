# Event Secret Invariant Design

Status: planned

Date: 2026-07-10

## Goal

Add a replay invariant that detects obvious secret-like values in event payloads.

`tool_result/` now redacts model-facing observations and artifacts. Events are a separate persistence surface: they may contain previews, reasons, ids, metadata, or error messages. The eval layer should be able to detect if obvious secrets are accidentally written to event payloads.

## Architecture Decision

Add the check to the existing `eval/replay.py` invariant evaluator.

Do not change event writing in this slice:

- `events/` remains a generic JSONL store.
- `runtime/`, `governance/`, and `execution/` keep emitting events as they do today.
- `eval/` checks replayed event facts and reports violations.

This keeps the feature testable and non-invasive:

```text
JSONL events -> replay invariants -> secret_like_event_payload failure
```

## Invariant

Add:

```text
secret_like_event_payload
```

For every event, serialize `event.payload` deterministically and scan for common secret-like patterns:

- `Authorization: Bearer <value>`
- `<NAME_WITH_TOKEN_OR_SECRET_OR_PASSWORD_OR_API_KEY>=<value>`
- standalone `sk-...` API key-like values

If a match exists, report:

```text
invariant_id = "secret_like_event_payload"
event_sequence = <sequence>
message = "secret-like value found in event payload at sequence <sequence>"
```

The report must not echo the matched secret value.

## Report Count

`evaluate_replay_invariants` should now check three invariants:

1. `tool_lifecycle_order`
2. `budget_exceeded_payload`
3. `secret_like_event_payload`

## Testing Plan

Add tests that prove:

1. Valid traces now report `checked_invariant_count == 3`.
2. A payload containing `OPENAI_API_KEY=sk-secret` fails without echoing `sk-secret`.
3. CLI `replay --check` returns exit code `1` for secret-bearing payloads.

## Deferred

- configurable secret rules
- event-write-time redaction
- entropy-based detection
- scanner reuse across `tool_result/` and `eval/`
