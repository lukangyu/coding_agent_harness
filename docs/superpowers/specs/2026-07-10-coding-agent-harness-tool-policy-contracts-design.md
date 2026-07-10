# Coding Agent Harness Tool And Policy Contracts Design

Date: 2026-07-10

Status: draft for user review

Related documents:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tools-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-governance-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-core-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-event-payload-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-context-prompts-agent-design.md`

## Purpose

This document specifies the first design pass for the contracts connecting `tools/` and `governance/`.

The purpose is to make the capability system precise:

```text
ToolRegistry = all known capabilities
VisibleToolMenu = current model-visible capabilities
ToolCall = one model-proposed invocation
PolicyDecision = governance result
ApprovedToolCall = execution input
```

## Core Decisions

1. `Tool` remains the only top-level capability abstraction.
2. `ToolRegistry` is the only registry of agent-callable capabilities.
3. `VisibleToolMenu` is a projection, not a second registry.
4. `ToolCall` must resolve through `ToolRegistry` before policy evaluation.
5. Hidden but registered tools must be denied if fabricated by the model.
6. Governance produces `PolicyDecision`; execution receives only `ApprovedToolCall`.
7. Hooks can modify policy outcome metadata, deny, or require approval, but cannot execute tools in the MVP.

## ToolRegistry Contract

`ToolRegistry` stores registered `Tool` definitions.

Required behavior:

```text
register(tool) -> Tool
get(tool_name) -> Tool | not_found
list_all() -> list[Tool]
resolve(tool_call) -> ResolvedToolCall | ToolResolutionError
schema_hash(tool_names=None) -> hash
```

Rules:

- tool names are unique
- tool names are stable
- registry order is deterministic
- registry does not decide visibility
- registry does not execute handlers
- registry may validate tool name syntax

## Tool Definition Contract

`Tool` fields are defined in the core contracts document.

Additional contract rules:

- `input_schema` is required
- `output_schema` may be minimal in MVP
- `risk` is required for governance
- `handler_ref` is required for executable tools
- `enabled_by_default` is only a preference, not final visibility

Recommended name format:

```text
lowercase_snake_case
```

## Tool Schema Contract

Tool schemas should use a provider-neutral JSON Schema-compatible subset.

Supported MVP schema features:

```text
type
properties
required
description
enum
items
default
additionalProperties
```

Deferred schema features:

```text
oneOf
anyOf
allOf
patternProperties
recursive schemas
provider-specific tool annotations
```

Adapters may translate the neutral schema to provider-specific formats.

## VisibleToolMenu Contract

`VisibleToolMenu` is the current turn's model-visible tool projection.

Recommended fields:

```text
menu_id
session_id
thread_id
run_id
turn_id
profile_id
visible_tools
hidden_tool_names
tool_schema_hash
policy_version
created_at
metadata
schema_version
```

`visible_tools` should contain bounded schema views, not handler refs.

Ordering must be deterministic.

## Tool Schema View

The model should see a `ToolSchemaView`, not the full internal `Tool`.

Recommended fields:

```text
name
kind
description
input_schema
policy_hints
```

`policy_hints` must be safe and bounded.

Do not expose:

- handler internals
- secret policy rules
- exact denylist internals
- filesystem implementation details

## VisibilityPolicy Contract

`VisibilityPolicy` computes `VisibleToolMenu`.

Conceptual interface:

```text
compute_visible_menu(input) -> VisibleToolMenu
```

Input:

```text
ToolRegistry
AgentProfile
session_state
thread_state
run_state
goal_state
approval_state
project_settings
user_settings
```

Output:

```text
VisibleToolMenu
```

It should be deterministic for the same input.

## Default Profile Visibility

Profile visibility is a default preference. Governance is final authority.

MVP baseline:

```text
coding   -> workspace, edit, execution, control, artifact
plan     -> workspace, control, artifact
review   -> workspace, control, artifact
research -> workspace, memory, artifact, control
```

Thread and memory tools may be enabled by settings or phase.

Goal tools are hidden unless goal mode is active or explicit goal flow starts.

## ToolCall Contract

`ToolCall` is produced by `decision/`.

Rules:

- one invocation per turn in MVP
- `args` must be an object
- `tool_name` must be syntactically valid
- unknown well-formed names are resolved by `ToolRegistry`
- `idempotency_key` is required for side-effecting calls before execution

`ToolCall` is not approved.

## Tool Resolution Contract

`ToolRegistry.resolve(tool_call)` returns:

```text
ResolvedToolCall
```

or:

```text
ToolResolutionError
```

Resolution checks:

- tool name exists
- tool is registered
- args can be checked against the registered input schema when possible

Resolution does not check:

- model visibility
- approval
- execution policy
- sandbox constraints

## ToolResolutionError

Recommended fields:

```text
tool_call_id
tool_name
error_type
message
recoverable
metadata
```

Error types:

```text
unknown_tool
invalid_tool_name
invalid_args
schema_unavailable
```

## ExecutionPolicy Contract

`ExecutionPolicy` evaluates one `ResolvedToolCall`.

Conceptual interface:

```text
evaluate(input) -> PolicyDecision
```

Input:

```text
resolved_tool_call
visible_tool_menu
session_state
thread_state
run_state
approval_state
workspace_trust_state
project_settings
user_settings
```

Decision values:

```text
approved
approval_required
denied
```

Policy evaluation must check:

- tool was visible in the current menu
- tool risk metadata
- path restrictions
- command restrictions
- approval state
- run/thread state
- hook outcomes

## Default Execution Policy

MVP defaults:

```text
read-only workspace tools -> approved when visible
artifact read/list -> approved when visible
finish -> approved when visible
edit tools -> approval_required by default
run_command -> approval_required or denied by command risk
thread tools -> approval_required unless narrow and explicitly enabled
memory writes -> approval_required by default
goal tools -> hidden unless goal mode or explicit goal flow
```

Dangerous commands should be denied by explicit conservative rules.

## Approval Contract

Approval is single-call by default in the MVP.

Approval states:

```text
pending
granted
denied
expired
cancelled
consumed
```

Approval scope:

```text
single_tool_call
```

Future scopes may include:

```text
same_command_for_run
same_tool_for_run
narrow_path_scope
```

These are deferred.

## Approval Resume Contract

When approval is granted:

```text
pending tool_call_id
 -> ApprovalGranted
 -> new RunStarted
 -> same thread
 -> correlation to blocked tool_call_id
```

MVP default:

```text
approval resume creates a new run_id
```

This keeps audit and replay clear.

## ApprovedToolCall Contract

`ApprovedToolCall` wraps:

```text
ToolCall
Tool
PolicyDecision
approval_context
```

Execution accepts only `ApprovedToolCall`.

If approval was not required, `approval_context` may record:

```text
approved_by_policy
policy_version
```

## HookChain Contract

Hooks run inside governance.

MVP hook points:

```text
before_tool_call
after_tool_call
on_tool_denied
on_approval_required
on_run_finish_attempt
```

Hook ordering:

```text
built_in hooks
project hooks
profile hooks
```

Within each group, configured order is deterministic.

## HookContext

Recommended fields:

```text
hook_point
tool_call
tool
policy_decision_so_far
session_id
thread_id
run_id
turn_id
visible_tool_names
risk
settings_hash
metadata
```

## HookResult

Recommended fields:

```text
hook_id
result
reason
warnings
annotations
redaction_rules
metadata
```

Result values:

```text
allow
deny
require_approval
annotate
error
```

High-risk hook errors fail closed.

Hooks cannot call tools in the MVP.

## Dangerous Command Policy

The MVP should use explicit conservative rules.

Inputs:

```text
command
cwd
purpose
workspace_root
restricted_paths
```

Policy outcomes:

```text
approved
approval_required
denied
```

Examples of denied patterns:

- destructive root operations
- commands targeting paths outside workspace
- shell commands that hide destructive behavior
- commands attempting to exfiltrate secrets

The exact denylist belongs to implementation planning, but the contract should support a clear `denial_reason`.

## Policy Explanation Contract

Every deny or approval-required decision should include a model-safe explanation.

Recommended fields:

```text
reason
model_visible_message
internal_details_ref
```

`model_visible_message` must be safe to append as an observation.

`internal_details_ref` may point to a redacted artifact or event metadata for audit.

## Events Required By This Contract

The following events should be emitted or coordinated:

```text
ToolMenuProjected
ToolResolved
ToolResolutionFailed
ToolVisibilityChecked
ToolExecutionPolicyEvaluated
ApprovalRequired
ApprovalGranted
ApprovalDenied
ApprovalExpired
ToolCallApproved
ToolCallDenied
PreHookEvaluated
PostHookEvaluated
```

Event payloads are defined in the event payload contracts document.

## Relationship To Context

`VisibleToolMenu` is projected into `ContextWindow.tool_schemas`.

Hidden tools must not appear in model-visible context.

Policy denial and approval-required outcomes become observations through runtime and `tool_result/`.

## Relationship To Execution

Execution receives:

```text
ApprovedToolCall
```

Execution does not receive:

```text
ToolCall
ResolvedToolCall
PolicyDecision alone
```

Execution may still fail closed on sandbox violations.

## Responsibility Chain Contract

The tool and policy boundary participates in the shared tool execution responsibility chain:

```text
ToolCall
 -> ToolRegistry.resolve
 -> VisibilityPolicy.compute_visible_menu
 -> ExecutionPolicy.evaluate
 -> HookChain.run
 -> PolicyDecision
 -> ApprovedToolCall | ApprovalRequest | denial observation
```

Ownership rules:

- `tools/` owns resolution and schema metadata.
- `governance/` owns visibility, policy, approvals, and hooks.
- `execution/` owns side effects after approval.
- `tool_result/` owns model-safe observations.
- `runtime/` coordinates the chain and lifecycle transitions.

Short-circuit rules:

- unknown well-formed tool names fail at `ToolRegistry.resolve`
- hidden registered tools fail in governance
- invalid arguments fail before side effects
- approval-required calls pause the thread and do not execute
- denied calls become model-safe observations and events
- hook errors fail closed for high-risk calls

This contract deliberately avoids a separate top-level execution-chain module. A helper may exist inside `runtime/`, but the responsibility ownership remains distributed as above.

## MVP Requirements

The MVP must implement contracts for:

- `ToolRegistry`
- `ToolSchemaView`
- `VisibleToolMenu`
- `VisibilityPolicy`
- `ToolResolutionError`
- `ExecutionPolicy`
- `PolicyDecision`
- `ApprovalRequest`
- approval state
- `ApprovedToolCall`
- `HookChain`
- `HookContext`
- `HookResult`
- responsibility-chain short-circuit outcomes

The MVP may defer:

- plugin marketplace tools
- remote MCP tools
- reusable approval scopes
- policy DSL
- untrusted hook sandbox
- model-based risk classification
- organization-wide RBAC

## Testing Requirements

Tool and policy contract tests should cover:

- registry resolves known tool
- registry rejects unknown tool
- visible menu is deterministic
- hidden registered tool is denied when fabricated
- visible read-only tool is approved
- edit tool requires approval by default
- dangerous command is denied
- approval grant produces an approved call for the correlated tool call
- approval denial produces model-safe denial observation data
- hook can deny a call
- hook can require approval
- high-risk hook error fails closed
- execution rejects non-approved calls

## Open Questions For Implementation Planning

These details can be finalized during implementation planning:

- exact JSON Schema validator
- exact dangerous command denylist
- exact hook registration file format
- exact policy version/hash algorithm
- exact default command allowlist
- exact approval expiration duration
- whether memory writes always require approval in local MVP

## Acceptance Criteria

This tool/policy contracts design is accepted when:

- `ToolRegistry` and `VisibleToolMenu` are clearly separate
- tool schemas are provider-neutral
- governance is the only path from `ToolCall` to `ApprovedToolCall`
- hidden tools are denied even when registered
- approval is single-call by default
- hooks are deterministic and cannot execute tools in the MVP
- execution receives only approved calls
