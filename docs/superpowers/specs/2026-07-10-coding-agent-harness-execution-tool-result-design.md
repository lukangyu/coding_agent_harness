# Coding Agent Harness Execution And Tool Result Design

Date: 2026-07-10

Status: draft for user review

Related documents:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-architecture-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tools-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-runtime-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-events-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-governance-design.md`

## Purpose

This document specifies the first design pass for `execution/` and `tool_result/`.

These modules are specified together because every approved tool call follows the same boundary:

```text
ApprovedToolCall -> execution/ -> RawToolResult -> tool_result/ -> Observation
```

`execution/` performs approved side effects or reads. `tool_result/` turns raw outputs into safe, bounded, model-consumable observations.

## Core Decisions

1. `execution/` only receives approved calls.
2. `execution/` is still a final safety boundary and may fail closed on sandbox or timeout violations.
3. Workspace, edit, thread, memory, artifact, and control tools all use the same execution result contract.
4. `tool_result/` is the only module that prepares raw outputs for the model context.
5. Raw results and observations are separate artifacts.
6. Large raw results should be stored or referenced, not blindly appended to context.
7. Test, lint, typecheck, and build output are represented through `run_command(..., purpose=...)`, not separate tools.

## execution/ Responsibilities

`execution/` owns:

- dispatching `ApprovedToolCall` to the correct handler
- local file reads and writes through implementation domains
- local command execution
- command timeout enforcement
- cwd and workspace scope checks
- process result capture
- execution sandbox interface
- workspace checkpoint interface
- handler error normalization
- producing `RawToolResult`

`execution/` does not own:

- tool visibility
- approval policy
- model-visible tool schema selection
- decision validation
- result summarization
- context mutation
- event persistence
- long-term memory semantics

## tool_result/ Responsibilities

`tool_result/` owns:

- converting `RawToolResult` into `Observation`
- truncating large outputs
- redacting sensitive content
- classifying command outcomes
- extracting concise summaries
- preserving raw-result references
- attaching artifact references
- producing model-safe error observations

`tool_result/` does not own:

- executing commands
- approving tool calls
- retrying model decisions
- deciding run state
- storing context blocks directly
- implementing tool handlers

## Execution Boundary

The input to execution is:

```text
ApprovedToolCall
```

Recommended fields:

```text
tool_call_id
tool_name
tool_kind
args
approval_context
session_id
thread_id
run_id
turn_id
idempotency_key
metadata
```

The output from execution is:

```text
RawToolResult
```

Recommended fields:

```text
tool_call_id
tool_name
status
started_at
ended_at
duration_ms
stdout
stderr
exit_code
structured_data
raw_artifact_refs
error
metadata
```

Not every field applies to every tool.

## Handler Dispatch

`execution/` should use a single dispatcher.

Conceptual flow:

```text
ApprovedToolCall
 -> ExecutionDispatcher
 -> handler selected by ToolRegistry metadata
 -> RawToolResult
```

Handlers are implementation details behind registered tools.

The dispatcher must not bypass governance. It should not accept arbitrary `ToolCall` values.

## Implementation Domains Behind Tools

The system has one tool abstraction, but different implementation domains.

### workspace domain

Implements read-only inspection:

- read file content
- list files
- search text
- summarize git status
- summarize git diff

### edit domain

Implements file modification:

- write file
- apply patch
- create checkpoint
- rollback to checkpoint

### execution domain

Implements local command execution:

- run command
- capture stdout/stderr
- capture exit code
- enforce timeout
- classify process failure

### control domain

Implements runtime-facing control tools:

- finish
- ask user
- update plan
- request approval

Control tools may return structured results that runtime interprets as state transitions.

### thread domain

Implements worker-thread operations:

- spawn worker thread
- send thread message
- read thread messages
- stop thread
- merge thread result

The actual thread lifecycle belongs to `session/` and `thread/`. Execution only calls their ports.

### memory domain

Implements memory operations:

- write scratchpad memory
- search memory
- summarize thread

Long-term vector memory is deferred.

### artifact domain

Implements artifact reads and listing:

- read artifact
- list artifacts

Artifact creation may happen automatically from large raw results.

## Sandbox Scope

MVP sandboxing is an interface plus conservative local checks.

`execution/` should support:

```text
workspace_root
allowed_cwd
path normalization
timeout
max_output_bytes
environment filtering
write permission checks
```

The MVP may run on the host process, but the interface must allow future Docker or process sandbox replacement.

The sandbox is defense in depth after governance:

```text
governance approval -> execution sandbox -> handler result
```

## Command Execution

`run_command` is the single command tool.

Arguments:

```text
command
cwd
timeout
purpose
```

`purpose` is metadata, not a separate execution path.

Recommended purpose values:

```text
test
lint
typecheck
build
inspect
format
other
```

Command result classification happens in `tool_result/`.

## File Writes And Patches

`write_file` and `apply_patch` are edit tools.

Execution requirements:

- normalize target paths
- ensure target path is inside allowed workspace scope
- create or reference a checkpoint before destructive edits
- return changed path metadata
- return enough failure detail for recovery

The exact patch format belongs to `edit/`, but execution coordinates the handler call and captures the result.

## Workspace Checkpoints

`execution/` should expose a checkpoint port.

MVP checkpoint behavior may be minimal:

```text
create_checkpoint(reason, paths=None) -> checkpoint_id
rollback_to_checkpoint(checkpoint_id) -> RawToolResult
```

The checkpoint implementation may start as git-diff based or file-backed.

The design goal is that risky edits can be reversed through a tool-visible mechanism.

## RawToolResult

`RawToolResult` is for system audit and downstream processing.

It may contain large or sensitive data. It should not be appended directly to context.

For large payloads:

```text
RawToolResult -> artifact store -> raw_artifact_ref
```

Events may record references and summaries rather than full payloads.

## Observation

`Observation` is the model-facing result.

Recommended fields:

```text
observation_id
tool_call_id
tool_name
status
summary
content
truncated
redactions
artifact_refs
classification
metadata
```

`Observation` is appended to `ContextLedger` by the runtime.

## Redaction

`tool_result/` should support deterministic redaction rules.

Examples:

- environment variable secrets
- API keys
- tokens
- credentials in URLs
- long binary blobs
- private key blocks

The MVP may use simple pattern-based redaction.

Redaction must be recorded:

```text
redactions = [{kind, count, policy}]
```

## Truncation

Tool output must be bounded before reaching context.

Recommended rules:

- preserve exit code and status
- preserve first useful lines
- preserve last useful lines for failures
- store full output as artifact when needed
- mark `truncated=true`
- include byte or line counts

Truncation must be deterministic for tests.

## Summary

`tool_result/` may produce summaries for large outputs.

MVP summaries should be deterministic and rule-based:

- command succeeded or failed
- exit code
- key stderr lines
- changed files
- number of matches
- number of files listed

Model-generated summarization is deferred.

## Classification

`tool_result/` should classify outcomes to help runtime and eval.

Suggested classifications:

```text
success
user_error
tool_error
timeout
permission_denied
sandbox_violation
not_found
validation_error
test_passed
test_failed
build_failed
partial
```

Classification is not a replacement for raw status. It is a normalized label for downstream logic.

## Error Handling

Execution errors become `RawToolResult(status="error")`, not uncaught runtime crashes, unless the error is a harness invariant violation.

Examples:

- file not found
- command timed out
- permission denied
- invalid cwd
- patch failed
- handler exception

`tool_result/` then produces a safe observation explaining the failure.

## Idempotency

Execution should receive an `idempotency_key`.

MVP use:

- record the key in events
- avoid accidental duplicate execution during resume when possible
- ensure replay never re-executes side effects

Replay uses event records, not execution handlers.

## Relationship To tools/

`tools/` defines the public capability and schema.

`execution/` implements the handler behind a registered tool.

`tool_result/` knows enough about tool kinds to process raw results, but it should not become a second tool registry.

## Relationship To governance/

`execution/` only receives `ApprovedToolCall`.

If execution detects a sandbox violation, it may still fail closed.

`tool_result/` may apply redaction rules provided by governance hooks.

## Relationship To runtime/

`runtime/` coordinates the sequence:

```text
ApprovedToolCall
 -> execution/
 -> RawToolResultReceived
 -> tool_result/
 -> ToolResultProcessed
 -> ObservationRecorded
 -> context append
```

Runtime owns state transitions. Execution and result processing return facts.

## Relationship To events/

Execution should produce or coordinate:

```text
ToolCallExecuted
ToolExecutionFailed
RawToolResultReceived
WorkspaceCheckpointCreated
WorkspaceCheckpointRestored
```

Tool result processing should produce or coordinate:

```text
ToolResultProcessed
ToolResultRedacted
ToolResultTruncated
ObservationRecorded
```

The exact emission owner may be `runtime/`.

## Relationship To artifact/

Large raw outputs and generated files can become artifacts.

`tool_result/` may request artifact creation when:

- output exceeds context limits
- output is binary
- output should be preserved for audit
- model only needs a summary plus reference

Artifact storage owns persistence. `tool_result/` owns deciding what is safe to expose.

## Relationship To eval/

Eval should assert:

- denied calls never reach execution
- approved calls produce raw result events
- raw results are not appended directly to context
- large outputs are truncated deterministically
- redactions are recorded
- replay does not re-run commands or writes

## MVP Requirements

The MVP must implement:

- `ExecutionDispatcher` interface
- `ApprovedToolCall` input contract
- `RawToolResult` schema
- local handler interfaces for built-in tools
- command timeout support
- workspace path normalization
- sandbox scope interface
- checkpoint interface
- `ToolResultProcessor`
- `Observation` schema
- deterministic truncation
- deterministic redaction
- raw-result artifact reference interface
- output classification

The MVP may defer:

- Docker sandbox
- remote execution
- LSP-backed workspace tools
- streaming command output
- rich terminal emulation
- model-generated result summaries
- binary artifact previews
- distributed execution workers

## Testing Requirements

Execution and tool-result behavior must be testable without real LLMs.

Tests should cover:

- approved read tool returns raw result and observation
- unapproved call cannot enter dispatcher
- command timeout becomes a timeout observation
- command purpose `test` with failing exit code becomes `test_failed`
- large stdout is truncated and artifact reference is preserved
- secret-like text is redacted before observation
- patch failure becomes recoverable observation
- path traversal outside workspace is blocked
- checkpoint can be created and rollback interface is called
- replay uses recorded raw result instead of executing command again

## Open Questions For Adjacent Modules

These details require later module discussions:

- exact checkpoint implementation
- exact patch format
- exact artifact store layout
- maximum observation size defaults
- default command timeout
- allowed environment variables for subprocesses
- whether `write_file` append mode is allowed by default
- exact redaction rule set

## Acceptance Criteria

This execution/tool-result design is accepted when:

- approved calls are the only execution inputs
- all built-in tool kinds can produce `RawToolResult`
- raw results and observations are separate
- model-visible observations are bounded and redacted
- command execution is represented by one `run_command` tool
- test/build/lint/typecheck output is classified, not modeled as separate tools
- replay can avoid re-executing side effects
