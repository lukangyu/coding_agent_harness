# Coding Agent Harness Model And Decision Contracts Design

Date: 2026-07-10

Status: draft for user review

Related documents:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-model-decision-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-core-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-context-prompt-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tool-policy-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-event-payload-contracts-design.md`

## Purpose

This document specifies detailed contracts for `model/` and `decision/`.

The boundary remains:

```text
context/ -> ModelRequest -> model/ -> ModelResponse -> decision/ -> ToolCall
```

`model/` adapts provider protocols. `decision/` interprets provider-neutral responses into agent semantics.

## Core Decisions

1. `model/` does not know tool semantics.
2. `decision/` does not know provider protocols.
3. `MockModelProvider` is required for deterministic tests.
4. `ModelRequest` carries `ContextWindow`; visible tools live in `ContextWindow.tool_schemas`.
5. `ModelResponse` is provider-neutral.
6. MVP decision output is exactly one `ToolCall` per turn.
7. Unknown well-formed tools are resolution errors, not provider errors.
8. Dangerous valid calls are allowed through decision and handled by governance.
9. Decision repair is bounded and explicit.

## ModelProvider Contract

Required behavior:

```text
complete(request) -> ModelResponse
```

Optional future behavior:

```text
stream(request) -> iterator[ModelStreamEvent]
```

Provider rules:

- accept provider-neutral `ModelRequest`
- return provider-neutral `ModelResponse`
- normalize usage metrics
- normalize cache metrics
- store or reference raw provider payloads when needed
- never emit `ToolCall` directly

## ModelRequest Contract

Core fields are defined in the core contracts document.

Rules:

- `context_window` is required
- `ContextWindow.tool_schemas` is the authoritative visible tool schema source
- `response_format` is required
- `model_preferences` are hints, not provider-specific SDK objects
- request is JSON serializable except for bounded in-memory test fixtures

`ModelRequest` should not contain an independent `visible_tool_schemas` field.

## ResponseFormat Contract

Recommended fields:

```text
format_id
kind
decision_contract_id
json_schema
allow_text
allow_tool_call_candidates
schema_version
metadata
```

MVP default:

```text
kind=json_object
allow_text=false except finish message inside decision schema
```

`json_schema` describes the expected decision object, not provider internals.

## ModelPreferences Contract

Recommended fields:

```text
provider_id
model
temperature
max_output_tokens
timeout_seconds
retry_policy_id
metadata
```

MVP tests can omit real provider preferences and use mock defaults.

Provider credentials are not required for deterministic MVP tests.

## ModelResponse Contract

Core fields are defined in the core contracts document.

Rules:

- `response_id` is required
- `request_id` links to `ModelRequest`
- `content` is optional text content
- `tool_call_candidates` is provider-normalized but not validated
- `raw_response_ref` is an artifact ref or absent
- usage/cache unknown values are explicit `unknown`
- provider SDK objects are not stored in the contract

## ToolCallCandidate Contract

Provider-normalized candidate shape:

```text
candidate_id
tool_name
args
message
source
raw_index
metadata
```

`source` values:

```text
provider_tool_call
json_content
mock_script
repair
```

Candidates are not yet valid `ToolCall` objects.

## UsageMetrics Contract

Recommended fields:

```text
input_tokens
output_tokens
total_tokens
```

Unknown values:

```text
unknown
```

Do not silently use zero for unknown provider metrics.

## CacheMetrics Contract

Recommended fields:

```text
cached_input_tokens
cache_write_tokens
cache_hit_ratio
```

Unknown values:

```text
unknown
```

Cache metrics are diagnostic and should not control runtime behavior in the MVP.

## MockModelProvider Contract

`MockModelProvider` is a first-class provider.

Required behavior:

```text
load_script(script) -> MockModelProvider
complete(request) -> ModelResponse
```

Script step shape:

```text
step_id
match
response
usage
cache
metadata
```

`match` may use:

```text
turn_index
request_index
profile_id
contains_text
```

MVP scripts should support:

- valid tool call response
- finish response
- invalid malformed response
- unknown tool response
- multiple tool candidates response
- repair response

Mock provider must not require network access or API keys.

## ProviderRegistry Contract

Required behavior:

```text
register(provider) -> None
get(provider_id) -> ModelProvider
default() -> ModelProvider
list() -> list[provider_id]
```

MVP requires only:

```text
mock
```

Real providers are deferred.

## ModelRouter Contract

Required behavior:

```text
route(request) -> ModelProvider
```

MVP default:

```text
use request.model_preferences.provider_id if present
else use configured default
tests use mock
```

Routing does not inspect tool semantics.

## Provider Retry Contract

Provider-level retry handles:

- transient provider failure
- timeout
- rate limit

Recommended fields:

```text
max_attempts
backoff_strategy
retryable_error_types
```

Agent-semantic repair is not provider retry.

## DecisionContract

Decision contract describes how to interpret a `ModelResponse`.

Recommended fields:

```text
decision_contract_id
version
json_schema
allowed_tool_names
allow_text_only
finish_tool_name
max_tool_calls
repair_policy
metadata
schema_version
```

MVP defaults:

```text
max_tool_calls=1
allow_text_only=false
finish_tool_name=finish
```

`allowed_tool_names` comes from visible tools for the turn.

## MVP Decision JSON Shape

Recommended MVP decision shape:

```json
{
  "tool": "read_file",
  "args": {
    "path": "README.md"
  },
  "message": "I will inspect the file."
}
```

Fields:

```text
tool: required string
args: required object
message: optional string
```

`finish` is represented as a normal tool:

```json
{
  "tool": "finish",
  "args": {
    "message": "Done."
  }
}
```

## ParsedDecision Contract

Recommended fields:

```text
parsed_decision_id
response_id
source
tool_candidates
text_content
parse_warnings
metadata
schema_version
```

Parsing does not imply validity.

## DecisionParser Contract

Required behavior:

```text
parse(model_response, decision_contract) -> ParsedDecision
```

Parser should support:

- provider-normalized tool call candidates
- JSON object content
- mock scripted response

Parser should reject or flag:

- non-JSON content when text-only is disallowed
- ambiguous multiple JSON objects
- malformed args

## DecisionValidator Contract

Required behavior:

```text
validate(parsed_decision, decision_contract, context) -> DecisionValidationResult
```

Validation checks:

- exactly one tool candidate in MVP
- tool name syntax is valid
- args is an object
- args match visible tool schema shape when available
- text-only response is allowed only when contract allows it
- no conflicting finish/tool intents

Validation does not check:

- final permission
- dangerous command policy
- hidden tool execution permission
- sandbox constraints

## DecisionValidationResult

Recommended fields:

```text
valid
tool_candidate
errors
warnings
schema_hash
metadata
```

Error types:

```text
malformed_response
multiple_tool_calls
text_only_disallowed
invalid_tool_name
invalid_args_shape
tool_not_visible
ambiguous_decision
```

`tool_not_visible` means the model asked for a tool outside the visible contract. It should become an invalid decision or denial observation according to runtime policy; it must not execute.

## ToolCall Normalization Contract

Required behavior:

```text
normalize(validation_result, request_context) -> ToolCall
```

Normalization adds:

```text
tool_call_id
session_id
thread_id
run_id
turn_id
source_response_id
idempotency_key
created_at
```

`ToolCall` remains unapproved.

## Unknown Tool Boundary

Final boundary:

```text
invalid tool name syntax -> decision validation error
well-formed unknown tool name -> ToolRegistry.resolve error
hidden tool name not in visible tools -> decision invalid or governance denial, but never execution
```

The MVP should prefer catching hidden tool names during decision validation because the visible schema list is available.

## DecisionRepair Contract

Required behavior:

```text
repair(invalid_decision, repair_context) -> RepairResult
```

Repair context:

```text
response_id
validation_errors
visible_tool_names
decision_contract
attempt
```

Repair result:

```text
repaired
parsed_decision
model_response
method
errors
```

MVP repair methods:

```text
deterministic_json_recovery
mock_repair_response
```

Model-based repair is deferred.

## Repair Policy

MVP defaults:

```text
max_repair_attempts=1
repair_on_malformed_json=true
repair_on_multiple_tool_calls=false
repair_on_unknown_tool=false
```

If repair fails, runtime records an invalid-decision observation.

## InvalidDecisionObservation Contract

Recommended fields:

```text
response_id
error_type
message
visible_tool_names
repair_attempted
recoverable
```

This becomes an `Observation` and then a `ContextBlock` through runtime.

## Events Required By This Contract

Required or coordinated events:

```text
ModelRequestCreated
ModelResponseReceived
ModelRequestFailed
DecisionParsed
DecisionValidated
DecisionInvalid
DecisionRepairRequested
DecisionRepaired
ToolCallParsed
ToolCallValidated
```

Payload shapes are defined in the event payload contracts document.

## Relationship To Context

`context/` produces `ContextWindow`.

`ModelRequest` carries that `ContextWindow`.

`model/` and `decision/` do not mutate `ContextLedger`.

Invalid-decision observations are appended by runtime through context.

## Relationship To Tools And Governance

`decision/` creates unapproved `ToolCall`.

`ToolRegistry` resolves `ToolCall`.

`governance/` approves, denies, or requires approval.

Dangerous but syntactically valid commands flow to governance.

## MVP Requirements

The MVP must implement contracts for:

- `ModelProvider`
- `MockModelProvider`
- `ProviderRegistry`
- `ModelRouter`
- `ModelRequest`
- `ModelResponse`
- `ToolCallCandidate`
- `UsageMetrics`
- `CacheMetrics`
- `ResponseFormat`
- `DecisionContract`
- `ParsedDecision`
- `DecisionParser`
- `DecisionValidator`
- `DecisionValidationResult`
- `ToolCall` normalization
- `DecisionRepair`
- `RepairPolicy`
- `InvalidDecisionObservation`

The MVP may defer:

- real OpenAI/Anthropic providers
- provider streaming
- multi-tool decisions
- model-based repair
- semantic validation beyond schema shape
- cost-aware routing
- provider credential flow

## Testing Requirements

Model/decision contract tests should cover:

- mock provider returns scripted valid response
- mock provider returns invalid response
- `ModelRequest` uses `ContextWindow.tool_schemas` as the only visible tool schema source
- usage/cache unknown values remain `unknown`
- JSON decision becomes one `ToolCall`
- provider tool-call candidate becomes one `ToolCall`
- multiple tool candidates are rejected
- text-only response is rejected unless allowed
- malformed JSON triggers bounded repair
- repair failure produces invalid-decision observation
- dangerous command is not rejected by decision solely for danger
- well-formed unknown tool reaches registry resolution boundary

## Open Questions For Implementation Planning

These details can be finalized during implementation planning:

- exact JSON schema validator
- exact mock script file format
- exact id generation strategy
- exact malformed JSON recovery behavior
- exact response preview length
- exact provider registry config path
- exact retry backoff constants

## Acceptance Criteria

This model/decision contracts design is accepted when:

- model contracts are provider-neutral
- mock provider is first-class
- `ModelRequest` has one source for visible tool schemas
- decision emits exactly one unapproved `ToolCall`
- invalid decisions are explicit and repair is bounded
- dangerous valid calls flow to governance
- real provider integration is not required for MVP tests
