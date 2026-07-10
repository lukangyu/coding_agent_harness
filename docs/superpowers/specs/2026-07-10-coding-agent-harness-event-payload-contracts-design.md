# Coding Agent Harness Event Payload Contracts Design

Date: 2026-07-10

Status: draft for user review

Related documents:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-events-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-core-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-runtime-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tools-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-governance-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-execution-tool-result-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-context-prompts-agent-design.md`

## Purpose

This document specifies the first design pass for MVP event payload contracts.

`EventEnvelope` is the common wrapper. This document defines what the `payload` field should contain for the event families required by the MVP.

The goal is to make replay, evaluation, and debugging deterministic without storing large raw content directly in the event log.

## Core Decisions

1. `EventEnvelope` is the only event wrapper.
2. Payload schemas are versioned by `event_type` and `schema_version`.
3. Payloads store facts and references, not large blobs.
4. `EventStore` allocates `sequence` per thread stream in the MVP.
5. Thread events are primary; session-level events may use `thread_id=null`.
6. Events may reference telemetry spans, but replay must not depend on telemetry.
7. Replay uses recorded events and must not re-execute tools.

## Payload Style

Every event payload should be:

- JSON serializable
- small enough for JSONL storage
- deterministic in tests
- explicit about referenced ids
- free of raw command output when large
- free of provider SDK objects
- safe to redact or summarize

Common payload fields:

```text
reason
status
summary
ref ids
hashes
counts
small normalized data
```

Avoid payload fields:

```text
full stdout
full stderr
full file contents
large model responses
binary content
secret-bearing environment values
telemetry span bodies
```

## Envelope Defaults

The MVP should use these defaults:

```text
sequence: allocated by EventStore
schema_version: "1"
producer: module name such as runtime, governance, model, execution
metadata.telemetry_span_id: optional
metadata.artifact_refs: optional
```

`correlation_id` should group one logical operation, especially one tool call lifecycle.

`causation_id` should point to the directly preceding event that caused the fact.

## Ingress Payloads

### UserMessageSubmitted

Recommended payload:

```text
request_id
user_id
content_block_id
content_preview
attachment_refs
target_session_id
target_thread_id
```

`content_preview` should be bounded. Full user content should be represented as a context block or artifact if large.

### RunRequested

Recommended payload:

```text
request_id
profile_id
run_reason
goal_mode_enabled
goal_id
budget_overrides
model_preferences
config_snapshot_id
```

`goal_mode_enabled` must be explicit.

### GoalSubmitted

Recommended payload:

```text
request_id
goal_id
objective_preview
success_criteria_preview
goal_spec_ref
```

The full `GoalSpec` may be stored as a context block or small structured payload if bounded.

### ApprovalSubmitted

Recommended payload:

```text
request_id
approval_id
decision
message_preview
source
```

Governance validates whether the approval still matches the pending request.

### IngressRejected

Recommended payload:

```text
request_id
input_type
error_type
message
recoverable
```

## Session And Thread Payloads

### SessionCreated

Recommended payload:

```text
session_id
created_by
title
metadata
```

### SessionArchived

Recommended payload:

```text
session_id
reason
archived_by
```

### ThreadCreated

Recommended payload:

```text
thread_id
session_id
parent_thread_id
thread_kind
profile_id
title
created_by
```

`parent_thread_id` is used for worker threads. It does not imply a separate session.

### ThreadResumed

Recommended payload:

```text
thread_id
resume_reason
previous_run_id
new_run_id
correlation_refs
```

### ThreadPaused

Recommended payload:

```text
thread_id
pause_reason
waiting_on
blocked_tool_call_id
run_id
```

### ThreadArchived

Recommended payload:

```text
thread_id
reason
archived_by
```

### ThreadCancelled

Recommended payload:

```text
thread_id
reason
cancelled_by
run_id
```

### ThreadCompleted

Recommended payload:

```text
thread_id
summary
summary_ref
run_id
```

### ThreadFailed

Recommended payload:

```text
thread_id
error_type
message
recoverable
run_id
```

### WorkerThreadSpawned

Recommended payload:

```text
worker_thread_id
parent_thread_id
task_preview
profile_id
tool_scope
budget
```

### WorkerThreadResultMerged

Recommended payload:

```text
worker_thread_id
parent_thread_id
merge_strategy
result_observation_id
artifact_refs
changed_paths
```

## Run And Turn Payloads

### RunStarted

Recommended payload:

```text
run_id
thread_id
profile_id
config_snapshot_id
start_reason
goal_id
budget
```

`goal_id` is present only when goal mode is active.

### RunFinished

Recommended payload:

```text
run_id
stop_reason
finish_observation_id
goal_id
summary
```

`RunFinished` does not imply goal satisfaction unless `stop_reason=goal_satisfied` or a related `GoalSatisfied` event exists.

### RunFailed

Recommended payload:

```text
run_id
error_type
message
recoverable
last_turn_id
```

### RunBudgetExceeded

Recommended payload:

```text
run_id
budget_type
limit
used
last_turn_id
```

### TurnStarted

Recommended payload:

```text
turn_id
turn_index
run_id
profile_id
```

### TurnFinished

Recommended payload:

```text
turn_id
turn_index
stop_reason
observation_id
next_action
```

### TurnFailed

Recommended payload:

```text
turn_id
turn_index
error_type
message
recoverable
```

## Profile And Tool Menu Payloads

### AgentProfileActivated

Recommended payload:

```text
profile_id
profile_version
reason
previous_profile_id
```

### ToolMenuProjected

Recommended payload:

```text
profile_id
visible_tool_names
hidden_tool_count
tool_schema_hash
policy_version
projection_reason
```

Do not duplicate full tool schemas in the event if they are already represented in `ContextWindow.tool_schemas`.

## Context Payloads

### PromptTemplateLoaded

Recommended payload:

```text
template_id
version
kind
path
template_hash
```

### PromptTemplateHashed

Recommended payload:

```text
template_id
version
template_hash
content_size
```

### ContextBlockAppended

Recommended payload:

```text
block_id
block_type
source
source_event_id
content_hash
token_estimate
artifact_refs
```

Small content may be embedded only if it is already safe and bounded. The default should be reference plus hash.

### ContextWindowProjected

Recommended payload:

```text
window_id
projection_strategy
included_block_ids
excluded_block_ids
summary_checkpoint_refs
tool_schema_hash
token_estimate
cache_prefix_hash
truncation_notes
```

Do not embed the full model input when large.

### SummaryCheckpointCreated

Recommended payload:

```text
summary_id
covered_block_ids
covered_sequence_range
summary_hash
token_estimate
source
```

## Model Payloads

### ModelRequestCreated

Recommended payload:

```text
request_id
provider
model
profile_id
context_window_id
tool_schema_hash
response_format
model_preferences_hash
```

The full context window is referenced by `context_window_id`.

### ModelResponseReceived

Recommended payload:

```text
response_id
request_id
provider
model
finish_reason
content_preview
tool_call_candidate_count
raw_response_ref
usage_ref
cache_ref
```

Token and cache details may also be recorded in telemetry. If included here, keep them normalized and small.

### ModelRequestFailed

Recommended payload:

```text
request_id
provider
model
error_type
message
recoverable
retry_count
```

## Decision Payloads

### DecisionParsed

Recommended payload:

```text
response_id
parsed_decision_id
decision_kind
tool_name
parse_warnings
```

### DecisionValidated

Recommended payload:

```text
parsed_decision_id
tool_call_id
tool_name
validation_result
schema_hash
```

### DecisionInvalid

Recommended payload:

```text
response_id
parsed_decision_id
error_type
message
repairable
visible_tool_names
```

### DecisionRepairRequested

Recommended payload:

```text
response_id
repair_attempt
reason
visible_tool_names
```

### DecisionRepaired

Recommended payload:

```text
original_response_id
repair_attempt
repaired_decision_id
tool_call_id
method
```

### ToolCallParsed

Recommended payload:

```text
tool_call_id
tool_name
args_hash
message_preview
source_response_id
idempotency_key
```

### ToolCallValidated

Recommended payload:

```text
tool_call_id
tool_name
schema_hash
validation_result
```

## Tool And Governance Payloads

### ToolResolved

Recommended payload:

```text
tool_call_id
tool_name
tool_id
tool_kind
handler_ref
```

### ToolResolutionFailed

Recommended payload:

```text
tool_call_id
tool_name
error_type
message
```

### ToolVisibilityChecked

Recommended payload:

```text
tool_call_id
tool_name
visible
profile_id
policy_version
reason
```

### ToolExecutionPolicyEvaluated

Recommended payload:

```text
tool_call_id
tool_name
decision
decision_id
risk_level
reason
approval_id
policy_version
```

### ApprovalRequired

Recommended payload:

```text
approval_id
tool_call_id
tool_name
args_summary
risk_summary
reason
expires_at
```

### ApprovalGranted

Recommended payload:

```text
approval_id
tool_call_id
approved_by
approval_scope
resume_run_id
expires_at
```

`resume_run_id` is the new run id created when the approval resumes execution.

### ApprovalDenied

Recommended payload:

```text
approval_id
tool_call_id
denied_by
reason
context_block_id
```

`context_block_id` may reference the denial observation shown to the model.

### ApprovalExpired

Recommended payload:

```text
approval_id
tool_call_id
expired_at
reason
```

### ToolCallApproved

Recommended payload:

```text
tool_call_id
tool_name
decision_id
approval_id
approval_scope
approved_by
```

`approval_id` may be absent when approved by default policy.

### ToolCallDenied

Recommended payload:

```text
tool_call_id
tool_name
decision_id
denial_reason
model_visible_message
```

`model_visible_message` should be bounded and should not leak sensitive policy internals.

### PreHookEvaluated

Recommended payload:

```text
tool_call_id
hook_id
hook_order
result
warnings
annotations_hash
```

### PostHookEvaluated

Recommended payload:

```text
tool_call_id
hook_id
hook_order
result
warnings
annotations_hash
```

## Execution And Result Payloads

### ToolCallExecuted

Recommended payload:

```text
tool_call_id
tool_name
tool_kind
handler_ref
idempotency_key
started_at
```

This event records that execution began. It should not contain final output.

### ToolExecutionFailed

Recommended payload:

```text
tool_call_id
tool_name
error_type
message
recoverable
duration_ms
```

### RawToolResultReceived

Recommended payload:

```text
raw_result_id
tool_call_id
tool_name
status
duration_ms
exit_code
structured_data_hash
raw_artifact_refs
error_type
```

Do not embed full stdout or stderr when large.

### ToolResultProcessed

Recommended payload:

```text
raw_result_id
observation_id
tool_call_id
status
classification
truncated
redaction_count
artifact_refs
```

### ToolResultRedacted

Recommended payload:

```text
raw_result_id
observation_id
redaction_kinds
redaction_count
policy
```

### ToolResultTruncated

Recommended payload:

```text
raw_result_id
observation_id
original_size
kept_size
artifact_ref
strategy
```

### ObservationRecorded

Recommended payload:

```text
observation_id
tool_call_id
tool_name
status
classification
summary
context_block_id
artifact_refs
```

The observation content itself belongs in the observation record/context block, not necessarily in the event payload.

## Workspace, Edit, And Artifact Payloads

### WorkspaceFileRead

Recommended payload:

```text
tool_call_id
path
start_line
end_line
content_hash
truncated
artifact_ref
```

### WorkspaceFilesListed

Recommended payload:

```text
tool_call_id
path
pattern
returned_count
total_count
truncated
listing_hash
```

### WorkspaceSearchCompleted

Recommended payload:

```text
tool_call_id
query_hash
path
glob
match_count
returned_count
truncated
```

### WorkspaceGitStatusRead

Recommended payload:

```text
tool_call_id
repo_root
changed_count
untracked_count
branch
status_hash
```

### WorkspaceGitDiffSummarized

Recommended payload:

```text
tool_call_id
paths
file_count
diff_summary_hash
artifact_ref
```

### WorkspaceCheckpointCreated

Recommended payload:

```text
checkpoint_id
tool_call_id
reason
paths
strategy
artifact_refs
```

### WorkspaceCheckpointRestored

Recommended payload:

```text
checkpoint_id
tool_call_id
restored_paths
conflicts
status
```

### EditApplied

Recommended payload:

```text
tool_call_id
edit_kind
changed_paths
created_paths
deleted_paths
checkpoint_id
```

### EditFailed

Recommended payload:

```text
tool_call_id
edit_kind
failed_paths
error_type
message
recoverable
```

### ArtifactCreated

Recommended payload:

```text
artifact_id
kind
media_type
size_bytes
hash
storage_ref
source
summary
```

### ArtifactRead

Recommended payload:

```text
artifact_id
range
returned_size
truncated
```

## Memory Payloads

### MemoryWritten

Recommended payload:

```text
memory_id
scope
tags
content_hash
source
```

### MemorySearched

Recommended payload:

```text
query_hash
scope
result_count
returned_memory_ids
truncated
```

### ThreadSummaryCreated

Recommended payload:

```text
summary_id
thread_id
covered_event_range
summary_hash
source
```

### ThreadSummaryUpdated

Recommended payload:

```text
summary_id
thread_id
previous_summary_id
covered_event_range
summary_hash
source
```

## Goal Payloads

### GoalEvaluationRequested

Recommended payload:

```text
goal_id
finish_tool_call_id
goal_state
evaluation_attempt
```

### GoalSatisfied

Recommended payload:

```text
goal_id
reason
satisfied_criteria
finish_observation_id
```

### GoalNotSatisfied

Recommended payload:

```text
goal_id
reason
missing_criteria
feedback_context_block_id
continue_allowed
```

### GoalNeedsClarification

Recommended payload:

```text
goal_id
reason
question_context_block_id
```

### GoalBlocked

Recommended payload:

```text
goal_id
reason
blocked_count
last_observation_id
```

## Eval And Telemetry Payloads

### EvalReplayStarted

Recommended payload:

```text
replay_id
source_event_stream
start_sequence
end_sequence
golden_trace_id
```

### EvalReplayFinished

Recommended payload:

```text
replay_id
status
checked_invariant_count
failed_invariant_count
duration_ms
```

### EvalInvariantChecked

Recommended payload:

```text
replay_id
invariant_id
status
checked_event_count
```

### EvalInvariantFailed

Recommended payload:

```text
replay_id
invariant_id
event_id
sequence
message
```

### GoldenTraceMatched

Recommended payload:

```text
golden_trace_id
replay_id
matched_event_count
```

### GoldenTraceMismatch

Recommended payload:

```text
golden_trace_id
replay_id
expected
actual
sequence
message
```

### TelemetrySpanRecorded

Recommended payload:

```text
trace_id
span_id
phase
duration_ms
status
```

Detailed telemetry remains in telemetry sidecar storage.

## Error Payloads

Shared error payload:

```text
error_type
message
recoverable
details_hash
artifact_ref
```

Use this shape for:

- RuntimeErrorRecorded
- PolicyEvaluationFailed
- ContextProjectionFailed
- ModelProviderFailed
- EventStoreWriteFailed

Large stack traces should be artifact-backed and redacted.

## Redaction And Hashing Rules

Payloads should prefer hashes and previews for potentially large or sensitive content.

Recommended preview rules:

- bounded character length
- no secrets
- no full command output
- no full file content
- no private key material

Recommended hash uses:

- args hash
- content hash
- schema hash
- config hash
- project rules hash
- context window hash

## MVP Event Set

The minimal event set for a coding run should include:

```text
UserMessageSubmitted
RunRequested
RunStarted
TurnStarted
ContextWindowProjected
ModelRequestCreated
ModelResponseReceived
DecisionParsed
ToolCallParsed
ToolCallValidated
ToolResolved
ToolVisibilityChecked
ToolExecutionPolicyEvaluated
ToolCallApproved or ToolCallDenied or ApprovalRequired
ToolCallExecuted
RawToolResultReceived
ToolResultProcessed
ObservationRecorded
ContextBlockAppended
TurnFinished
RunFinished or RunFailed
```

Additional domain events may be emitted around workspace/edit/artifact/memory/goal behavior.

## Testing Requirements

Event payload contract tests should cover:

- every MVP event payload is JSON serializable
- payloads reference large content by id or artifact ref
- tool lifecycle events share correlation id
- `ToolCallExecuted` cannot appear before approval in valid traces
- `ObservationRecorded` references processed tool result
- goal evaluation payloads appear only in goal mode traces
- telemetry payload is only a small span reference
- event replay can validate payload references without executing tools

## Open Questions For Implementation Planning

These can be finalized while writing the event schema code:

- exact preview length
- exact hash algorithm
- exact schema version string format
- exact event type enum location
- exact event stream file layout for session-level events
- exact payload validators

## Acceptance Criteria

This event payload contracts design is accepted when:

- every MVP event family has a bounded payload shape
- large or sensitive content is represented by refs, hashes, or previews
- event payloads align with core contracts
- replay and eval have enough data to validate invariants
- telemetry remains referenced rather than embedded wholesale
- goal events remain opt-in and absent from ordinary runs
