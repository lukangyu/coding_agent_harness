# Coding Agent Harness Context, Prompts, And Agent Profile Design

Date: 2026-07-10

Status: draft for user review

Related documents:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-architecture-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tools-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-runtime-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-model-decision-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-governance-design.md`

## Purpose

This document specifies the first design pass for `context/`, `prompts/`, and `agent/`.

These modules are specified together because they jointly decide what the model sees:

```text
AgentProfile + PromptRegistry + ContextLedger + VisibleToolMenu
 -> ContextWindowProjection
 -> ModelRequest
```

The design goal is cache-friendly, append-only, testable context construction.

## Naming Decision

The system should use `context` as the architectural concept.

`prompts/` exists as a versioned library of reusable context templates and instruction blocks. It does not own the complete model input.

Recommended language:

```text
context block
context ledger
context window
system context
profile context
tool schema context
summary checkpoint
```

Avoid treating "prompt" as the top-level architecture.

## Core Decisions

1. Append-only context is the primary strategy for model cache hit stability.
2. `ContextLedger` is the source of accumulated thread context facts.
3. `ContextWindowProjection` builds the model-facing window without mutating the ledger.
4. `PromptRegistry` stores versioned context templates and hashes.
5. `AgentProfile` configures behavior through context composition, model preferences, and tool visibility preferences.
6. There is one `ReActRuntime`; profiles do not create separate runtimes.
7. Context compression creates append-only `SummaryCheckpoint` blocks instead of rewriting historical blocks.
8. Tool schemas are projected into context from `VisibleToolMenu`, not from all registered tools.

## context/ Responsibilities

`context/` owns:

- `ContextLedger`
- `ContextBlock`
- append-only context storage interface
- context block ordering
- context block metadata
- `ContextWindowProjection`
- context budget selection
- cache-friendly prefix construction
- summary checkpoint interface
- context block hashing
- projection diagnostics

`context/` does not own:

- template source files
- profile definitions
- tool registration
- tool visibility policy
- model provider protocols
- event persistence
- memory database semantics
- prompt A/B testing

## prompts/ Responsibilities

`prompts/` owns:

- `PromptRegistry`
- versioned built-in context templates
- template ids
- template hashes
- template metadata
- variable binding rules
- template loading from repository files
- basic template validation

`prompts/` does not own:

- full context-window assembly
- runtime state
- agent lifecycle
- model provider calls
- tool execution
- context compression policy

## agent/ Responsibilities

`agent/` owns:

- `AgentProfile`
- built-in profile definitions
- profile metadata
- profile context template references
- profile tool visibility preferences
- profile model preferences
- profile decision contract preferences
- profile budget defaults

`agent/` does not own:

- runtime orchestration
- tool execution
- governance final authority
- model adapter implementation
- context ledger storage
- event persistence

## ContextLedger

`ContextLedger` is append-only.

It records context facts in stable order, such as:

- user messages
- system input events
- model-visible observations
- invalid-decision observations
- tool denial observations
- goal feedback
- summary checkpoints
- user approvals or rejections when relevant

The ledger should not be rewritten to compress context. Compression appends a new summary block.

## ContextBlock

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
```

Suggested block types:

```text
system_context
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

`ContextBlock` is not the same as an event. Events are facts for replay. Context blocks are model-facing material or material that can be projected into the model window.

## Append-Only Cache Strategy

Model cache hit rate is a first-class design concern.

The projection should prefer:

- stable prefix blocks
- deterministic ordering
- stable template rendering
- stable tool schema ordering
- append-only new blocks
- summary checkpoints appended after stable history
- avoiding mode-specific reshuffling

The projection should avoid:

- rewriting old context text
- moving stable blocks between turns
- injecting volatile timestamps into stable prefix blocks
- changing tool order nondeterministically
- rendering unused profile sections

## ContextWindowProjection

`ContextWindowProjection` builds the model-facing `context_window`.

Inputs:

```text
ContextLedger
AgentProfile
PromptRegistry
VisibleToolMenu
memory results
artifact references
model context budget
run state
```

Output:

```text
ContextWindow
```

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
```

Projection should be deterministic for tests.

## Projection Strategy

MVP projection order:

```text
1. stable system context template
2. stable project rules context
3. stable profile context
4. stable decision contract context
5. stable visible tool schema context
6. selected summary checkpoints
7. recent append-only ledger blocks
8. current user/run input
```

This ordering favors cache hits by keeping stable context at the front.

The exact ordering may be tuned, but it must be deterministic and documented.

## SummaryCheckpoint

`SummaryCheckpoint` is an append-only context block that summarizes older context.

Recommended fields:

```text
summary_id
covered_block_ids
covered_sequence_range
summary_text
source
hash
created_at
metadata
```

MVP can define the interface and use deterministic mock summaries in tests.

The summary should not delete covered blocks from the ledger. Projection may choose summary instead of old blocks when building a window.

## PromptRegistry

`PromptRegistry` stores context templates.

Recommended fields per template:

```text
template_id
version
hash
path
description
variables
content
metadata
```

Built-in template groups:

```text
system
profile
decision_contract
compression
subagent
review
goal
tool_result
```

Templates should be easy to version-control as repository files.

## Template Hashing

Every loaded template should have a content hash.

Uses:

- reproducible tests
- cache diagnostics
- event metadata
- profile compatibility checks
- debugging context drift

Changing a template intentionally changes its hash.

## AgentProfile

`AgentProfile` describes how an agent should behave without creating a new runtime.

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
```

The profile is a strategy input for context, governance, model routing, and decision parsing.

## Built-In Profiles

The MVP should include these profiles:

```text
Coding
Plan
Review
Research
```

### Coding

Purpose:

- inspect code
- edit files
- run commands
- verify changes

Default visible tools:

- workspace
- edit
- execution
- control
- artifact

Thread and memory tools may be visible depending on settings.

### Plan

Purpose:

- reason about tasks
- ask clarifying questions
- produce plans/specs
- avoid code modification by default

Default visible tools:

- workspace
- control
- artifact

Edit and execution tools are hidden by default.

### Review

Purpose:

- inspect changes
- identify risks
- suggest fixes

Default visible tools:

- workspace
- control
- artifact

Edit tools are hidden by default unless the user asks to fix issues.

### Research

Purpose:

- inspect repository context
- gather references
- summarize findings

Default visible tools:

- workspace
- memory
- artifact
- control

Network research is deferred unless a future tool is added.

## Profile Versus Governance

Profiles express default preferences.

Governance remains final authority.

Example:

```text
CodingProfile prefers run_command visible.
Governance may still require approval or deny a specific command.
```

## Profile Versus Runtime

All profiles use `ReActRuntime`.

Profiles affect:

- context templates
- visible tool preferences
- model preferences
- decision contract
- budget defaults

Profiles do not affect:

- run state machine definition
- turn state machine definition
- event store semantics
- replay rules

## Subagent Context

Worker threads use `AgentProfile` too.

Subagent-style work is represented as:

```text
session
 -> parent thread
 -> worker thread with profile and scoped context
```

The worker thread receives:

- task-specific user/context block
- selected parent summary
- scoped tool menu
- budget constraints
- merge instructions

It does not create a separate session.

## Goal Context

Goal mode is opt-in.

When goal mode is enabled:

- goal specification becomes context
- goal status can be appended as blocks
- `finish` triggers goal evaluation
- unsatisfied goal feedback is appended as a new context block

When goal mode is not enabled:

- normal `finish` ends the run
- goal governor is not invoked
- goal tools may remain hidden

## Memory Context

Memory results are projected into context as blocks.

MVP memory sources:

- scratchpad
- session summary
- thread summary

Memory search itself belongs to `memory/`. Projection decides whether selected memory results fit into the current context window.

## Tool Schema Context

Visible tool schemas are part of context construction.

Rules:

- include only `VisibleToolMenu`
- order tools deterministically
- include concise descriptions
- include argument schema
- include important policy hints if governance allows
- avoid volatile fields

Hidden registered tools must not appear in the model-visible tool schema context.

## Context Diagnostics

Projection should expose diagnostics:

```text
token_estimate
cache_prefix_hash
included_block_ids
excluded_block_ids
truncation_notes
template_hashes
visible_tool_names
```

These diagnostics support eval and debugging without requiring real model calls.

## Relationship To events/

Context should produce or coordinate:

```text
ContextBlockAppended
ContextWindowProjected
SummaryCheckpointCreated
PromptTemplateLoaded
PromptTemplateHashed
AgentProfileSelected
```

Events are persisted by `events/`.

## Relationship To model/

`model/` receives the projected `ContextWindow`.

`model/` should not build or mutate context.

Context diagnostics may be copied into `ModelRequest.metadata`.

## Relationship To decision/

`AgentProfile` may select a decision contract.

`decision/` consumes the contract. It does not decide which profile is active.

Invalid-decision observations are appended through runtime into `ContextLedger`.

## Relationship To tool_result/

`tool_result/` produces `Observation`.

Runtime appends the observation as a `ContextBlock`.

`context/` decides how that block appears in future windows.

## Relationship To config/

`config/` loads settings that influence:

- default profile
- template paths
- context budgets
- compression thresholds
- cache strategy settings
- visible tool defaults

`context/`, `prompts/`, and `agent/` consume config values but do not own config loading.

## MVP Requirements

The MVP must implement:

- `ContextLedger` interface
- append-only `ContextBlock`
- `ContextWindowProjection`
- deterministic projection order
- stable prefix hash
- `SummaryCheckpoint` interface
- `PromptRegistry`
- built-in template loading
- template version and hash
- `AgentProfile`
- built-in Coding, Plan, Review, Research profiles
- visible-tool schema projection from `VisibleToolMenu`
- projection diagnostics

The MVP may defer:

- model-generated compression
- vector memory injection
- prompt A/B testing
- dynamic prompt marketplace
- automatic profile switching
- complex context ranking
- semantic chunk retrieval
- cross-session long-term memory

## Testing Requirements

Context, prompt, and profile behavior must be testable without real LLMs.

Tests should cover:

- context ledger appends without rewriting old blocks
- projection order is deterministic
- stable prefix hash is unchanged when only recent ledger blocks are appended
- template content hash changes when template content changes
- hidden tools are absent from tool schema context
- different profiles produce different visible tool preferences
- same profile and same ledger produce same context window
- summary checkpoint can replace old blocks in projection without deleting ledger blocks
- goal context is included only when goal mode is enabled
- worker thread context contains scoped parent summary, not full parent thread by default

## Open Questions For Adjacent Modules

These details require later module discussions:

- exact template file format
- exact token estimation method
- exact context budget defaults
- summary checkpoint generation strategy
- whether project rules live as a template, config block, or loaded context block
- how much policy text should appear in visible tool schema context
- exact profile ids and filenames

## Acceptance Criteria

This context/prompts/agent design is accepted when:

- context is the top-level model-input concept
- prompts are versioned context templates, not the whole architecture
- ledger is append-only for cache stability
- projection is deterministic and cache-aware
- profiles configure one `ReActRuntime` rather than creating multiple runtimes
- hidden tools are excluded from model-visible context
- summary compression is append-only
