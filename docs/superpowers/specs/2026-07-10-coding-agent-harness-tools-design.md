# Coding Agent Harness Tools Design

Date: 2026-07-10

Status: draft for user review

Related architecture document:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-architecture-design.md`

## Purpose

This document specifies the first design pass for the `tools/` module. It fixes the capability model, built-in MVP tool list, visibility model, and governance relationship.

It intentionally does not finalize Python class definitions, event payload schemas, or handler implementation details. Those details will be specified after the adjacent `events/`, `governance/`, and `execution/` designs are accepted.

## Core Decision

`Tool` is the highest-level capability abstraction in the harness.

```text
Tool = anything the agent can call
ToolCall = one runtime invocation of a tool
ToolKind = category of tool
```

The runtime should not maintain separate top-level concepts for actions, control commands, memory calls, thread operations, or finish requests. They all use the same `Tool` and `ToolCall` lifecycle.

`Action` may exist as a lightweight internal name for a parsed model intent, but it is not a core architecture concept.

## Goals

The tool design must provide:

- one menu of agent-callable capabilities
- one registry for all tools
- one lifecycle for all calls
- one governance entry point
- one event model for execution and replay
- one deterministic testing model

This keeps the system simple to explain and test.

## Non-Goals

The MVP does not need:

- a plugin marketplace
- remote MCP tools
- dynamic third-party tool installation
- complex tool dependency resolution
- multiple independent tool systems for workspace/edit/execution

These may be added later through the same `ToolRegistry` abstraction.

## Main Concepts

### ToolRegistry

`ToolRegistry` stores the full set of tools known to the system.

It is the runtime's only capability entry point.

The registry is not the same as the model-visible tool menu. It may contain tools that are not exposed in the current turn.

### VisibleToolMenu

`VisibleToolMenu` is the current turn's projection of tools that the model is allowed to see.

It is computed from:

- `ToolRegistry`
- active `AgentProfile`
- thread/session state
- goal mode state
- user approvals
- visibility policy

### ToolCall

`ToolCall` is a single invocation proposed by the model and validated by the decision layer.

It must be resolved against `ToolRegistry` before governance or execution.

### ApprovedToolCall

`ApprovedToolCall` is a tool call that passed visibility and execution policy checks.

Only approved calls may reach execution.

## Tool Kinds

The MVP uses these tool kinds:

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

Tool kind is a classification field, not a separate execution path. All tool kinds share the same lifecycle.

## Unified Tool Lifecycle

Every tool call follows this lifecycle:

```text
ModelResponse
 -> decision parser
 -> ToolCall
 -> ToolRegistry.resolve
 -> VisibilityPolicy
 -> ExecutionPolicy
 -> HookChain
 -> ApprovedToolCall
 -> tool handler
 -> RawToolResult
 -> ToolResultProcessor
 -> Observation
 -> ContextLedger
 -> EventStore
```

This lifecycle applies to `finish`, `ask_user`, `write_memory`, and `spawn_worker_thread` as much as it applies to `read_file` or `run_command`.

## Tool Execution Responsibility Chain

The unified lifecycle is a responsibility chain coordinated by `runtime/`.

It is not a new top-level module and it must not create a second tool system.

Each responsibility has one owning module:

```text
decision/      -> parse provider-neutral response into ToolCall
tools/         -> resolve ToolCall against ToolRegistry and tool schema
governance/    -> compute visibility, policy decision, approval, and hooks
execution/     -> execute only ApprovedToolCall through handler_ref
tool_result/   -> turn RawToolResult into Observation
artifact/      -> store large or durable outputs referenced by Observation
context/       -> append model-safe Observation as ContextBlock
events/        -> record every lifecycle fact for replay
telemetry/     -> record trace/span/latency/token/cache diagnostics
```

The chain has explicit short-circuit points:

```text
unknown tool          -> ToolResolutionFailed observation/event
invalid args          -> ToolValidationFailed observation/event
hidden tool           -> ToolCallDenied observation/event
policy denied         -> ToolCallDenied observation/event
approval required     -> ApprovalRequired event and thread pause
hook denied           -> ToolCallDenied observation/event
sandbox violation     -> RawToolResult(ok=false) then Observation
handler failure       -> RawToolResult(ok=false) then Observation
result too large      -> ArtifactRef + truncated Observation
```

Only one object may cross into `execution/`:

```text
ApprovedToolCall
```

`ToolCall`, `ResolvedToolCall`, and `PolicyDecision` alone are insufficient.

For implementation, the chain may be represented as a coordinator class or function inside `runtime/`, but the individual responsibilities stay in the owning modules above.

## MVP Built-In Tools

### workspace

Workspace tools read and inspect the codebase. They do not modify files.

```text
read_file(path, start_line=None, end_line=None, max_bytes=None)
list_files(path=None, pattern=None, max_entries=None)
rg_search(query, path=None, glob=None, max_matches=None)
git_status()
git_diff_summary(paths=None)
```

`read_file` supports optional line ranges. There is no separate `read_file_range` tool.

### edit

Edit tools express and apply file changes.

```text
write_file(path, content, mode="overwrite|append")
apply_patch(patch)
rollback_to_checkpoint(checkpoint_id)
```

`rollback_to_checkpoint` is part of the safety model. The implementation may start as an interface and become deeper after checkpoint semantics are specified.

### execution

Execution tools run commands or processes.

```text
run_command(command, cwd=None, timeout=None, purpose=None)
```

There is no separate `run_tests` tool in the MVP. Test, lint, typecheck, and build feedback are represented through `run_command(..., purpose="test|lint|typecheck|build")` and classified by `tool_result/`.

### control

Control tools manage interaction and turn-level behavior.

```text
finish(message, artifacts=None)
ask_user(question, options=None)
update_plan(plan_patch)
request_approval(reason, proposed_tool_call)
```

`finish` is a normal tool. In ordinary runs, it ends the run. In goal mode, it triggers goal evaluation before the run is allowed to finish.

### thread

Thread tools manage worker-thread behavior.

```text
spawn_worker_thread(task, profile=None, tool_scope=None, budget=None)
send_thread_message(thread_id, message)
read_thread_messages(thread_id, since=None)
list_threads(status=None)
stop_thread(thread_id, reason=None)
merge_thread_result(thread_id, strategy=None)
```

Worker threads implement subagent-style work. They are threads under a session, not child sessions.

### memory

Memory tools expose lightweight memory operations.

```text
write_memory(scope, content, tags=None)
search_memory(query, scope=None, max_results=None)
summarize_thread(thread_id=None)
```

The MVP memory model is scratchpad plus thread summary. Long-term vector memory is deferred.

### artifact

Artifact tools let the model reference durable large outputs without placing them fully in context.

```text
read_artifact(artifact_id, range=None)
list_artifacts(thread_id=None, kind=None)
```

System code may create artifacts automatically from tool results. `create_artifact` does not need to be model-visible in the MVP.

### goal

Goal tools support opt-in goal mode.

```text
submit_goal(goal_spec)
evaluate_goal(goal_id=None)
```

Goal tools are hidden unless goal mode is enabled or the user explicitly starts a goal flow.

## Tool Visibility

Tool registration and tool visibility are separate.

```text
ToolRegistry = all known tools
VisibleToolMenu = tools exposed to the model for this turn
```

Tools may be registered but hidden.

Visibility is computed from:

- active `AgentProfile`
- user permissions
- session and thread state
- goal mode state
- tool risk metadata
- current phase of the run
- previous approvals

## Default Profile Visibility

### CodingProfile

Default visible tools:

- workspace tools
- edit tools
- execution tools
- control tools
- artifact tools

Memory and thread tools may be enabled by settings or phase, but are not part of the conservative default baseline.

### PlanProfile

Default visible tools:

- read/search workspace tools
- `ask_user`
- `update_plan`
- `finish`
- artifact tools

Edit and execution tools are hidden by default.

### ReviewProfile

Default visible tools:

- read/search/git/diff workspace tools
- control tools
- artifact tools

Edit and execution tools are hidden by default.

### ResearchProfile

Default visible tools:

- read/list/search workspace tools
- control tools
- memory tools
- artifact tools

Edit, execution, and thread tools are hidden by default.

### Goal Tools

Goal tools are visible only when:

- goal mode is enabled, or
- the user explicitly starts a goal flow, or
- a governance-approved system flow needs goal evaluation

### Thread Tools

Thread tools are visible only when:

- the profile allows worker-thread behavior, or
- the user is managing threads directly, or
- a system-approved worker-thread flow is active

## Two Gates

The system has two gates.

### VisibilityPolicy

Determines whether a tool appears in the current model menu.

Hidden tools should not be shown to the model.

### ExecutionPolicy

Determines whether a proposed tool call may execute.

Even if a model fabricates a hidden tool call, execution policy must deny it.

This gives deterministic safety:

```text
not visible -> not executable unless explicitly approved by system policy
```

## Tool Metadata

Each tool needs metadata sufficient for visibility, governance, testing, and documentation.

The precise Python type is not finalized, but the metadata should include:

```text
name
kind
description
input_schema
output_schema
risk_level
default_visibility
profile_visibility
required_permissions
requires_approval
result_kind
handler_ref
```

`risk_level` should be a simple enum in the MVP, such as:

```text
low
medium
high
critical
```

## Event Requirements

The exact event schemas are deferred to the `events/` design, but the tool lifecycle needs events for:

```text
ToolMenuProjected
ToolCallParsed
ToolCallValidated
ToolResolved
ToolVisibilityChecked
ToolExecutionPolicyEvaluated
ToolCallApproved
ToolCallDenied
ApprovalRequired
PreHookEvaluated
ToolCallExecuted
RawToolResultReceived
ToolResultProcessed
ObservationRecorded
```

Common denial reasons should include:

```text
unknown_tool
tool_not_visible
invalid_args
permission_denied
approval_required
policy_denied
hook_denied
session_not_running
thread_not_running
```

## Relationship To Implementation Domains

`tools/` is the capability facade.

Implementation domains are behind tool handlers:

```text
read_file      -> workspace service
list_files     -> workspace service
rg_search      -> workspace service
git_status     -> workspace service
apply_patch    -> edit service
write_file     -> edit service
rollback       -> edit service
run_command    -> execution service
write_memory   -> memory service
spawn_worker   -> thread service
evaluate_goal  -> goal service
```

The runtime, model menu, governance, and event model should not depend on these internal service distinctions.

## Testing Requirements

Tool behavior must be testable without a real LLM.

At minimum, tests should cover:

- registry can register and resolve built-in tools
- visible menu differs by profile
- hidden tool calls are denied
- `read_file` supports whole-file and ranged reads
- `run_command(..., purpose="test")` can be classified as feedback by `tool_result/`
- `finish` is a tool call
- goal mode changes `finish` behavior
- worker-thread tools are hidden unless enabled
- dangerous tools or arguments require approval or denial through governance

## Implementation Backlog

These details are already bounded by adjacent contracts and should be implemented incrementally:

- `VisibleToolMenu` projection by profile and goal state
- tool input schema validation before governance
- `ToolResolutionFailed` and `ToolValidationFailed` model-safe observations
- single-call approval state and approval resume
- deterministic `HookChain` with fail-closed high-risk errors
- handler dispatch by `handler_ref` rather than hard-coded tool names
- workspace/edit services behind tool handlers
- rollback/checkpoint semantics for edit tools
- artifact-backed large tool results
- worker-thread tool handlers and message contracts
- goal-mode finish evaluation
- telemetry spans for every chain stage

## Acceptance Criteria

This tool design is accepted when:

- `Tool` is accepted as the top-level capability abstraction
- `ToolCall` is accepted as the only runtime invocation model
- `ToolRegistry` is accepted as the only runtime capability entry point
- all model-visible actions are represented as tools
- hidden tools are still denied if fabricated by the model
- workspace/edit/execution are accepted as implementation domains behind tools
- the responsibility chain is coordinated through existing modules rather than a new top-level tool execution subsystem
