# Coding Agent Harness Architecture Consistency Review

Date: 2026-07-10

Status: draft for user review

Related documents:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-architecture-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tools-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-events-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-runtime-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-session-thread-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-model-decision-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-governance-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-execution-tool-result-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-context-prompts-agent-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-workspace-edit-artifact-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-memory-goal-eval-telemetry-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-ingress-config-design.md`

## Purpose

This document reviews the current module design set for consistency and turns scattered open questions into an interface decision backlog.

It does not replace the module documents. It gives the next design step a clean order.

## Current Coverage

The current design set covers the intended MVP module list:

```text
ingress/
config/
session/
thread/
runtime/
events/
agent/
prompts/
context/
model/
decision/
tools/
governance/
execution/
tool_result/
workspace/
edit/
artifact/
memory/
goal/
eval/
telemetry/
```

The main architecture is now:

```text
Session-managed, Thread-based, Event-sourced ReAct Coding Agent Harness
```

The main runtime path is:

```text
ingress
 -> session/thread target
 -> runtime
 -> context projection
 -> model
 -> decision
 -> ToolCall
 -> ToolRegistry
 -> governance
 -> execution
 -> RawToolResult
 -> tool_result
 -> Observation
 -> ContextLedger
 -> EventStore
```

## Stable Architecture Invariants

These decisions should be treated as stable unless the user explicitly revises the architecture.

### Tool Is The Top-Level Capability

`Tool` is the highest-level abstraction for agent-callable capability.

There is no separate top-level `Action` system.

### One Runtime

The system has one `ReActRuntime`.

Plan, Coding, Review, Research, and Goal behavior are configured through `AgentProfile`, context, governance, and visible tools.

### Session And Thread Boundary

`Session` is user-facing.

`Thread` is the agent work trajectory.

Subagent behavior uses worker threads under a session, not separate sessions.

### Context Is The Model-Input Concept

`context/` is the top-level model-input architecture.

`prompts/` is a versioned context-template registry, not the whole model input.

### Append-Only Cache Strategy

`ContextLedger` is append-only.

Compression appends `SummaryCheckpoint` blocks instead of rewriting history.

### Governance Before Execution

Every `ToolCall` must pass visibility, execution policy, approval, and hooks before execution.

Execution only receives `ApprovedToolCall`.

### Goal Mode Is Opt-In

Normal runs do not invoke `GoalGovernor`.

Goal mode starts only through explicit goal submission or explicit goal-enabled run request.

### Replay Does Not Execute Side Effects

Events are immutable facts.

Replay inspects recorded facts and must not re-run tools, commands, edits, or approvals.

## Consistency Findings

The module set is internally consistent on the major boundaries:

- `runtime/` coordinates but does not own policy, model protocols, or tool handlers.
- `model/` adapts provider protocols but does not know tool semantics.
- `decision/` normalizes model output into one `ToolCall` in the MVP.
- `governance/` handles dangerous valid calls instead of pushing safety into parsing.
- `execution/` dispatches approved calls and produces `RawToolResult`.
- `tool_result/` produces bounded, redacted `Observation`.
- `workspace/edit/artifact` are implementation domains behind tools.
- `events/` and `ContextLedger` remain separate.
- `telemetry/` records measurements and does not drive runtime control flow.

No current module document requires multiple runtimes, parent/child sessions, a second tool system, or default goal supervision.

## Decision Backlog Overview

The remaining design work is now mostly interface-level.

Recommended order:

```text
1. Core data contracts
2. Event and replay contracts
3. Tool and policy contracts
4. Context and prompt contracts
5. Execution and artifact contracts
6. Session/thread and worker contracts
7. Goal/memory/eval/telemetry contracts
8. Config and project-rule conventions
```

This order reduces churn because later modules depend on the earlier shared shapes.

## 1. Core Data Contracts

These should be decided first because many modules reference them.

### Tool

Need to define:

- exact Python data model
- tool id/name rules
- tool kind enum
- argument schema representation
- output schema representation
- risk metadata shape
- handler binding metadata

Recommended default:

```text
Tool is a dataclass or pydantic model with stable JSON serialization.
Schema representation uses JSON Schema-compatible dicts.
ToolKind is a string enum.
```

### ToolCall

Need to define:

- exact Python data model
- required ids
- args representation
- idempotency key generation
- source response linkage
- message field behavior

Recommended default:

```text
ToolCall is provider-neutral and contains exactly one tool invocation in MVP.
```

### ApprovedToolCall

Need to define:

- approval context fields
- policy decision reference
- whether original `ToolCall` is embedded or referenced

Recommended default:

```text
ApprovedToolCall wraps ToolCall plus policy/approval metadata.
```

### Observation

Need to define:

- status enum
- summary/content fields
- truncation and redaction metadata
- artifact refs
- classification values

Recommended default:

```text
Observation is the only model-facing tool result shape.
```

## 2. Event And Replay Contracts

### Event Payload Schemas

Need to define exact payload schemas for core event types:

- ingress events
- run/turn lifecycle events
- model/decision events
- tool lifecycle events
- governance events
- execution/result events
- context events
- goal/memory/eval events

Recommended default:

```text
EventEnvelope is generic.
Payload schemas are versioned by event_type and schema_version.
```

### Sequence Allocation

Need to decide whether `sequence` is allocated by caller or `EventStore`.

Recommended default:

```text
EventStore allocates monotonically increasing sequence per thread stream.
Caller supplies causation/correlation ids.
```

### Event Streams

Need to decide whether session-level events use a separate stream.

Recommended default:

```text
Thread events are primary.
Session-level events may use thread_id=null with a session stream.
MVP can store both in one JSONL file while preserving session_id/thread_id fields.
```

### ContextBlockAppended Relationship

Need to decide whether the event stores the context block content or a reference.

Recommended default:

```text
Small context blocks may be embedded.
Large blocks use artifact/context block refs.
ContextLedger remains authoritative for projection.
```

## 3. Tool And Policy Contracts

### Tool Schema Representation

Need to decide exact schema format used by:

- `ToolRegistry`
- context projection
- model request
- decision validation

Recommended default:

```text
Use provider-neutral JSON Schema subset.
Adapters convert it to provider-specific formats.
```

### Unknown Tool Boundary

Need to decide whether unknown tool is a decision error or tool resolution error.

Recommended default:

```text
Syntactically malformed names fail in decision.
Well-formed unknown names fail at ToolRegistry.resolve as ToolResolutionFailed.
```

### Approval State Machine

Need to define:

- pending approval state
- approved/denied/cancelled states
- expiration behavior
- correlation to blocked `ToolCall`
- resume behavior

Recommended default:

```text
Approval is single-call by default.
Approval resume creates a new run_id and preserves correlation to the blocked tool_call_id.
```

### Hook Ordering

Need to define:

- hook registration source
- hook order
- failure policy
- hook result merge rules

Recommended default:

```text
Built-in hooks run before project hooks.
Hooks run in deterministic configured order.
High-risk hook failures fail closed.
Hooks cannot execute tools in MVP.
```

### Dangerous Command Specification

Need to define:

- denylist or classifier
- project-specific restrictions
- shell metacharacter handling
- destructive path rules

Recommended default:

```text
Use explicit conservative rules first, not model-based risk classification.
```

## 4. Context And Prompt Contracts

### Template File Format

Need to decide exact file format for context templates.

Recommended default:

```text
Markdown templates with frontmatter metadata.
```

### Project Rules Placement

Need to decide whether project rules are templates, config blocks, or loaded context blocks.

Recommended default:

```text
config/ loads project rules as a versioned source.
context/ projects them as stable context blocks.
prompts/ does not own project rules.
```

### Token Estimation

Need to define token estimator.

Recommended default:

```text
Use a deterministic approximate estimator in MVP.
Provider-specific tokenizers are optional later.
```

### Context Budget Defaults

Need default budgets for:

- model context window
- observation size
- file read size
- search result count
- summary trigger threshold

Recommended default:

```text
Pick conservative defaults and expose them through config.
```

### Visible Tool Schema Serialization

Need to define how tool schemas are rendered into context/model requests.

Recommended default:

```text
ContextWindow carries structured tool_schemas separately from text blocks.
Projection diagnostics include deterministic visible_tool_names ordering.
```

## 5. Execution And Artifact Contracts

### Patch Format

Need to choose exact patch format.

Recommended default:

```text
Use unified diff or a small apply_patch grammar compatible with tests.
Do not invent multiple patch formats in MVP.
```

### Checkpoint Implementation

Need to decide first checkpoint strategy.

Recommended default:

```text
Use file-backed snapshots for touched files.
Do not require git for unit tests.
```

### Artifact Store Layout

Need to choose artifact path and metadata format.

Recommended default:

```text
.coding-agent/artifacts/<artifact_id>/content
.coding-agent/artifacts/<artifact_id>/metadata.json
```

### Output Limits

Need defaults for:

- max observation bytes
- max raw result bytes before artifact
- max file read bytes
- max search matches
- command timeout

Recommended default:

```text
All limits live in config and are copied into the run config snapshot.
```

### Environment Policy

Need to define allowed environment variables for subprocesses.

Recommended default:

```text
Start with a minimal inherited environment allowlist.
Secrets are not passed unless explicitly configured later.
```

## 6. Session, Thread, And Worker Contracts

### Resume After Approval

Need to settle same run id or new run id.

Recommended default:

```text
New run_id on approval resume.
Preserve approval_id, previous run_id, and blocked tool_call_id as correlation metadata.
```

### Worker Thread Message Model

Need to define:

- worker task input
- message event shape
- parent/worker correlation
- read/merge behavior

Recommended default:

```text
Worker thread is a normal thread with parent_thread_id and worker_task metadata.
Messages are events and context blocks scoped to that worker thread.
```

### Worker Return Contract

Need to define result shape for `merge_thread_result`.

Recommended default:

```text
Worker returns summary, artifacts, changed files, open questions, and confidence.
Parent merge appends an observation/context block.
```

### Thread Reuse

Need to decide MVP behavior.

Recommended default:

```text
Manual or explicit reuse only.
Automatic scoring is deferred.
```

## 7. Goal, Memory, Eval, And Telemetry Contracts

### Memory Storage

Need to choose storage.

Recommended default:

```text
File-backed JSONL or JSON store under .coding-agent/memory.
No vector store in MVP.
```

### Summary Generation

Need to decide generation source.

Recommended default:

```text
Interface plus deterministic mock summaries for tests.
Model-based summarization can be added later.
```

### Goal Start API

Need exact API for goal mode.

Recommended default:

```text
GoalSubmitted ingress event creates GoalSpec and starts/resumes a thread in goal mode.
RunRequested may reference existing goal_id with goal_mode_enabled=true.
```

### Goal Success Criteria

Need to define format.

Recommended default:

```text
Text list in MVP, optional structured criteria later.
```

### Golden Trace Format

Need to define file format.

Recommended default:

```text
YAML or JSON fixture with expected event_type sequence and selected payload assertions.
```

### Telemetry Storage

Need to decide whether telemetry is event metadata or sidecar.

Recommended default:

```text
TelemetryRecord is sidecar JSONL keyed by trace_id/span_id.
Events may reference telemetry_span_id.
```

## 8. Config And Project Rule Conventions

### File Names

Need exact names for:

- project settings
- project rules
- prompt templates
- golden traces

Recommended default:

```text
.coding-agent/settings.toml
.coding-agent/project-rules.md
prompts/**/*.md
tests/golden_traces/*.json
```

### Config Format

Need to choose format.

Recommended default:

```text
TOML for settings.
Markdown for project rules and templates.
JSON for machine fixtures.
```

### Environment Variables

Need to decide whether env overrides are allowed in course demo.

Recommended default:

```text
Allow non-secret toggles.
Do not require provider credentials for MVP tests.
```

## User Decisions Needed

Most items can be decided by implementation taste, but these are product-level choices worth asking the user before locking in:

1. Should edit tools be auto-approved in a trusted local workspace, or always require approval in the MVP?
2. Should approval be strictly single-call, or reusable for a narrow scope such as "allow pytest for this run"?
3. Should `write_file(..., mode="append")` be enabled by default, or hidden until explicitly needed?
4. Should goal success criteria stay free-text in MVP, or should they support a small structured checklist?
5. Should config use TOML, YAML, or JSON?
6. Should artifacts live inside `.coding-agent/` in the repo, or outside the repo workspace by default?

Recommended answers for MVP:

```text
1. Edits require approval by default.
2. Approval is single-call by default.
3. Append mode disabled or approval-required by default.
4. Goal criteria are free-text/list text in MVP.
5. TOML settings, Markdown rules/templates, JSON traces.
6. Artifacts under .coding-agent/ with gitignore guidance.
```

## Next Design Step

The next useful document should be:

```text
coding-agent-harness-core-contracts-design.md
```

It should define the exact schemas for:

- `Tool`
- `ToolCall`
- `ApprovedToolCall`
- `RawToolResult`
- `Observation`
- `EventEnvelope`
- `ContextBlock`
- `AgentProfile`
- `ModelRequest`
- `ModelResponse`

After that, implementation planning can become much more concrete.

## Acceptance Criteria

This consistency review is accepted when:

- it confirms the current module set covers the MVP design scope
- it identifies stable architecture invariants
- it turns open questions into an ordered decision backlog
- it separates user-level choices from implementation-level choices
- it recommends a next schema/contracts design document
