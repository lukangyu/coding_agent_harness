# Coding Agent Harness Context And Prompt Contracts Design

Date: 2026-07-10

Status: draft for user review

Related documents:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-context-prompts-agent-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-core-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tool-policy-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-event-payload-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-ingress-config-design.md`

## Purpose

This document specifies the first design pass for the detailed contracts of `context/`, `prompts/`, and `agent/`.

The key design aim is:

```text
stable context prefix + append-only ledger + deterministic projection = better cache reuse
```

`prompt` remains a repository artifact and template concept. The model-input architecture is `context`.

## Core Decisions

1. `ContextLedger` is append-only.
2. `ContextWindowProjection` is deterministic for the same inputs.
3. `ContextWindow.tool_schemas` is the only authoritative model-visible tool schema source in `ModelRequest`.
4. Prompt templates use Markdown with frontmatter metadata in the MVP.
5. Project rules are loaded by `config/` and projected by `context/` as stable context blocks.
6. Token estimation uses a deterministic approximate estimator in the MVP.
7. Summary compression appends `SummaryCheckpoint` blocks and never rewrites ledger history.
8. Cache diagnostics are first-class projection outputs.

## ContextLedger Contract

`ContextLedger` stores append-only `ContextBlock` records for one thread.

Required behavior:

```text
append(block) -> ContextBlock
list(thread_id, after_sequence=None, limit=None) -> list[ContextBlock]
get(block_id) -> ContextBlock | not_found
latest_sequence(thread_id) -> int
```

Rules:

- append assigns or verifies monotonic sequence
- existing blocks are immutable
- compression appends summary blocks instead of editing old blocks
- ledger reads are deterministic
- ledger does not decide projection

## ContextBlock Contract

Core fields are defined in the core contracts document.

Additional rules:

- `content` must be bounded or reference-backed
- `hash` is computed from normalized content and metadata that affects projection
- `visibility` controls whether a block may enter model context
- `source` identifies where the block came from
- `sequence` is per thread

## ContextBlock Visibility

Suggested values:

```text
model_visible
internal_only
summary_source
artifact_reference_only
redacted
```

Only `model_visible`, safe summaries, and artifact references selected by projection may enter `ContextWindow.blocks`.

## ContextBlock Source

Suggested source values:

```text
system
config
profile
user
tool_result
governance
goal
memory
summary
artifact
```

Source is useful for diagnostics and projection rules.

## PromptTemplate Contract

Prompt templates are versioned context templates.

MVP file format:

```text
Markdown with YAML frontmatter
```

Example shape:

```text
---
template_id: builtin.system.base
version: 1
kind: system
variables: []
---
You are a coding agent harness...
```

Recommended fields:

```text
template_id
version
kind
description
variables
content
path
hash
metadata
schema_version
```

Templates are repository artifacts. They are not the whole context.

## PromptRegistry Contract

`PromptRegistry` loads and indexes templates.

Required behavior:

```text
load(path_or_package) -> PromptRegistry
get(template_id, version=None) -> PromptTemplate
list(kind=None) -> list[PromptTemplate]
render(template_id, variables) -> RenderedTemplate
hash(template_id, version=None) -> hash
```

Rules:

- template ids are stable
- template hashes change when content changes
- rendering is deterministic
- missing variables fail validation
- templates do not access runtime state directly

## RenderedTemplate Contract

Recommended fields:

```text
template_id
version
rendered_content
template_hash
variables_hash
rendered_hash
metadata
```

Rendered templates may become `ContextBlock` values through context assembly.

## Template Groups

MVP groups:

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

Recommended repository layout:

```text
prompts/
  system/
  profiles/
  decision_contracts/
  compression/
  subagent/
  goal/
```

Exact paths can be overridden by config.

## Project Rules Contract

Project rules are loaded by `config/`, not `prompts/`.

Recommended file:

```text
.coding-agent/project-rules.md
```

Context projection treats project rules as a stable context block:

```text
block_type=project_rules
source=config
visibility=model_visible
```

Project rules should appear near the stable prefix of the context window.

## AgentProfile Contract

`AgentProfile` configures context and preferences without creating a separate runtime.

Additional contract rules:

- profile ids are lowercase stable ids
- profile references template ids rather than embedding template content
- profile tool visibility is preference only
- governance computes final `VisibleToolMenu`
- profile may select a decision contract

MVP profile ids:

```text
coding
plan
review
research
```

## ContextAssemblyInput

Projection input should be explicit.

Recommended fields:

```text
session_id
thread_id
run_id
turn_id
profile
context_ledger
prompt_registry
visible_tool_menu
memory_results
artifact_refs
config_snapshot
goal_state
budget
```

This makes context construction testable without a real model.

## ContextWindowProjection Contract

Required behavior:

```text
project(input) -> ContextWindow
```

Projection must:

- use deterministic ordering
- keep stable blocks before volatile recent blocks
- include only visible tool schemas
- respect context budget
- produce diagnostics
- avoid mutating `ContextLedger`

## Projection Order Contract

MVP order:

```text
1. stable system context
2. stable project rules context
3. stable profile context
4. stable decision contract context
5. stable visible tool schema context
6. selected summary checkpoints
7. selected memory context
8. recent append-only ledger blocks
9. current user/run input
```

The stable prefix should avoid volatile timestamps, random ids, and nondeterministic ordering.

## Tool Schema Context Contract

`ContextWindow.tool_schemas` is built from `VisibleToolMenu.visible_tools`.

Rules:

- include only visible tools
- order by deterministic tool name order
- include `ToolSchemaView`, not internal `Tool`
- include safe policy hints only
- compute `tool_schema_hash`

Hidden registered tools must not appear in `ContextWindow.tool_schemas`.

## ContextWindow Contract

Core fields are defined in the core contracts document.

Additional rules:

- `blocks` are ordered exactly as sent to the model
- `tool_schemas` are structured, not duplicated as ad hoc text
- `cache_prefix_hash` covers the stable prefix
- `truncation_notes` must explain omitted or summarized content
- `summary_checkpoint_refs` identify summaries used instead of older blocks

## Cache Prefix Hash

`cache_prefix_hash` should be deterministic.

Inputs should include:

- rendered system context hash
- project rules hash
- profile template hash
- decision contract hash
- tool schema hash
- stable projection strategy id

Inputs should not include:

- wall-clock timestamps
- random ids
- recent volatile observations
- current turn user message

This lets cache diagnostics explain why a prefix changed.

## Token Estimation Contract

The MVP should use deterministic approximate token estimation.

Recommended default:

```text
ceil(character_count / 4)
```

The estimator should be replaceable later.

Token estimate fields should be explicit estimates, not provider billing truth.

## Budget Contract

Recommended config fields:

```text
max_context_tokens
max_observation_tokens
max_tool_schema_tokens
summary_trigger_tokens
reserve_output_tokens
```

Projection should leave output reserve when possible.

If budget is exceeded, projection should prefer:

```text
stable prefix
summary checkpoints
recent relevant blocks
current user/run input
```

## SummaryCheckpoint Contract

`SummaryCheckpoint` is represented as a `ContextBlock` plus summary metadata.

Recommended fields:

```text
summary_id
block_id
covered_block_ids
covered_sequence_range
summary_text
summary_hash
source
created_at
metadata
schema_version
```

MVP generation strategy:

```text
interface plus deterministic mock summaries in tests
```

Model-generated summaries are deferred.

## Memory Context Contract

Memory results enter projection as candidate context blocks.

Rules:

- memory search belongs to `memory/`
- context decides inclusion
- memory blocks are bounded
- memory source and scope are visible in metadata
- memory must not override recent user input

## Artifact Reference Context Contract

Artifacts enter context by reference.

Recommended artifact context content:

```text
artifact_id
kind
summary
media_type
size_bytes
hash
```

Projection should not inline large artifact content.

## Goal Context Contract

Goal context is included only when goal mode is active.

Included blocks may include:

- goal objective
- success criteria
- latest goal feedback
- clarification request

Normal runs should not include goal governor context unless the user explicitly starts a goal flow.

## Projection Diagnostics

Projection should output:

```text
window_id
included_block_ids
excluded_block_ids
template_hashes
project_rules_hash
tool_schema_hash
cache_prefix_hash
token_estimate
budget
truncation_notes
summary_checkpoint_refs
visible_tool_names
```

Diagnostics may be recorded in `ContextWindowProjected` event payload.

## Events Required By This Contract

The following events should be emitted or coordinated:

```text
PromptTemplateLoaded
PromptTemplateHashed
AgentProfileActivated
ContextBlockAppended
SummaryCheckpointCreated
ContextWindowProjected
```

Large rendered content should be referenced or hashed rather than embedded in events.

## Relationship To ModelRequest

`ModelRequest` carries:

```text
context_window
```

It should not carry a second independent copy of visible tool schemas.

`ContextWindow.tool_schemas` is authoritative.

## MVP Requirements

The MVP must implement contracts for:

- `ContextLedger`
- `ContextBlock` visibility/source values
- `PromptTemplate`
- `PromptRegistry`
- `RenderedTemplate`
- `AgentProfile`
- `ContextAssemblyInput`
- `ContextWindowProjection`
- `ContextWindow`
- `SummaryCheckpoint`
- projection diagnostics
- deterministic token estimator
- deterministic cache prefix hash

The MVP may defer:

- provider-specific tokenizers
- model-generated summaries
- semantic context ranking
- vector memory injection
- prompt A/B testing
- automatic profile switching
- dynamic template marketplace

## Testing Requirements

Context and prompt contract tests should cover:

- template frontmatter parses deterministically
- template hash changes when content changes
- missing template variable fails validation
- project rules become stable context block
- ledger append does not rewrite existing blocks
- projection order is deterministic
- hidden tools are absent from `ContextWindow.tool_schemas`
- `ModelRequest` uses `ContextWindow.tool_schemas` as the only tool schema source
- stable prefix hash does not change when only recent observations are appended
- stable prefix hash changes when system/profile/project/tool schema changes
- summary checkpoint can replace older blocks in projection without deleting them
- goal blocks appear only in goal mode

## Open Questions For Implementation Planning

These details can be finalized during implementation planning:

- exact frontmatter parser
- exact token estimator function
- exact default context budgets
- exact prompt template filenames
- exact project rules max size
- exact summary checkpoint trigger
- exact context block storage file layout

## Acceptance Criteria

This context/prompt contracts design is accepted when:

- context remains the top-level model input concept
- prompt templates are versioned repository artifacts
- project rules are loaded by config and projected by context
- `ContextLedger` is append-only
- projection is deterministic and cache-aware
- visible tool schemas have one authoritative source
- summary compression is append-only
