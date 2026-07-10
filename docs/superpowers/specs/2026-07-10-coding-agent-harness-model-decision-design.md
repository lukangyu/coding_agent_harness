# Coding Agent Harness Model And Decision Design

Date: 2026-07-10

Status: draft for user review

Related documents:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-architecture-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tools-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-runtime-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-events-design.md`

## Purpose

This document specifies the first design pass for `model/` and `decision/`.

These modules are specified together because every turn passes from a context window to a model response, then from a model response to a validated `ToolCall`.

The key boundary:

```text
model/    adapts provider protocols and returns normalized model responses
decision/ validates agent semantics and returns ToolCall objects
```

## Core Decisions

1. `model/` does not know agent tool semantics.
2. `decision/` does not know provider-specific protocols.
3. The MVP must support deterministic mock model behavior.
4. The MVP normalizes to one `ToolCall` per turn.
5. Multi-tool model responses are deferred until single-call turn semantics are stable.

## model/ Responsibilities

`model/` owns:

- `ModelProvider` interface
- `MockModelProvider`
- model request and response data shapes
- provider registry
- provider adapters
- model routing interface
- retry/fallback interface
- streaming normalization interface
- usage metrics schema
- cache metrics schema

`model/` does not own:

- prompt template storage
- context projection strategy
- tool schema registry
- decision validation
- governance policy
- retry decisions at the agent semantic level

## decision/ Responsibilities

`decision/` owns:

- parsing normalized model responses
- validating model output against a decision schema
- normalizing the result into a `ToolCall`
- rejecting unknown or malformed calls
- invoking a decision repair path if configured
- producing invalid-decision observations when repair fails

`decision/` does not own:

- model provider protocols
- tool execution
- policy enforcement
- tool visibility
- tool handler behavior

## Model Request

The exact Python type is deferred, but `ModelRequest` should contain:

```text
request_id
session_id
thread_id
run_id
turn_id
profile_id
context_window
visible_tool_schemas
response_format
model_preferences
metadata
```

### context_window

Produced by `context/`. `model/` should not construct it.

### visible_tool_schemas

Produced from `ToolRegistry` and `VisibilityPolicy`. `model/` should not decide which tools are visible.

### response_format

Describes the expected decision shape. It may be provider-neutral JSON schema or a simpler internal schema.

## Model Response

`ModelResponse` is provider-neutral.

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
```

### raw_response_ref

Raw provider responses may be large. They may be stored as artifacts or omitted in mock tests. Events should store references, not large blobs.

### content

Textual response content, if present.

### tool_call_candidates

Provider-normalized tool call candidates, if the provider supports structured tool calls.

### usage

Provider-normalized usage:

```text
input_tokens
output_tokens
total_tokens
```

### cache

Provider-normalized cache fields:

```text
cached_input_tokens
cache_write_tokens
cache_hit_ratio
```

Not all providers expose these. Missing values should be explicit `unknown`, not silently zero.

## Provider Types

The MVP must implement:

```text
MockModelProvider
```

The design should support later adapters for:

```text
OpenAI-compatible provider
Anthropic provider
local Ollama/vLLM provider
```

Real providers must not be required for core tests.

## MockModelProvider

`MockModelProvider` is a first-class mechanism for deterministic tests.

It should support scripted responses such as:

```text
turn 1 -> ToolCall(read_file, ...)
turn 2 -> ToolCall(apply_patch, ...)
turn 3 -> ToolCall(run_command, purpose="test")
turn 4 -> ToolCall(finish, ...)
```

It should also support invalid responses for testing decision repair and failure handling.

Mock responses must not require network access or API credentials.

## Model Router

`ModelRouter` selects a provider/model for a request.

MVP behavior can be simple:

- use mock provider in tests
- use configured default provider for real runs

Future routing strategies:

- profile-based model selection
- cost-aware routing
- fallback provider
- fast model for repair/compression
- strong model for coding decisions

Routing strategy belongs to `model/`, but the agent profile may provide preferences.

## Streaming

The MVP may avoid streaming.

The design should leave room for provider streaming normalization:

```text
provider stream chunks -> normalized partial response events -> final ModelResponse
```

Streaming must not bypass decision validation. Only the final normalized response should become a `ToolCall`.

## Retry And Fallback

Provider-level retry handles:

- transient network failure
- rate limit
- provider timeout

Agent-semantic retry handles:

- invalid decision
- malformed tool args
- unknown tool call

Provider-level retry belongs to `model/`.

Decision repair belongs to `decision/`.

## Decision Contract

Every model response should be interpreted through a decision contract.

The contract describes:

- expected tool call shape
- whether text-only output is allowed
- finish tool requirements
- tool argument schema expectations
- whether reasoning text is allowed or ignored

The MVP should prefer structured JSON-like output in mock tests.

Example conceptual shape:

```json
{
  "tool": "read_file",
  "args": {
    "path": "README.md"
  },
  "message": "I will inspect the README."
}
```

This is illustrative, not a finalized schema.

## Decision Parsing

`decision/` should handle:

- provider structured tool-call candidates
- JSON content
- invalid or ambiguous content

Parsing output:

```text
ParsedDecision
```

Parsing does not mean the decision is valid.

## Decision Validation

Validation checks:

- exactly one tool call in MVP
- tool name is syntactically valid
- args are present
- args match declared tool schema shape
- no multiple conflicting finish/tool intents
- response does not request hidden execution by text trick

Validation does not check final permission. Permission belongs to `governance/`.

## ToolCall Normalization

After validation, `decision/` emits a provider-neutral `ToolCall`.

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
idempotency_key
source_response_id
```

`ToolCall` must later be resolved through `ToolRegistry`.

## Invalid Decision Handling

Invalid decisions should be explicit.

Flow:

```text
ModelResponseReceived
 -> DecisionParsed
 -> DecisionInvalid
 -> optional DecisionRepairRequested
 -> DecisionRepaired or DecisionInvalid
```

If repair fails:

```text
ObservationRecorded(type="invalid_decision")
ContextBlockAppended
```

The runtime may continue if retry budget allows.

The runtime must not invent a valid tool call.

## Decision Repair

Decision repair is optional in the MVP but should have an interface.

Repair inputs:

- invalid response summary
- validation errors
- visible tool names
- expected decision contract

Repair output:

- repaired model response or repaired parsed decision

Repair may use:

- deterministic parser recovery
- mock repair response in tests
- a model call in real mode

Repair must be bounded by retry limits.

## Events

`model/` should emit or coordinate:

```text
ModelRequestCreated
ModelResponseReceived
ModelRequestFailed
```

`decision/` should emit or coordinate:

```text
DecisionParsed
DecisionValidated
DecisionInvalid
DecisionRepairRequested
DecisionRepaired
ToolCallParsed
ToolCallValidated
```

The exact ownership of event emission may be coordinated by `runtime/`, but the facts belong to these module phases.

## Relationship To tools/

`decision/` does not execute tools.

`decision/` may perform schema-shape validation using tool schemas, but `ToolRegistry.resolve` remains the authoritative check that a tool exists.

If `decision/` cannot confirm schema shape without registry access, it may validate syntax first and let `tools/` produce `unknown_tool` or `invalid_args`.

## Relationship To governance/

`decision/` does not deny dangerous actions.

Example:

```text
run_command("rm -rf /")
```

may be a syntactically valid `ToolCall`, but governance must deny it.

## Relationship To context/

`model/` receives the projected context window.

`decision/` can produce invalid-decision observations that runtime appends through context.

Neither module mutates the context ledger directly.

## Relationship To telemetry/

`model/` should report:

- provider
- model
- latency
- token usage
- cache usage
- retry count

Detailed operational metrics live in `telemetry/`. Events may reference telemetry ids.

## Testing Requirements

Model and decision behavior must be testable without real LLMs.

Tests should cover:

- mock provider returns scripted model responses
- model request carries visible tool schemas
- model usage/cache metrics can be unknown without breaking
- valid JSON response becomes a `ToolCall`
- structured provider tool-call candidate becomes a `ToolCall`
- unknown tool name becomes invalid or unresolved according to chosen boundary
- multiple tool calls are rejected in MVP
- invalid response triggers repair path
- repair failure produces invalid-decision observation
- dangerous but syntactically valid command is not rejected by decision; it reaches governance

## MVP Requirements

The MVP must implement:

- `ModelProvider` interface
- `MockModelProvider`
- `ModelRequest`
- `ModelResponse`
- usage/cache metrics schema
- provider registry interface
- decision parser
- decision validator
- one-ToolCall normalization
- decision repair interface
- invalid-decision error model

The MVP may defer:

- real OpenAI/Anthropic providers
- streaming
- multi-tool calls
- complex model routing
- semantic validation beyond schema shape
- model-based repair implementation

## Open Questions For Adjacent Modules

These details require later module discussions:

- exact decision JSON schema
- exact tool schema representation
- whether unknown tool is a decision error or tool resolution error
- how many repair attempts are allowed
- whether text-only responses are allowed outside `finish`
- how visible tool schemas are serialized into context/model requests
- whether model response raw payload is stored as artifact
- provider credential flow

## Acceptance Criteria

This model/decision design is accepted when:

- `model/` owns provider adaptation but not agent semantics
- `decision/` owns response-to-ToolCall semantics but not provider protocols
- mock provider is first-class and required for tests
- MVP supports one `ToolCall` per turn
- invalid decisions are explicit and testable
- dangerous valid calls flow to governance rather than being hidden in decision logic
