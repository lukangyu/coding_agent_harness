# Coding Agent Harness Execution Sandbox Policy Design

Status: planned

## Goal

Add a small execution sandbox policy interface that centralizes local path and command safety checks before workspace handlers touch the filesystem or spawn a subprocess.

The MVP remains host-process based:

```text
governance -> ApprovedToolCall -> execution dispatcher -> SandboxPolicy -> handler
```

## Motivation

The harness already has governance, approval, path traversal checks, command timeouts, and classified tool results. However, the safety checks live directly inside `WorkspaceHandlers`. That makes the execution boundary harder to explain and harder to replace with a Docker/process sandbox later.

A coding agent should have an explicit defense-in-depth boundary after governance:

- governance decides whether the agent is allowed to attempt a tool call
- sandbox policy decides whether local execution constraints permit the operation
- handlers perform the actual read/write/process work

## Design

Create `execution/sandbox.py` with:

- `SandboxViolation`
  - carries a stable `code`
- `SandboxPolicy`
  - `workspace_root`
  - `default_timeout_seconds`
  - `max_timeout_seconds`
  - `resolve_workspace_path(path)`
  - `normalize_timeout(value)`
  - `check_command(cmd)`

`WorkspaceHandlers` should receive an optional policy:

```text
WorkspaceHandlers(workspace_root, timeout_seconds=30, sandbox_policy=None)
```

If omitted, it creates a default policy.

## MVP Rules

Path rules:

- resolved paths must stay under `workspace_root`
- path escape raises `SandboxViolation(code="path_escape")`

Timeout rules:

- default timeout comes from the handler default
- per-call timeout must be clamped to `max_timeout_seconds`
- negative timeout is rejected with `SandboxViolation(code="invalid_timeout")`

Command rules:

- empty command is rejected with `SandboxViolation(code="empty_command")`
- commands containing NUL bytes are rejected with `SandboxViolation(code="invalid_command")`

Dangerous shell semantics such as destructive recursive deletion remain in governance for this slice.

## Handler Behavior

Handlers should turn sandbox violations into failed `RawToolResult` values when invoked through normal tool methods, rather than leaking exceptions from the tool execution chain.

For backward compatibility, the private path resolver may still raise `SandboxViolation` for direct low-level calls and tests.

Failed sandbox results should include:

```text
metadata = {
  "classification": "sandbox_violation",
  "sandbox_code": <stable code>
}
```

## Module Boundary

Use a new `execution/sandbox.py` module.

Reason:

- `execution/handlers.py` owns concrete local handlers.
- `execution/sandbox.py` owns reusable policy checks.
- `governance/` remains about tool visibility, risk, approval, and hooks.
- `tool_result/` remains about result shaping after execution.

## Test Plan

Unit tests should prove:

1. workspace path escapes are rejected by policy
2. handler read/write path escapes return failed sandbox results
3. command timeout values are clamped to policy max
4. empty commands return failed sandbox results without spawning subprocesses
5. negative timeouts return failed sandbox results

## Non-Goals

- Docker sandbox implementation
- process namespace isolation
- network isolation
- resource cgroups
- shell parsing beyond minimal validation
- moving dangerous command detection out of governance
