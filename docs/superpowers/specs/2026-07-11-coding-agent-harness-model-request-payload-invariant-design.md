# Coding Agent Harness Model Request Payload Invariant Design

Date: 2026-07-11

## Problem

`ModelRequestPrepared` is intentionally a slim diagnostic event. It should expose cache and sizing facts, not prompt text or full tool schemas. The runtime currently emits a safe payload, but replay invariants do not enforce that contract.

## Design

Extend existing `eval/replay.py` with a `model_request_prepared_payload` invariant.

For each `ModelRequestPrepared` event, require:

- `request_id` is a non-empty string
- `cache_prefix_hash` is a non-empty string
- `estimated_tokens` is a non-negative integer
- `selected_blocks` is a non-negative integer
- `tool_schema_count` is a non-negative integer

Reject payloads containing:

- `messages`
- `tool_schemas`
- `content`

The check reads JSONL events only. It does not execute tools, model calls, hooks, or projections.

## Testing

Add tests first:

- valid `ModelRequestPrepared` payload passes
- payload containing `messages` fails with `model_request_prepared_payload`
- malformed numeric fields fail with `model_request_prepared_payload`

Then update invariant count, run targeted tests, full `make test`, and `git diff --check`.
