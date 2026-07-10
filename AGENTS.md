# Agent Instructions

This repository is the AI4SE final project for building a self-coded **Coding Agent Harness**.

Read this file before making changes. Also read `docs/assignment_requirements.md` for the full assignment baseline.

## Project Boundary

The delivered product must be this repository's own harness kernel.

Do not implement the project by delegating its runtime behavior to an existing agent framework or host-agent feature. Development assistants may help write code, but the delivered harness must not rely on:

- LangChain `AgentExecutor`
- AutoGen
- CrewAI
- LlamaIndex agent runners
- a coding-agent SDK runner
- host-agent skill, hook, memory, governance, or agent-loop features as the implementation

Low-level libraries are allowed when they are not replacing the harness loop itself.

## Required Engineering Discipline

Follow the course workflow:

1. Finish and review `SPEC.md`.
2. Finish and review `PLAN.md`.
3. Only then start implementation.
4. Use TDD for implementation tasks: write the failing test first, confirm failure, implement the smallest change, then refactor.
5. Keep `PLAN.md` and `AGENT_LOG.md` updated during implementation.

Do not write implementation code before `SPEC.md` and `PLAN.md` are accepted.

## Core Mechanism Rule

Mechanisms must be implemented as deterministic code, not merely as prompt instructions.

Every core mechanism should be testable with a mock or stub LLM and without network access.

Required mock-LLM-testable mechanisms include:

- main ReAct loop
- model abstraction
- decision parsing and validation
- tool dispatch
- governance guardrails
- feedback loop
- memory read/write behavior
- finish/stop behavior

If a mechanism stops working when the real LLM is removed, it probably does not count as a harness implementation.

## Architectural Direction

The current design target is:

```text
Session-managed, Thread-based, Event-sourced ReAct Coding Agent Runtime
```

Use these concepts consistently:

- `Session`: user-facing workspace conversation.
- `Thread`: agent work trajectory, user-manageable and reusable.
- `Run`: one start/resume execution of a thread.
- `Turn`: one ReAct cycle.
- `Event`: smallest recorded fact.
- `AgentProfile`: prompt/tool/skill/schema/hook/policy injection; not a separate runtime.
- `ContextLedger`: append-only runtime context ledger.
- `ContextWindow`: projection sent to the model.
- `Goal`: optional opt-in supervision mode, not the default for every run.
- `WorkerThread`: implementation of subagent-style work.

The runtime should have one core ReAct loop. Plan, Review, Research, Coding, and Plan-and-Execute behavior should be expressed through `AgentProfile`, tools, prompts, schemas, and policy presets.

## Important Module Boundaries

Preserve these boundaries when adding files:

- `runtime/`: ReAct runtime, turn coordinator, supervisor, event bus.
- `session/`: user session state and approval state.
- `thread/`: thread lifecycle, routing, worker threads, merge/reuse policy.
- `events/`: event envelope, event types, JSONL event store.
- `agent/`: agent profiles and profile registry.
- `prompts/`: prompt templates, versions, hashes, rendering.
- `context/`: append-only context ledger, blocks, projection, checkpoints, cache policy.
- `model/`: model provider abstraction, protocol adapters, routing, streaming, usage metrics.
- `decision/`: parse, validate, repair, and normalize model decisions into `ToolCall` objects.
- `tools/`: unified `Tool` abstraction, `ToolRegistry`, tool schemas, built-in tools, and skill/tool metadata.
- `governance/`: visibility policy, execution policy, approvals, hook trust, guardrails.
- `execution/`: approved command execution, sandbox, processes, checkpoints.
- `tool_result/`: redact, classify, truncate, summarize, and project raw tool output.
- `artifact/`: durable large outputs such as diffs, patches, logs, plans, reports.
- `workspace/`: read/index/query codebase state, git, search, diagnostics.
- `edit/`: patch application, conflict detection, formatting, rollback.
- `memory/`: scratchpad, summaries, persistent memory interface.
- `goal/`: opt-in goal specs, evaluation, and continuation feedback.
- `eval/`: replay evaluation, invariants, deterministic mechanism demos.
- `telemetry/`: traces, metrics, token/cost/cache usage.
- `config/`: project rules, settings, profile defaults, permission defaults, model config.
- `ingress/`: user input, goal input, approval input, external triggers.

`Tool` is the highest-level abstraction for anything an agent can call. `ToolCall` is one concrete runtime invocation. `ToolKind` distinguishes workspace, edit, execution, control, memory, thread, artifact, and goal tools.

Do not introduce a separate top-level `Action` or `capabilities/` system. If the code uses the word `Action`, it must only mean a light runtime object produced while parsing or coordinating a `ToolCall`, not a module or architecture boundary.

## Coding Agent Harness Requirements

The SPEC must define these mechanism classes:

- tools
- objective feedback signals
- dangerous tool calls and guardrails
- memory needs

All six harness dimensions need at least a runnable minimum:

- decision
- tools
- memory
- governance
- feedback
- configuration

One mechanism-heavy dimension should be implemented deeply as the main contribution. Prefer governance, feedback, or extension because they are easiest to verify deterministically.

## Testing And Demonstrations

The repository must provide a one-command test entry point, such as:

```text
make test
```

Required deterministic mechanism demonstrations:

1. A governance guardrail intercepts a dangerous tool call.
2. An injected failure enters the feedback loop and changes the agent's next tool call.
3. One deterministic behavior from the chosen main contribution dimension.

These demos must run under mock/stub LLMs and must not require network access.

## Security And Credentials

Never commit real credentials.

Do not hardcode API keys, write them to logs, or store them in shell history. If real model providers are supported, implement or document secure credential storage and a safe first-run setup flow.

At minimum, the design must include:

- credential threat model
- credential setup
- update and clear flows
- status check without revealing secret values
- `.env` fallback only with explicit plaintext-risk documentation

## CI And Distribution

The assignment requires CI with a `.gitlab-ci.yml` job named `unit-test`.

The project must document and support at least one distribution path:

- container image
- native binary
- package manager release

README must include installation, running, credential setup, known limits, and security boundaries.

## Documentation Deliverables

The final project must include:

- `SPEC.md`
- `PLAN.md`
- `SPEC_PROCESS.md`
- `README.md`
- `AGENT_LOG.md`
- `REFLECTION.md`
- source code
- mock-LLM tests
- mechanism demo
- CI config
- distribution assets

Keep `docs/assignment_requirements.md` as the canonical assignment summary.
