# Coding Agent Harness Execution And Artifact Contracts Design

Date: 2026-07-10

Status: draft for user review

Related documents:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-execution-tool-result-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-workspace-edit-artifact-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-core-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-event-payload-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tool-policy-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-context-prompt-contracts-design.md`

## Purpose

This document specifies the detailed contracts for `execution/`, `tool_result/`, `workspace/`, `edit/`, and `artifact/`.

The goal is to make approved side effects safe, auditable, bounded, and replayable:

```text
ApprovedToolCall
 -> ExecutionDispatcher
 -> RawToolResult
 -> ToolResultProcessor
 -> Observation
 -> ContextBlock
```

Large or sensitive content is stored as artifacts and referenced by id.

## Core Decisions

1. Execution accepts only `ApprovedToolCall`.
2. `ExecutionDispatcher` is the only execution entry point.
3. Handler domains are implementation details behind registered tools.
4. `RawToolResult` is never appended directly to context.
5. `ToolResultProcessor` is the only path from raw output to model-visible `Observation`.
6. Patch application uses one MVP patch format.
7. Checkpoints use a file-backed strategy in the MVP and do not require git.
8. Artifacts are file-backed under `.coding-agent/artifacts/` by default.
9. Redaction and truncation are deterministic.
10. Replay reads events and artifacts but never executes tools.

## ExecutionDispatcher Contract

`ExecutionDispatcher` dispatches approved calls to handlers.

Required behavior:

```text
execute(approved_tool_call) -> RawToolResult
```

Rules:

- reject plain `ToolCall`
- reject unresolved calls
- reject calls without policy decision metadata
- resolve handler by `Tool.handler_ref`
- enforce sandbox scope before handler execution
- attach idempotency key to side-effecting calls
- normalize handler failures into `RawToolResult`

## ExecutionInput Contract

The only accepted input is `ApprovedToolCall`.

Required data:

```text
tool_call
tool
policy_decision
approval_context
```

Execution may derive:

```text
tool_name
tool_kind
handler_ref
args
idempotency_key
session_id
thread_id
run_id
turn_id
```

## HandlerRef Contract

`handler_ref` is a stable string that maps to a local handler.

Recommended format:

```text
domain.handler_name
```

Examples:

```text
workspace.read_file
workspace.rg_search
edit.apply_patch
execution.run_command
artifact.read_artifact
control.finish
```

Handler refs are not user-visible tool names, though they may be similar.

## SandboxScope Contract

Recommended fields:

```text
workspace_root
allowed_cwd
allowed_paths
restricted_paths
timeout_seconds
max_output_bytes
env_allowlist
network_allowed
write_allowed
metadata
```

MVP defaults:

```text
network_allowed=false
write_allowed depends on approved tool kind
timeout_seconds from config
env_allowlist minimal
```

Sandbox checks are defense in depth after governance.

## WorkspacePath Contract

All workspace paths should normalize to:

```text
relative_path
absolute_path
within_workspace
is_symlink
exists
kind
```

Rules:

- reject traversal outside workspace
- resolve symlink policy explicitly
- use deterministic path formatting in results
- avoid exposing host-specific absolute paths to model when not needed

## Workspace Handler Contracts

### read_file result

Recommended structured data:

```text
path
start_line
end_line
total_lines
encoding
content
truncated
artifact_ref
```

Large content should use `artifact_ref`.

### list_files result

Recommended structured data:

```text
path
entries
returned_count
total_count
truncated
```

Entries should be deterministic and bounded.

### rg_search result

Recommended structured data:

```text
query_hash
path
glob
matches
match_count
returned_count
truncated
```

The tool name remains `rg_search` even if the implementation falls back to another search method.

### git_status result

Recommended structured data:

```text
repo_available
branch
changed_files
untracked_files
summary
```

If git is unavailable:

```text
repo_available=false
classification=not_found
```

### git_diff_summary result

Recommended structured data:

```text
paths
file_count
summary
diff_artifact_ref
truncated
```

Full diffs should be artifact-backed when large.

## CommandExecution Contract

`run_command` is the only command execution tool.

Input args:

```text
command
cwd
timeout
purpose
```

Allowed `purpose` values:

```text
test
lint
typecheck
build
inspect
format
other
```

Recommended raw structured data:

```text
command
cwd
purpose
exit_code
stdout_ref
stderr_ref
stdout_preview
stderr_preview
timed_out
duration_ms
```

Stdout/stderr are artifact-backed when large.

## Command Environment Contract

MVP environment policy:

```text
minimal inherited allowlist
no provider API keys by default
no secret passthrough by default
explicit config required for additional env vars
```

Recommended allowlist examples:

```text
PATH
HOME
LANG
LC_ALL
TMPDIR
```

Exact allowlist can be finalized in implementation planning.

## Patch Format Contract

The MVP should use one patch format.

Recommended default:

```text
unified diff with file headers and hunks
```

Patch application should report:

```text
changed_paths
created_paths
deleted_paths
failed_hunks
conflicts
checkpoint_id
```

No second patch grammar should be introduced in the MVP.

## Patch Validation Contract

Patch validation checks:

- paths normalize inside workspace
- patch format parses
- target files exist when required
- expected hunks match
- binary files are not edited as text
- write permission is present through approval metadata

Validation failures become `RawToolResult(status="error")`.

## write_file Contract

Input args:

```text
path
content
mode
```

Allowed modes:

```text
overwrite
append
```

MVP default:

```text
append mode requires explicit policy approval
```

Result structured data:

```text
path
mode
created
bytes_written
line_count
checkpoint_id
```

## Checkpoint Contract

Checkpoints protect workspace mutations.

Recommended fields:

```text
checkpoint_id
workspace_id
session_id
thread_id
run_id
turn_id
reason
paths
strategy
created_at
artifact_refs
metadata
```

MVP strategy:

```text
file_snapshot
```

For each touched file, store pre-edit content or missing-file marker in artifact storage.

Git is not required for unit tests.

## Rollback Contract

`rollback_to_checkpoint(checkpoint_id)` restores files captured by the checkpoint.

Result structured data:

```text
checkpoint_id
restored_paths
deleted_paths
conflicts
status
```

Rollback must not touch paths outside the checkpoint scope.

## RawToolResult Contract

Core fields are defined in core contracts.

Additional rules:

- raw output may contain sensitive data
- raw output may be large
- raw output is not model-visible
- raw result can reference artifacts
- raw result should include enough structured data for deterministic processing

`RawToolResult.status` values:

```text
success
error
timeout
cancelled
```

## ToolResultProcessor Contract

Required behavior:

```text
process(raw_tool_result, processing_policy) -> Observation
```

Processing steps:

```text
classify
redact
truncate
summarize
attach artifact refs
produce observation
```

The order is important: redact before model-visible output.

## ProcessingPolicy Contract

Recommended fields:

```text
max_observation_bytes
max_preview_lines
redaction_rules
truncation_strategy
artifact_threshold_bytes
include_first_lines
include_last_lines
metadata
```

Policy values come from config, governance hooks, and tool defaults.

## Redaction Contract

Redaction is deterministic and pattern-based in the MVP.

Recommended redaction kinds:

```text
api_key
bearer_token
private_key
credential_url
environment_secret
binary_blob
```

Redaction result:

```text
redaction_kinds
redaction_count
policy
```

Redacted text should use stable placeholders, such as:

```text
[REDACTED:api_key]
```

## Truncation Contract

Truncation must be deterministic.

Recommended strategy:

```text
keep first N lines
keep last M lines for failures
store full output as artifact when above threshold
record original and kept sizes
```

Observation must include:

```text
truncated
artifact_refs
truncation_notes
```

## Observation Contract

Core fields are defined in core contracts.

Additional rules:

- observation is safe for model context
- observation summary is bounded
- observation content is redacted and truncated
- artifact refs are explicit
- classification is normalized

Observation may become a `ContextBlock` through runtime.

## Classification Contract

Recommended classifications:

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

Command purpose helps classification:

```text
purpose=test + exit_code=0 -> test_passed
purpose=test + exit_code!=0 -> test_failed
purpose=build + exit_code!=0 -> build_failed
```

## ArtifactStore Contract

Default file-backed layout:

```text
.coding-agent/
  artifacts/
    <artifact_id>/
      content
      metadata.json
```

Required behavior:

```text
create(kind, content, metadata) -> ArtifactRef
read(artifact_id, range=None) -> ArtifactContent
list(filter=None) -> list[ArtifactRef]
exists(artifact_id) -> bool
```

Artifacts are addressed by id, not model-guessed filesystem paths.

## Artifact Metadata Contract

Recommended metadata:

```text
artifact_id
kind
media_type
size_bytes
hash
created_at
session_id
thread_id
run_id
turn_id
source
storage_ref
summary
schema_version
```

`storage_ref` is internal. Model-visible references should use `artifact_id`.

## Artifact Kinds

MVP artifact kinds:

```text
raw_stdout
raw_stderr
raw_tool_result
diff
checkpoint_snapshot
model_raw_response
report
binary
```

## ArtifactContent Contract

Recommended fields:

```text
artifact_ref
content
range
returned_size
truncated
```

`read_artifact` should be bounded like `read_file`.

## Idempotency Contract

Side-effecting execution should include:

```text
idempotency_key
tool_call_id
handler_ref
args_hash
```

MVP behavior:

- record idempotency key in events
- reject duplicate execution within one run when detected
- replay does not execute regardless of idempotency key

Persistent idempotency indexes are deferred.

## Events Required By This Contract

Required or coordinated events:

```text
ToolCallExecuted
ToolExecutionFailed
RawToolResultReceived
ToolResultProcessed
ToolResultRedacted
ToolResultTruncated
ObservationRecorded
WorkspaceFileRead
WorkspaceFilesListed
WorkspaceSearchCompleted
WorkspaceGitStatusRead
WorkspaceGitDiffSummarized
WorkspaceCheckpointCreated
WorkspaceCheckpointRestored
EditApplied
EditFailed
ArtifactCreated
ArtifactRead
```

Payload shapes are defined in the event payload contracts document.

## Relationship To Context

Only `Observation` can become model-visible context.

Raw outputs enter context only through:

```text
redacted/truncated observation
artifact reference summary
```

## Relationship To Eval And Replay

Eval should assert:

- denied calls do not reach `ExecutionDispatcher`
- dispatcher input is always `ApprovedToolCall`
- raw result events exist for executed calls
- replay does not call handlers
- artifact refs resolve when required
- observations are redacted and bounded

## MVP Requirements

The MVP must implement contracts for:

- `ExecutionDispatcher`
- `HandlerRef`
- `SandboxScope`
- workspace path normalization
- workspace handler structured results
- command execution structured result
- unified patch format
- patch validation result
- file-backed checkpoint
- rollback result
- `ToolResultProcessor`
- `ProcessingPolicy`
- deterministic redaction
- deterministic truncation
- `ArtifactStore`
- `ArtifactContent`
- artifact metadata
- idempotency metadata

The MVP may defer:

- Docker sandbox
- remote execution
- streaming process output
- rich terminal emulation
- provider-specific tokenized truncation
- remote artifact storage
- persistent idempotency index
- LSP-backed workspace operations

## Testing Requirements

Execution and artifact contract tests should cover:

- dispatcher rejects non-approved call
- dispatcher routes approved call by handler ref
- path traversal is rejected
- command timeout produces timeout raw result
- command output over threshold creates artifact
- redaction happens before observation content is produced
- truncation is deterministic
- patch applies and reports changed paths
- patch failure reports failed hunks
- checkpoint stores pre-edit file snapshots
- rollback restores files from checkpoint
- artifact metadata and content round-trip
- `read_artifact` returns bounded content
- replay validates events without executing handlers

## Open Questions For Implementation Planning

These details can be finalized during implementation planning:

- exact unified diff parser
- exact checkpoint snapshot encoding
- exact max output defaults
- exact command timeout default
- exact environment allowlist
- exact redaction regex set
- exact artifact id prefix
- exact binary content handling

## Acceptance Criteria

This execution/artifact contracts design is accepted when:

- execution input is only `ApprovedToolCall`
- raw results and observations are separate
- artifacts are file-backed and referenced by id
- patch/checkpoint/rollback contracts are explicit
- redaction and truncation are deterministic
- command execution remains one `run_command` tool
- replay never executes handlers
