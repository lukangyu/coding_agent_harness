# Coding Agent Harness Design Completion Review

Date: 2026-07-10

Status: implementation-aligned review

Related documents:

- `SPEC.md`
- `PLAN.md`
- `AGENTS.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tools-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tool-policy-contracts-design.md`

## Purpose

This review checks whether the current design docs are complete, consistent, and aligned with the implementation direction.

The main correction from this review:

```text
The formal module is tools/, not capabilities/.
```

`tools/` owns the unified `Tool` abstraction, `ToolRegistry`, tool schemas, built-in tools, and skill/tool metadata.

## Current Design Status

The core architecture is complete enough to continue implementation:

- one `ReActRuntime`
- `Session -> Thread -> Run -> Turn -> Event`
- explicit opt-in goal mode
- worker threads as subagent mechanism
- `Tool` as the single capability abstraction
- append-only `ContextLedger`
- provider-neutral model and decision contracts
- governance before execution
- event-sourced replay
- deterministic mock-model testing

The design now also explicitly defines the tool execution responsibility chain:

```text
decision -> tools -> governance -> execution -> tool_result -> context/events/telemetry
```

This chain is coordinated by `runtime/`. It is not a new top-level module.

## Corrected Naming

The earlier `capabilities/` name was incorrect for this project.

Accepted module boundary:

```text
tools/
```

Correct responsibilities:

- `tools/` resolves `ToolCall` through `ToolRegistry`
- `tools/` owns tool schema metadata
- `governance/` owns visibility, policy, approvals, and hooks
- `execution/` executes only `ApprovedToolCall`
- `tool_result/` produces model-safe observations

## Completed Design Areas

These areas have enough design detail:

- core hierarchy and lifecycle
- ingress and config contracts
- session, thread, and worker-thread contracts
- event envelope and payload contracts
- context, prompt, and profile contracts
- model and decision contracts
- tool and policy contracts
- execution, tool result, and artifact contracts
- memory, goal, eval, and telemetry contracts
- top-level `SPEC.md`
- implementation `PLAN.md`

## MVP Implementation Status

These areas are implemented enough for the deterministic MVP unless explicitly marked as deferred:

1. `VisibleToolMenu` projection by profile, goal state, thread state, and settings.
2. Tool input schema validation before governance. Implemented for the MVP JSON-Schema subset.
3. `ToolResolutionFailed` and `ToolValidationFailed` observations/events. Implemented in the runtime-coordinated responsibility chain.
4. Approval state, single-call approval correlation, and approval resume. Implemented with `ApprovalStore`, `ApprovalRecord`, stored `ToolCall` snapshots, `ApprovalSubmitted`, and runtime same-thread/new-run resume through `ToolExecutionCoordinator.resume_approval`.
5. Deterministic `HookChain` with fail-closed high-risk errors. Implemented in governance policy.
6. Handler dispatch by `handler_ref`, not hard-coded tool names.
7. Workspace service tools: `list_files`, `rg_search`, `git_status`, `git_diff_summary`. MVP handlers are implemented behind the unified `Tool` abstraction; `search_workspace` and `git_diff` remain compatibility aliases.
8. Edit service tools: `apply_patch`, rollback/checkpoint, conflict detection. MVP file-backed checkpoints and old/new patch replacement are implemented; richer unified-diff support remains future work.
9. Artifact-backed large tool results. MVP `ToolResultProcessor` stores truncated full outputs in `FileArtifactStore` and returns `ArtifactRef` values on the model-facing `Observation`.
10. Worker-thread tool handlers and message contracts. MVP `spawn_worker_thread`, `send_worker_message`, `get_worker_messages`, and `close_worker_thread` handlers are implemented through the unified Tool path and backed by `ThreadStore`.
11. Goal-mode finish evaluation. MVP `run_goal_message` invokes `GoalGovernor` on `finish`, emits goal evaluation events, appends bounded `goal_feedback`, and continues until criteria are satisfied or the turn budget is exceeded.
12. Telemetry spans for every tool-chain stage. MVP sidecar telemetry records `tool.resolve`, `tool.governance`, `tool.execution`, and `tool.result_processing` spans with trace ids, latency fields, and explicit unknown token/cache metrics.
13. Real provider adapters are deferred until after deterministic MVP handoff.
14. Distribution hardening beyond the current Dockerfile is deferred.

## Remaining Priority Recommendation

The original implementation sequence has been completed through the core deterministic harness. Remaining work is handoff-oriented:

1. Harden README, PLAN, REFLECTION, and final demo instructions.
2. Verify assignment deliverables with one command and a clean worktree.
3. Keep real provider adapters, Docker sandboxing, vector memory, remote MCP, and Web UI out of the deterministic MVP unless explicitly requested.

## Acceptance Criteria

This review is accepted when:

- no design document treats `capabilities/` as the formal module name
- `tools/` is the formal tool abstraction module
- responsibility-chain ownership is documented without adding a new top-level module
- remaining work is tracked as deferred or handoff work, not unresolved architecture
- the next implementation task follows the documented module boundaries
