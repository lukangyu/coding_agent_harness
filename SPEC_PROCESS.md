# SPEC Process

Status: final handoff record

Date started: 2026-07-10

## Purpose

This file records how the Coding Agent Harness spec was developed, reviewed, and refined.

It complements:

- `SPEC.md`
- `PLAN.md`
- `docs/assignment_requirements.md`
- `docs/superpowers/specs/`

## Important Brainstorming Questions

The design process centered on these questions:

1. Should the system use multiple runtimes for Plan/Review/Coding modes, or one runtime with different injected context, tools, prompts, and policies?
2. Should `Tool` and `Action` be separate top-level abstractions, or should `Tool` be the unified capability model?
3. Should subagents use parent/child sessions, or should they be worker threads under the same user session?
4. Should goal mode be always active, or explicit opt-in only?
5. How should context be structured to maximize cache hits?
6. Where should permission handling live?
7. Should project rules belong to prompts or config?
8. Which mechanism-heavy dimension should be implemented deeply enough for deterministic evaluation?

## Key Design Iterations

### Iteration 1: From Generic Agent To Coding Agent Harness

The project began as a broad coding-agent architecture discussion.

The design narrowed to a self-coded harness kernel that owns:

- ReAct loop
- context construction
- model abstraction
- decision parsing
- tool dispatch
- governance
- feedback loop
- memory
- event replay

This matched the AI4SE project A requirement that the harness mechanisms be implemented as code.

### Iteration 2: From DDD-Heavy Architecture To Lightweight Modular Boundaries

The design considered a DDD-style structure, but this looked too heavy for a course harness and harder to explain.

The accepted structure uses clear module boundaries without a full DDD layering framework:

```text
ingress/config/session/thread/runtime/events/agent/prompts/context/model/decision/tools/governance/execution/tool_result/artifact/workspace/edit/memory/goal/eval/telemetry
```

This keeps software-engineering patterns visible without turning the MVP into an enterprise architecture exercise.

### Iteration 3: From Mode-Specific Runtime To One ReActRuntime

An earlier idea treated modes as runtime variants.

The accepted design is:

```text
one ReActRuntime
profiles inject context, tools, prompts, schemas, and policies
```

This preserves cache stability and prevents mode switches from fragmenting runtime behavior.

### Iteration 4: From Action/Tool Split To Unified Tool Model

The design originally considered `Action` and `Tool` as parallel concepts.

The accepted decision:

```text
Tool = agent-callable capability
ToolCall = one runtime invocation
Action is not a top-level core abstraction
```

This keeps governance, event logging, test mocking, and tool visibility on one unified path.

### Iteration 5: From Parent/Child Sessions To Session-Managed Threads

The user corrected the parent-child session idea.

The accepted hierarchy:

```text
Session -> Thread -> Run -> Turn -> Event
```

Subagents are worker threads under the same session, not child sessions.

### Iteration 6: From Prompt-Centric Design To Context-Centric Design

The user corrected the naming and responsibility boundary:

```text
context is the model-input concept
prompts are versioned context templates
```

This led to `ContextLedger`, `ContextWindowProjection`, prompt template hashing, and stable cache-prefix design.

### Iteration 7: From More Module Design To Readiness Review

After detailed module and contract docs were created, the project paused to ask whether the docs were sufficient or redundant.

The readiness review concluded:

- module design is sufficient
- detailed docs should be retained as supporting records
- top-level `SPEC.md` and `PLAN.md` were the real implementation blockers

## AI Suggestions Accepted

Accepted suggestions:

- use one ReAct runtime instead of mode-specific runtimes
- make `Tool` the highest-level capability abstraction
- represent subagents as worker threads
- keep goal mode explicit opt-in
- use append-only context ledger for cache-friendly context
- keep config values as explicit module inputs, not hidden globals
- make governance the deep mechanism dimension
- use JSONL event store and replay invariants
- start with mock provider before real providers
- defer Docker sandbox, vector/RAG, remote MCP, Web UI, and plugin marketplace

## AI Suggestions Rejected Or Corrected

Rejected or corrected suggestions:

- overusing DDD as a heavy architecture label
- treating goal mode as the only major mode
- limiting `ask_user` to only one mode
- designing modes as separate runtimes
- using parent/child sessions for subagents
- calling the model-input layer `prompt` instead of `context`
- splitting `Action` and `Tool` as equal top-level abstractions
- exposing too many tools to the model by default

## How The Spec Changed After Review

Review changes made on 2026-07-10:

- added `ingress/config` contracts
- resolved settings path and project rules path:

```text
.coding-agent/settings.toml
.coding-agent/project-rules.md
```

- clarified that project rules are not a settings override layer
- added documentation readiness review
- created top-level `SPEC.md`
- created top-level `PLAN.md`

## Cold-Start Validation Result

Final handoff validation used only:

- `SPEC.md`
- `PLAN.md`
- `docs/assignment_requirements.md`

Validation questions and results:

1. Can they identify the harness architecture? Yes: `Session -> Thread -> Run -> Turn -> Event` with one `ReActRuntime`.
2. Can they identify the required mechanisms? Yes: decision, tools, memory, governance, feedback, configuration, replay, telemetry.
3. Can they run the planned one-command test entry point? Yes: `make test`.
4. Can they explain why the project is self-coded and not delegated to an agent framework? Yes: the runtime loop, tool dispatch, governance, memory, approval, replay, and telemetry are implemented in this repository.
5. Can they identify the deterministic required demos? Yes: `tests/integration/test_required_demos.py`.
6. Can they follow `PLAN.md` task-by-task without reading the long design archive? Yes: the task plan plus post-plan hardening checklist covers the implemented MVP.

Latest validation command:

```bash
make test
```

Latest observed result:

```text
548 passed
```

## Running Decisions Log

| Date | Decision | Status |
| --- | --- | --- |
| 2026-07-10 | Use one `ReActRuntime`; modes are profiles/configuration. | accepted |
| 2026-07-10 | Use `Tool` as unified capability abstraction. | accepted |
| 2026-07-10 | Use worker threads for subagent behavior. | accepted |
| 2026-07-10 | Goal mode is explicit opt-in. | accepted |
| 2026-07-10 | Use append-only context ledger and summary checkpoints. | accepted |
| 2026-07-10 | Choose governance as main deep mechanism dimension. | accepted |
| 2026-07-10 | Defer real providers until deterministic MVP is passing. | accepted |
