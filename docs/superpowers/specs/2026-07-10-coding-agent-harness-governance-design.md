# Coding Agent Harness Governance Design

Date: 2026-07-10

Status: draft for user review

Related documents:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-architecture-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tools-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-runtime-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-events-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-model-decision-design.md`

## Purpose

This document specifies the first design pass for `governance/`.

`governance/` is the safety and control layer between a validated `ToolCall` and actual tool execution. It decides what the model can see, what a proposed tool call is allowed to do, whether approval is required, and which hooks should run around the call.

The central idea:

```text
ToolRegistry contains capabilities.
governance/ controls visibility and execution permission.
execution domains perform the approved work.
```

## Core Decisions

1. Governance applies to every `ToolCall`, including `finish`, `ask_user`, memory tools, and worker-thread tools.
2. Tool visibility and tool execution permission are related but separate decisions.
3. Hidden tools are still registered; they are not model-visible in the current turn.
4. A fabricated call to a hidden tool must be denied even if the tool exists in `ToolRegistry`.
5. Decision validation does not reject dangerous but well-formed calls. Governance evaluates risk.
6. Hooks are part of governance because they are policy extension points.
7. Hook execution is deterministic and bounded in the MVP.

## Governance Responsibilities

`governance/` owns:

- `VisibilityPolicy`
- `ExecutionPolicy`
- approval state model
- approval request and approval decision data shapes
- hook chain interfaces
- pre-tool and post-tool policy hooks
- risk metadata interpretation
- policy evaluation results
- denial and approval-required explanations
- trust boundary checks before execution

`governance/` does not own:

- tool registration
- tool handler implementation
- model response parsing
- context projection
- raw command execution
- workspace file operations
- artifact storage
- event persistence
- user/session identity storage

## Main Concepts

### VisibilityPolicy

`VisibilityPolicy` computes the `VisibleToolMenu` for a turn.

Inputs:

```text
ToolRegistry
AgentProfile
session state
thread state
run state
goal mode state
approval state
user settings
project settings
tool risk metadata
```

Output:

```text
VisibleToolMenu
```

Visibility controls what schemas are sent into `context/` and `model/`.

### ExecutionPolicy

`ExecutionPolicy` evaluates one resolved `ToolCall`.

Inputs:

```text
ResolvedToolCall
VisibleToolMenu
session/thread/run state
approval state
workspace trust state
tool risk metadata
project settings
```

Output:

```text
ExecutionPolicyDecision
```

Possible decisions:

```text
approved
approval_required
denied
```

### Approval

Approval is a first-class pause/resume mechanism.

Approval is required when a call is valid and potentially useful, but the system needs explicit permission before execution.

Examples:

- writing files
- applying patches
- running commands with side effects
- running long commands
- spawning worker threads with broad tool scope
- accessing memory outside the current thread scope

Approval does not mean the call is safe. It means the user or configured policy allowed this specific call under recorded conditions.

### HookChain

`HookChain` runs policy extensions around tool calls.

MVP hook points:

```text
before_tool_call
after_tool_call
on_tool_denied
on_approval_required
on_run_finish_attempt
```

Hooks can:

- allow a call to continue
- deny a call
- require approval
- annotate a call with metadata
- add warnings
- request extra observation processing

Hooks cannot directly execute tools in the MVP.

## Visibility Versus Execution Permission

Visibility answers:

```text
Should the model see this tool in the current turn?
```

Execution permission answers:

```text
May this specific resolved call execute now?
```

These are intentionally separate.

Example:

```text
run_command is visible in CodingProfile.
run_command("pytest") may be approved.
run_command("rm -rf /") must be denied.
```

Another example:

```text
submit_goal is registered.
submit_goal is hidden in ordinary coding runs.
A fabricated submit_goal call in ordinary mode is denied.
```

## Risk Model

Each tool should carry risk metadata.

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
```

Suggested risk levels:

```text
read
low
medium
high
critical
```

Risk level is not the full policy. It is a policy input.

## Default Policy Shape

The MVP should provide a conservative default policy.

### Usually Approved

These are generally approved when visible:

- `read_file`
- `list_files`
- `rg_search`
- `git_status`
- `git_diff_summary`
- `read_artifact`
- `list_artifacts`
- `finish`

### Approval Often Required

These often require approval depending on settings and mode:

- `write_file`
- `apply_patch`
- `rollback_to_checkpoint`
- `run_command`
- `spawn_worker_thread`
- `stop_thread`
- `merge_thread_result`
- `write_memory`
- `summarize_thread`

### Hidden Unless Enabled

These are registered but hidden unless their mode or phase enables them:

- `submit_goal`
- `evaluate_goal`
- broad thread management tools
- memory search outside current session scope
- approval administration tools

## Profile Interaction

`AgentProfile` provides policy preferences, not final authority.

Examples:

```text
CodingProfile -> workspace/edit/execution/control visible by default
PlanProfile -> workspace/control visible; edit/execution hidden by default
ReviewProfile -> workspace/control visible; write tools hidden by default
ResearchProfile -> workspace/artifact/memory/control visible; edit hidden by default
```

Governance combines profile preferences with settings and state.

The profile should not bypass governance.

## Mode And Phase Interaction

The system has one `ReActRuntime`. Different modes are profile and context configuration, not separate runtimes.

Governance receives mode-like state through:

- active `AgentProfile`
- goal mode enabled or disabled
- current run phase
- thread state
- approval state

This avoids a large mode class hierarchy while still allowing different tool menus.

## Approval Flow

When `ExecutionPolicy` returns `approval_required`:

```text
ToolExecutionPolicyEvaluated(approval_required)
ApprovalRequired
RunState waiting_approval
```

The runtime pauses. The call is not executed.

The approval request should include:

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
```

When approval input arrives through `ingress/`, governance evaluates whether it matches the pending request and whether it is still valid.

MVP resumption choice:

```text
start a resumed run with a new run_id and preserve correlation to the blocked ToolCall
```

This makes replay and audit clearer than mutating an old run in place.

## Denial Flow

When governance denies a call:

```text
ToolExecutionPolicyEvaluated(denied)
ToolCallDenied
ObservationRecorded(type="tool_denied")
ContextBlockAppended
```

The runtime may continue if budget allows.

Denial should be visible to the model as an observation. The model should get enough information to recover, but not enough to leak hidden policy details unnecessarily.

## Hook Chain

Hooks run as a responsibility chain.

Recommended conceptual interface:

```text
HookContext -> HookResult
```

`HookContext` contains:

```text
tool_call
tool_metadata
policy_decision_so_far
session/thread/run identifiers
visible tool names
risk metadata
settings
```

`HookResult` may contain:

```text
allow
deny
require_approval
annotations
warnings
redaction_rules
```

Hook ordering must be explicit and deterministic.

MVP hook behavior:

- local in-process hooks only
- no untrusted remote hook execution
- no hook-initiated tool execution
- bounded runtime
- hook failures fail closed for high-risk calls

## Relationship To tools/

`tools/` defines capabilities and tool metadata.

`governance/` consumes:

- tool schemas
- tool kinds
- tool risk metadata
- resolved tool identity

`governance/` does not call handlers directly. It returns an `ApprovedToolCall` or a denial/approval-required result to the runtime.

## Relationship To decision/

`decision/` validates that a model response can become a `ToolCall`.

`governance/` decides whether that `ToolCall` is allowed.

Example:

```text
decision/ accepts run_command("rm -rf /") as a syntactically valid ToolCall.
governance/ denies it.
```

## Relationship To runtime/

`runtime/` calls governance after tool resolution and before execution.

`runtime/` owns run state changes. Governance returns decisions that cause runtime transitions such as:

- continue to execution
- pause for approval
- record denial observation
- fail closed on policy error

## Relationship To context/

Governance affects context in two ways:

1. Visibility policy determines the visible tool schemas placed in the model context.
2. Denial and approval-required outcomes become observations appended through the runtime.

Governance does not mutate the context ledger directly.

## Relationship To execution/

`execution/` receives only approved calls.

Execution should not need to re-decide model-visible policy, but it may still enforce local sandbox constraints as a final safety boundary.

This creates defense in depth:

```text
governance policy -> approved call -> execution sandbox -> raw result
```

## Relationship To events/

Governance should produce or coordinate these facts:

```text
ToolMenuProjected
ToolVisibilityChecked
ToolExecutionPolicyEvaluated
ApprovalRequired
ToolCallApproved
ToolCallDenied
PreHookEvaluated
PostHookEvaluated
```

The exact emission owner may be `runtime/`, but the event facts belong to the governance phase.

## Relationship To eval/

Governance is one of the main places where replay invariants should be tested.

Important invariants:

- hidden tools cannot execute
- denied tools cannot execute
- approval-required calls pause before execution
- approved calls preserve their approval correlation
- replay does not re-run approved side effects
- hook outcomes are recorded

## MVP Requirements

The MVP must implement:

- `VisibilityPolicy` interface
- `ExecutionPolicy` interface
- default visibility rules for built-in profiles
- default execution policy for MVP built-in tools
- approval-required result model
- denied result model
- approved result model
- hook chain interface
- deterministic local hook ordering
- event facts for visibility, policy, approval, denial, and hook evaluation

The MVP may defer:

- remote hooks
- plugin hook sandboxing
- organization policy engine
- complex role-based access control
- persistent user identity model
- policy DSL
- per-provider policy specialization
- automatic policy learning

## Testing Requirements

Governance behavior must be testable without real tools or real LLMs.

Tests should cover:

- profile changes alter visible tool menu
- hidden but registered tool call is denied
- read-only workspace tools are approved when visible
- edit tools require approval or are approved according to settings
- dangerous command is denied
- approval-required call pauses before handler execution
- approval decision resumes the correlated call
- denied call becomes an observation
- hook can deny a call
- hook can require approval
- hook failure fails closed for high-risk calls
- policy events appear in the expected order

## Open Questions For Adjacent Modules

These details require later module discussions:

- exact project settings format for policy rules
- whether edit tools are auto-approved in local trusted workspaces
- approval expiration defaults
- whether user approvals are single-call or reusable for a narrow scope
- exact hook registration source
- exact shape of risk metadata on `Tool`
- how much denial detail should be shown to the model

## Acceptance Criteria

This governance design is accepted when:

- all tool calls pass through one policy path
- visibility and execution permission are separate concepts
- hidden tools cannot execute through fabricated calls
- dangerous valid calls are handled by governance, not decision parsing
- approval is a pause/resume mechanism with audit data
- hooks are deterministic, bounded, and cannot execute tools directly in the MVP
- execution receives only approved calls
