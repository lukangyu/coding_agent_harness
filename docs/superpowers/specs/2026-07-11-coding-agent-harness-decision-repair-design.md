# Coding Agent Harness Decision Repair Design

Date: 2026-07-11

## Problem

`SPEC.md` assigns bounded repair and normalization to `decision/`, but the current parser only accepts the exact canonical shape:

```json
{"decision": {"tool_name": "finish", "args": {"message": "done"}}}
```

Real model adapters often return semantically equivalent but slightly flatter payloads. The harness should repair a narrow, deterministic subset before declaring the decision invalid.

## Design

Implement bounded repair in the existing `decision/` module:

- keep `DecisionParser.parse()` for existing callers
- add `DecisionParser.parse_result()` for callers that need repair metadata
- add a small default repairer that only wraps a top-level tool call:

```json
{"tool_name": "finish", "args": {"message": "done"}}
```

into:

```json
{"decision": {"tool_name": "finish", "args": {"message": "done"}}}
```

Runtime will use `parse_result()` and emit `DecisionRepaired` when repair occurs. The repaired decision then continues through the normal tool resolution, governance, execution, observation, and event path.

## Boundaries

- `decision/` owns repair and validation.
- `runtime/` owns the replayable event.
- `model/` remains provider-neutral and does not know repair rules.
- `tools/` remains unchanged; unknown repaired tool names are still resolved or rejected by `ToolRegistry`.

This is intentionally not a prompt-level repair loop and not an LLM retry. It is a deterministic local normalizer with one bounded rule.

## Testing

Add tests first:

- parser returns a repaired `ToolCall` and repair metadata for top-level tool-call payloads
- parser still rejects missing tool names
- runtime emits `DecisionRepaired` and completes the repaired tool call

Then run targeted tests, full `make test`, and `git diff --check`.
