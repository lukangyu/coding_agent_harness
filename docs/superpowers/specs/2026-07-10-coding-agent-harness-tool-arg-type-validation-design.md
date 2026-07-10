# Coding Agent Harness Tool Argument Type Validation Design

Date: 2026-07-10

Status: design draft for incremental implementation

Related documents:

- `SPEC.md`
- `PLAN.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tools-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-runtime-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tool-policy-contracts-design.md`

## Purpose

This document specifies basic tool argument type validation.

The goal is to reject obviously malformed tool calls before governance and execution, while keeping the MVP schema validator small and explainable.

## Problem

The runtime currently validates required arguments and string fields. Other schema types such as `array`, `integer`, `boolean`, and `object` are not checked before execution.

That pushes predictable validation work into handlers. For example, `update_plan.items` is declared as an array in the tool schema, but a string value reaches the control handler before failing.

This weakens the responsibility chain:

```text
decision -> tools/schema validation -> governance -> execution
```

Governance should not evaluate malformed tool calls when the schema already says they are invalid.

## Design Decision

Extend the existing runtime validation helper.

The MVP does not need a new schema module or a full JSON Schema implementation. The existing `ToolExecutionCoordinator._validate_args` remains the validation point for the current tool-chain implementation.

Supported schema subset:

```text
required
properties.<name>.type
```

Supported types:

```text
string
array
integer
boolean
object
number
```

Unknown schema types should be ignored in the MVP rather than failing closed, because existing tool schemas may be informal.

## Validation Rules

Rules:

- Missing required fields still return `missing required tool argument: <name>`.
- `string` requires `str`.
- `array` requires `list`.
- `integer` requires `int`, but not `bool`.
- `boolean` requires `bool`.
- `object` requires `dict`.
- `number` requires `int` or `float`, but not `bool`.

Error shape:

```text
tool argument <field> must be <type>
```

The validation result should become the existing `ToolValidationFailed` event and failed `Observation`. No new event type is needed.

## Module Placement

Implementation stays in:

```text
src/coding_agent_harness/runtime/react_runtime.py
```

This is acceptable for the MVP because `ToolExecutionCoordinator` already owns the transition from resolved tool call to governance. A future refactor may extract this into `tools/schema.py` if validation grows into a real subsystem.

## Testing Plan

Write tests before implementation:

1. Unit/integration test: `update_plan.items` as a string fails with `tool argument items must be array`.
2. Unit/integration test: `workspace_summary.max_files` as a string fails with `tool argument max_files must be integer`.
3. Unit test: a custom boolean schema rejects non-boolean values before policy evaluation.

## Non-Goals

MVP does not implement:

- full JSON Schema
- nested item schemas
- enum validation
- min/max constraints
- oneOf/anyOf/allOf
- coercion from strings to numbers

## Acceptance Criteria

- Array, integer, boolean, object, and number types are checked before governance.
- Existing required and string validation still works.
- Invalid tool calls produce `ToolValidationFailed`.
- Runtime and handler behavior for valid calls remains unchanged.
- `make test` passes without network access.
