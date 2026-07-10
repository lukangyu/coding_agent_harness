# Coding Agent Harness Core Contracts Design

Date: 2026-07-10

Status: draft for user review

Related documents:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-architecture-consistency-review.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tools-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-events-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-context-prompts-agent-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-model-decision-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-governance-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-execution-tool-result-design.md`

## Purpose

This document specifies the first design pass for the shared core data contracts.

The goal is to prevent each module from inventing its own shape for the same concept.

These contracts are conceptual schemas. Exact Python implementation details are deferred to implementation planning.

## Core Decisions

1. Core contracts should have stable JSON serialization.
2. Contract ids should be explicit fields, not inferred from object identity.
3. Provider-specific model shapes must be normalized before reaching `decision/`.
4. Model-facing content should use `Observation`, not raw tool results.
5. Event facts and context blocks are separate contracts.
6. Tool schemas should use a provider-neutral JSON Schema-compatible subset.
7. MVP contracts should support one `ToolCall` per turn.

## Contract Style

Recommended implementation style:

```text
Python dataclass or Pydantic model
string enums for domain enums
JSON-serializable primitives
explicit schema_version where persistence or replay needs it
```

The MVP should avoid contracts that require live runtime objects, open file handles, provider SDK classes, or callables to serialize.

## Shared Identifier Fields

Most contracts should use these ids when relevant:

```text
session_id
thread_id
run_id
turn_id
tool_call_id
event_id
trace_id
span_id
```

Id generation should be deterministic in tests through injectable id providers.

Runtime-generated ids must be stable enough for replay assertions.

## Tool

`Tool` describes a capability registered in `ToolRegistry`.

Recommended fields:

```text
tool_id
name
kind
description
input_schema
output_schema
risk
handler_ref
enabled_by_default
metadata
schema_version
```

### Tool Name Rules

Recommended rules:

```text
lowercase snake_case
unique within ToolRegistry
stable across runs
not provider-specific
```

### ToolKind

MVP values:

```text
workspace
edit
execution
control
thread
memory
artifact
goal
```

Tool kind is classification, not a separate runtime path.

### Tool Schemas

`input_schema` and `output_schema` should use a provider-neutral JSON Schema-compatible subset.

Provider adapters may convert schemas later.

### handler_ref

`handler_ref` should identify the execution handler without embedding a callable in persisted records.

Example:

```text
workspace.read_file
edit.apply_patch
execution.run_command
```

## ToolRisk

Recommended fields:

```text
risk_level
side_effect
requires_approval_by_default
workspace_write
network_access
shell_access
can_spawn_work
can_change_memory
can_end_run
restricted_paths
metadata
```

Risk levels:

```text
read
low
medium
high
critical
```

Risk is an input to governance, not the final policy decision.

## ToolCall

`ToolCall` is one proposed tool invocation normalized by `decision/`.

Recommended fields:

```text
tool_call_id
tool_name
args
message
session_id
thread_id
run_id
turn_id
source_response_id
idempotency_key
created_at
metadata
schema_version
```

MVP rules:

- exactly one `ToolCall` per turn
- `args` is a JSON object
- `tool_name` must be syntactically valid
- unknown but syntactically valid tools are resolved by `ToolRegistry`
- `message` is optional model-facing intent text

## ResolvedToolCall

`ResolvedToolCall` is a `ToolCall` matched to a registered `Tool`.

Recommended fields:

```text
tool_call
tool
resolved_at
metadata
```

This contract exists between `ToolRegistry.resolve` and governance.

It should not imply approval.

## PolicyDecision

`PolicyDecision` records governance output before execution.

Recommended fields:

```text
decision_id
tool_call_id
decision
reason
risk_summary
approval_id
policy_version
hook_results
created_at
metadata
```

Decision values:

```text
approved
approval_required
denied
```

## ApprovalRequest

Recommended fields:

```text
approval_id
tool_call_id
tool_name
args_summary
risk_summary
reason
session_id
thread_id
run_id
turn_id
expires_at
created_at
metadata
```

MVP default:

```text
single-call approval
new run_id on approval resume
correlate to blocked tool_call_id
```

## ApprovedToolCall

`ApprovedToolCall` is the only valid input to execution.

Recommended fields:

```text
tool_call
tool
policy_decision
approval_context
approved_at
metadata
schema_version
```

`approval_context` may be empty for calls approved by default policy.

Execution should reject plain `ToolCall` values.

## RawToolResult

`RawToolResult` is the system-facing result from execution.

Recommended fields:

```text
raw_result_id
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
schema_version
```

Status values:

```text
success
error
timeout
cancelled
```

Raw results may be large or sensitive.

They must not be appended directly to `ContextLedger`.

## Observation

`Observation` is the model-facing result produced by `tool_result/`.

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
created_at
metadata
schema_version
```

Observation status values:

```text
success
error
denied
approval_required
invalid_decision
waiting_user
finished
```

Classification values may include:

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

## EventEnvelope

`EventEnvelope` is the immutable event wrapper.

Recommended fields:

```text
event_id
event_type
schema_version
session_id
thread_id
run_id
turn_id
sequence
timestamp
producer
payload
metadata
causation_id
correlation_id
parent_event_id
idempotency_key
```

MVP defaults:

- `EventStore` allocates `sequence`
- `payload` schema is versioned by `event_type`
- events may reference artifacts instead of embedding large content
- replay never re-executes tools

## ContextBlock

`ContextBlock` is the append-only context ledger unit.

Recommended fields:

```text
block_id
block_type
session_id
thread_id
run_id
turn_id
sequence
content
source
visibility
token_estimate
hash
created_at
metadata
schema_version
```

Suggested block types:

```text
system_context
project_rules
profile_context
developer_context
user_message
tool_observation
approval_observation
denial_observation
goal_feedback
summary_checkpoint
memory_note
artifact_reference
```

`ContextBlock` is not an event. Events record facts. Context blocks are projected into model input.

## ContextWindow

`ContextWindow` is the model-facing projection.

Recommended fields:

```text
window_id
blocks
tool_schemas
token_estimate
cache_prefix_hash
projection_strategy
truncation_notes
summary_checkpoint_refs
metadata
schema_version
```

`tool_schemas` should include only the current `VisibleToolMenu`.

## AgentProfile

`AgentProfile` configures behavior without creating a new runtime.

Recommended fields:

```text
profile_id
display_name
description
context_template_ids
decision_contract_id
default_visible_tool_kinds
default_hidden_tools
model_preferences
budget_defaults
allowed_worker_profiles
metadata
schema_version
```

MVP built-in profile ids:

```text
coding
plan
review
research
```

## ModelRequest

`ModelRequest` is provider-neutral input to `model/`.

Recommended fields:

```text
request_id
session_id
thread_id
run_id
turn_id
profile_id
context_window
response_format
model_preferences
metadata
schema_version
```

`model/` receives this contract. It does not build the context window.

Visible tool schemas are carried inside `ContextWindow.tool_schemas` so the request has one authoritative source for model-visible tools.

## ModelResponse

`ModelResponse` is provider-neutral output from `model/`.

Recommended fields:

```text
response_id
request_id
provider
model
raw_response_ref
content
tool_call_candidates
finish_reason
usage
cache
metadata
schema_version
```

`raw_response_ref` may reference an artifact.

`tool_call_candidates` is provider-normalized but not yet validated into a `ToolCall`.

## UsageMetrics

Recommended fields:

```text
input_tokens
output_tokens
total_tokens
```

Unknown values should be explicit `unknown`, not zero.

## CacheMetrics

Recommended fields:

```text
cached_input_tokens
cache_write_tokens
cache_hit_ratio
```

Unknown values should be explicit `unknown`, not zero.

## ArtifactRef

Recommended fields:

```text
artifact_id
kind
path
media_type
size_bytes
hash
created_at
session_id
thread_id
run_id
turn_id
source
metadata
schema_version
```

Artifacts are referenced by id, not by model-guessed paths.

## MemoryRecord

Recommended fields:

```text
memory_id
scope
session_id
thread_id
content
tags
source
created_at
updated_at
hash
metadata
schema_version
```

MVP scopes:

```text
scratchpad
thread_summary
session_summary
```

## GoalSpec

Recommended fields:

```text
goal_id
objective
success_criteria
constraints
max_turns
max_runtime_seconds
budget
created_by
session_id
thread_id
created_at
metadata
schema_version
```

Goal criteria can remain text or text-list in the MVP.

## TelemetryRecord

Recommended fields:

```text
trace_id
span_id
parent_span_id
session_id
thread_id
run_id
turn_id
phase
started_at
ended_at
duration_ms
provider
model
input_tokens
output_tokens
cached_input_tokens
cache_write_tokens
cache_hit_ratio
tool_name
status
error_type
metadata
schema_version
```

Telemetry is diagnostic. Replay should not depend on it.

## Error Contract

Shared errors should be structured.

Recommended fields:

```text
error_type
message
recoverable
details
metadata
```

Errors that are safe for the model should be converted into `Observation`.

Internal errors may be recorded in events with redaction.

## Serialization Rules

All persisted or replayed contracts should be:

- JSON serializable
- schema-versioned
- deterministic in tests
- free of provider SDK objects
- free of live callables
- safe to redact or summarize

## MVP Requirements

The MVP must define stable contracts for:

- `Tool`
- `ToolRisk`
- `ToolCall`
- `ResolvedToolCall`
- `PolicyDecision`
- `ApprovalRequest`
- `ApprovedToolCall`
- `RawToolResult`
- `Observation`
- `EventEnvelope`
- `ContextBlock`
- `ContextWindow`
- `AgentProfile`
- `ModelRequest`
- `ModelResponse`
- `UsageMetrics`
- `CacheMetrics`
- `ArtifactRef`
- `MemoryRecord`
- `GoalSpec`
- `TelemetryRecord`

The MVP may defer:

- generated OpenAPI schemas
- strict provider-specific schema conversion
- multi-tool response contracts
- binary wire formats
- distributed tracing standards
- database migrations

## Testing Requirements

Core contract tests should cover:

- JSON round-trip for every persisted contract
- deterministic id injection in tests
- schema version is present for persisted records
- unknown cache metrics are not treated as zero
- `RawToolResult` is not valid as a context block by itself
- `ApprovedToolCall` cannot be created without policy decision metadata
- `ToolCall` contains exactly one invocation
- `ContextWindow` includes only visible tool schemas
- event envelope can reference but not require telemetry
- artifact refs serialize without loading artifact content

## Open Questions For Implementation Planning

These details can be finalized when writing code:

- dataclass versus Pydantic
- exact enum implementation
- exact timestamp format
- exact id prefix conventions
- exact JSON Schema subset validator
- exact optional/required field split
- exact location of shared contract module

## Acceptance Criteria

This core contracts design is accepted when:

- shared concepts have one canonical shape
- contracts are provider-neutral unless explicitly model-related
- execution input is `ApprovedToolCall`, not plain `ToolCall`
- model-facing tool result is `Observation`, not `RawToolResult`
- events and context blocks remain separate
- contracts are stable enough to start implementation planning
