# Coding Agent Harness Tool Argument Enum Validation Design

Date: 2026-07-10

Status: design draft for incremental implementation

Related documents:

- `SPEC.md`
- `PLAN.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tool-arg-type-validation-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tools-design.md`

## Purpose

This document specifies MVP enum validation for tool arguments.

The goal is to reject unsupported option values before governance and execution, while keeping the schema validator intentionally small.

## Problem

The runtime now validates required fields and basic property types. It still ignores allowed-value constraints.

For example, `run_command.purpose` is intended to describe command feedback as:

```text
test | lint | typecheck | build
```

But the current schema only declares it as a string. A typo such as `purpose="tests"` reaches execution and weakens downstream command-result classification.

## Design Decision

Extend the existing runtime validator to support a shallow `enum` property constraint.

Supported MVP schema subset becomes:

```text
required
properties.<name>.type
properties.<name>.enum
```

This remains in `ToolExecutionCoordinator._validate_args`. No new schema module is required for the MVP.

## Scope

MVP enum validation applies only to top-level tool argument properties.

It does not validate nested structures such as `update_plan.items[*].status`. That remains in the `update_plan` handler for now because nested JSON Schema support would add complexity beyond this increment.

## Error Shape

When a value is not in the enum:

```text
tool argument <field> must be one of: a, b, c
```

The validation failure uses the existing path:

```text
ToolValidationFailed event + failed Observation
```

## First Enum Schema

Add enum validation to:

```text
run_command.purpose = test | lint | typecheck | build
```

`purpose` remains optional. Omitted purpose is valid.

## Testing Plan

Write tests before implementation:

1. Unit test: `run_command` with `purpose="tests"` fails before policy evaluation.
2. Unit test: `run_command` with `purpose="test"` still passes validation and reaches execution.
3. Integration test: runtime surfaces invalid purpose as a validation observation.

## Non-Goals

MVP does not implement:

- nested enum validation
- enum validation for array items
- full JSON Schema
- coercion or aliasing such as `tests -> test`
- localized error messages

## Acceptance Criteria

- Enum values are checked before governance.
- `run_command.purpose` rejects unsupported values.
- Valid and omitted purpose values still work.
- Existing type validation remains unchanged.
- `make test` passes without network access.
