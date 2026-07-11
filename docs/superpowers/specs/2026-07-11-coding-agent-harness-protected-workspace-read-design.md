# Coding Agent Harness Protected Workspace Read Design

Status: implemented

Date: 2026-07-11

## Problem

The workspace credential store lives at `.coding-agent/credentials.json`. It is
ignored by Git and written with restrictive permissions, but the Agent-facing
workspace tools can currently read or discover it. Arbitrary credential values
that do not match the bounded output-redaction patterns can therefore enter the
model-visible ContextLedger.

This contradicts the SPEC requirement to deny credential-file reads unless
explicitly allowed. Redaction is defense in depth; it is not authorization.

## Decision

Keep the responsibility in the existing execution boundary:

- `SandboxPolicy` owns canonical protected-path classification and denied read
  resolution.
- `WorkspaceHandlers` applies that policy to direct reads and filters protected
  files from file listing and text search.
- `ToolResultProcessor` remains responsible for output redaction after an
  allowed execution; it does not decide whether a resource may be read.
- `governance/` continues to decide whether a ToolCall may execute, while the
  sandbox enforces resource-level constraints that require filesystem
  canonicalization.

No new module is needed. The rule belongs beside existing workspace path escape
and timeout rules in `execution/sandbox.py`.

## Protected Path Contract

The MVP has one package-owned protected relative path:

```text
.coding-agent/credentials.json
```

`SandboxPolicy.resolve_read_path(path)` first performs existing workspace
containment checks and then compares the canonical resolved path with canonical
protected paths. A protected target raises `SandboxViolation` with stable code
`protected_path`. Canonical comparison also rejects an in-workspace symlink
alias to the credential file.

There is no Agent-callable or workspace-configured bypass in this feature.
Credential management remains available only through the host CLI
`credentials set/status/clear` ingress.

## Tool Behavior

- `read_file` returns a failed sandbox observation and no file content.
- `list_files` omits protected paths.
- `rg_search` excludes the protected path in both the ripgrep and Python
  fallback implementations.
- Other ordinary workspace files retain their existing behavior.

The failure observation may contain the stable violation code and requested
relative path, but never credential content.

## Security Boundary

This feature protects Agent-facing workspace read/query tools. It does not turn
the current host-process command runner into an OS sandbox. A shell command can
still access host resources until command governance and process isolation are
hardened separately. README/SPEC must not claim otherwise.

## Deterministic Tests

Tests use no model network calls and prove:

1. direct protected reads are rejected;
2. a symlink alias is rejected;
3. file listing and ripgrep/Python search do not expose credential content;
4. an end-to-end ReAct call records a failed observation without appending the
   secret to ContextLedger;
5. ordinary workspace reads and searches continue to work.

## Deferred

- general user-configured secret path policy;
- OS keychain integration;
- shell command filesystem/network isolation;
- Docker or namespace sandboxing.
