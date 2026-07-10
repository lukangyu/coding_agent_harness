# Coding Agent Harness Command Timeout Design

Date: 2026-07-10

Status: design draft for incremental implementation

Related documents:

- `SPEC.md`
- `PLAN.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-execution-tool-result-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-command-result-classification-design.md`

## Purpose

This document specifies deterministic timeout handling for `run_command`.

The goal is to ensure command timeout is represented as a normal `RawToolResult`, so it can flow through governance, event logging, tool-result classification, context observation, telemetry, and replay without runtime exceptions escaping the tool chain.

## Problem

`WorkspaceHandlers.run_command` currently calls `subprocess.run(..., timeout=...)`. If the process exceeds the timeout, Python raises `subprocess.TimeoutExpired`.

That exception bypasses the established tool result pipeline:

```text
execution -> RawToolResult -> tool_result -> Observation -> context/events
```

For a coding agent, timeout is useful feedback. It should be visible as a failed command observation with classification `timeout`, not as an uncaught execution error.

## Design Decision

Handle `TimeoutExpired` inside `execution/handlers.py`.

`execution/` owns process management and timeout enforcement, so it should be the module that converts timeout exceptions into a raw tool result.

`tool_result/` already knows how to classify timeout when `RawToolResult.metadata["classification"] == "timeout"`, so no new top-level module or runtime branch is needed.

## Raw Result Shape

On timeout, `run_command` should return:

```text
tool_name: run_command
ok: false
stdout: captured stdout if available
stderr: command timed out after <n> seconds
exit_code: null
metadata:
  purpose: original purpose
  classification: timeout
  timeout_seconds: <n>
```

Captured stdout/stderr from `TimeoutExpired` may be bytes or strings depending on Python behavior. The handler should normalize them to strings before returning.

## Observation Behavior

The existing `ToolResultProcessor` should classify the result as `timeout` through existing command-result classification rules.

Model-visible content should start with:

```text
classification: timeout
exit_code: None
purpose: test

...
```

No runtime-specific timeout branch is needed.

## Testing Plan

Write tests before implementation:

1. Unit test: `WorkspaceHandlers.run_command` with a tiny timeout returns `RawToolResult(ok=False)` instead of raising.
2. Unit test: timeout raw result has `metadata["classification"] == "timeout"` and `metadata["timeout_seconds"]`.
3. Integration test: runtime observes a timed-out `run_command` as `classification: timeout`.

## Non-Goals

MVP does not implement:

- process-group termination for nested child processes
- streaming command output
- retry-after-timeout policy
- global run timeout
- platform-specific signal handling

## Acceptance Criteria

- `run_command` timeout does not escape as an exception.
- Timeout results enter the existing `RawToolResult -> Observation` path.
- Observation metadata includes classification `timeout`.
- Existing command classification behavior remains intact.
- `make test` passes without network access.
