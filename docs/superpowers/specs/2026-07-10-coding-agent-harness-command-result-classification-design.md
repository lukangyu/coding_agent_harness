# Coding Agent Harness Command Result Classification Design

Date: 2026-07-10

Status: design draft for incremental implementation

Related documents:

- `SPEC.md`
- `PLAN.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-execution-tool-result-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tools-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-runtime-design.md`

## Purpose

This document specifies command result classification for `run_command`.

The goal is to make test, lint, typecheck, and build feedback more useful to the model without adding separate tools such as `run_tests` or creating a second execution path.

## Problem

`run_command` currently returns raw stdout, stderr, exit code, and purpose metadata. The `ToolResultProcessor` truncates and artifact-backs large output, but it does not classify command feedback.

That means a coding agent must infer whether a failed command is a test failure, lint failure, type error, build failure, timeout, or generic command failure from raw text alone. This weakens the edit-run-fix loop.

## Design Decision

Add command result classification inside `tool_result/`.

```text
execution/      -> runs command and returns RawToolResult
tool_result/    -> classifies RawToolResult into model-safe Observation
runtime/        -> remains a coordinator; no command-specific branches
tools/          -> still exposes only run_command
```

No new top-level module is needed. The existing `ToolResultProcessor` already owns the RawToolResult-to-Observation transformation.

## Classification Inputs

The classifier may use:

- `RawToolResult.tool_name`
- `RawToolResult.ok`
- `RawToolResult.exit_code`
- `RawToolResult.stdout`
- `RawToolResult.stderr`
- `RawToolResult.metadata["purpose"]`

It must not execute commands, inspect files, call the model, or mutate state.

## MVP Classifications

Recommended normalized values:

```text
command_succeeded
command_failed
test_passed
test_failed
lint_passed
lint_failed
typecheck_passed
typecheck_failed
build_passed
build_failed
timeout
command_not_found
permission_denied
```

Rules:

- `purpose=test` and `exit_code=0` -> `test_passed`
- `purpose=test` and `exit_code!=0` -> `test_failed`
- `purpose=lint` and `exit_code=0` -> `lint_passed`
- `purpose=lint` and `exit_code!=0` -> `lint_failed`
- `purpose=typecheck` and `exit_code=0` -> `typecheck_passed`
- `purpose=typecheck` and `exit_code!=0` -> `typecheck_failed`
- `purpose=build` and `exit_code=0` -> `build_passed`
- `purpose=build` and `exit_code!=0` -> `build_failed`
- stderr/stdout containing `command not found` -> `command_not_found`
- stderr/stdout containing `permission denied` -> `permission_denied`
- stderr/stdout containing timeout markers or metadata classification `timeout` -> `timeout`
- otherwise `ok=True` -> `command_succeeded`
- otherwise -> `command_failed`

Purpose-specific classification should win over generic command failure, except for timeout, command-not-found, and permission-denied diagnostics.

## Observation Shape

The observation should remain bounded and artifact-backed through the existing processor.

For `run_command`, prepend a compact header:

```text
classification: test_failed
exit_code: 1
purpose: test

<bounded stdout/stderr content>
```

Observation metadata should include:

```text
classification
exit_code
purpose
```

This makes the classification machine-readable while keeping the content useful to the model.

## Runtime And Event Behavior

Runtime behavior does not change. It still calls:

```text
dispatcher.execute -> ToolResultProcessor.process -> Observation
```

Existing events are sufficient:

- `RawToolResultReceived`
- `ObservationCreated`

The MVP does not require a new event type. If later evaluation needs classification-specific events, they can be derived from observation metadata or added without changing execution.

## Testing Plan

Write tests before implementation:

1. Unit test: `purpose=test` with nonzero exit code becomes `test_failed`.
2. Unit test: `purpose=typecheck` with zero exit code becomes `typecheck_passed`.
3. Unit test: command-not-found text wins over generic failure.
4. Integration test: runtime executing failing `run_command(..., purpose="test")` appends an observation containing `classification: test_failed`.

## Non-Goals

MVP does not implement:

- separate `run_tests`, `run_lint`, `run_typecheck`, or `run_build` tools
- language-specific parsers for pytest, mypy, eslint, or compilers
- automatic retry or repair
- model-based classification
- storing full structured diagnostics for each failing test

## Acceptance Criteria

- Classification is implemented in `tool_result/`.
- `run_command` remains the only command execution tool.
- Observation metadata includes `classification`, `exit_code`, and `purpose` for command results.
- Model-visible content includes a compact classification header.
- Existing truncation and artifact behavior still apply.
- `make test` passes without network access.
