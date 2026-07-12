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

The original early handoff checklist below was later superseded by a formal
independent cold-start review. Context-free reviewer
`019f504e-f26f-71f0-8a63-6ddd2bea8c36` used only:

- `SPEC.md`
- `PLAN.md`
- `docs/assignment_requirements.md`

The initial independent verdict was `BLOCKED` because the historical PLAN no
longer reproduced the expanded SPEC, the feedback demo used a fixed response,
and first-run credential guidance was incomplete. Those findings and the
repository response are preserved in `docs/cold_start_validation.md`. A first
re-review found and triggered correction of the C8/C9 Worker-vs-core-Runtime
dependency order. The final same-scope verdict was `PASS`, with the explicit
limitation that implementation claims still depend on tests and release
evidence rather than the document review alone.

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
619 passed
```

The pre-TUI course-ready baseline was `556 passed`; subsequent tests cover the
TUI backend, Session switching, manual context compression, Textual
interactions, CLI entry point, provider compatibility, bounded rendering, and
narrow/short terminal behavior.

## Final Requirement Evidence

| Course requirement | Authoritative evidence | Status |
| --- | --- | --- |
| Self-coded Harness kernel | `src/coding_agent_harness/runtime/react_runtime.py` plus provider/decision/Tool/governance/memory modules; no AgentExecutor/AutoGen/CrewAI/LlamaIndex runner dependency | verified |
| Six minimum dimensions | SPEC functional/domain sections and deterministic decision, Tool, memory, governance, feedback, and config tests | verified |
| Deep mechanism | Governance includes visibility, command-risk Strategy, declarative Hooks, protected paths, one-shot approval state machine, sandbox checks, and replay-safe events | verified |
| Dangerous-call demo | `test_demo_guardrail_intercepts_dangerous_action` proves no `ToolExecutionStarted` | verified |
| Causal feedback demo | `ObservationAwareProvider` selects `finish` only after the second request contains classified failure feedback | verified |
| Third deep-mechanism demo | `test_demo_hidden_tool_denial` proves visibility policy interception | verified |
| Mock/offline core tests | `make test` runs without provider credentials or model network calls; latest count is recorded in `AGENT_LOG.md` and CI | verified |
| SPEC required sections | `SPEC.md` sections 1-14 include architecture, data, security, observability, mechanisms, acceptance, and risks | verified |
| Executable PLAN | Current Tasks C1-C27 contain goal, files, notes, red test, verification, dependencies, and parallelism; independent final verdict PASS covers the course baseline | verified |
| Process evidence | Structured `AGENT_LOG.md` and cold-start review exist, but historical implementation used no GitHub PRs and limited implementation subagents; C27 has branch/worker and two-stage PASS review evidence, with PR and PR CI pending at this checkpoint | partial |
| Credentials | OS Keyring default, stdin set, value-free status, update, clear, stable backend failure, protected reads, explicit plaintext fallback, and secret-suppression tests | verified |
| CI | `.gitlab-ci.yml` contains required `unit-test`; GitHub Actions tests, packages, and builds/publishes the container | verified |
| Distribution | wheel/console Quick Start passed in an isolated venv; Docker assets are regression-tested and CI builds the image | verified with local Docker registry limitation documented |
| Required documents | SPEC, PLAN, SPEC_PROCESS, README, AGENT_LOG, assignment summary, Docker/CI/package assets are substantive; `REFLECTION.md` remains an English placeholder pending the student's Chinese 1500-2500 character report | partial |
| WebUI and public deployment URL | User explicitly excluded WebUI from C27; TUI and GHCR image are not substitutes for a deployed Web application | unmet |

Local Docker build reached base-image metadata resolution but Docker Hub reset
the connection. This does not weaken the independently verified wheel
distribution path; `container-build` remains the networked image-build gate.

## TUI Extension Evidence

The TUI extension was specified and planned before implementation in
`docs/superpowers/specs/2026-07-11-coding-agent-harness-tui-design.md` and
Current Task C15. Review fixed the adapter boundary: Textual owns rendering and
input only, while the production backend delegates to existing Thread,
Context, Runtime, Goal, approval, and user-input mechanisms.

TDD first reproduced missing `coding_agent_harness.tui` collection errors.
Implementation then added:

- a typed `TuiBackend` port and workspace-backed adapter
- Session new/resume and read-only Worker inspection without public Thread controls
- persisted Context and Runtime-state projection
- normal Run, explicit Goal, approval, answer, and cancel ingress
- a non-blocking Textual application with narrow and short terminal layouts
- stable error-code handling and bounded history presentation
- `coding-agent-harness tui --workspace` packaging and documentation

Textual pilot tests verify layout and interactions at 120x36, 80x30, and
80x24. Rich SVG renders were inspected directly in a browser; this found and
fixed wrapped Thread action buttons, hidden narrow-screen approval controls,
and a Composer that initially crowded Thread rows out of a 24-line terminal.
An isolated Wheel installation resolved Textual, exposed `tui --help`, and
started the installed TUI in a pseudo-terminal. A follow-up presentation review
replaced the three-column dashboard with a Codex CLI-style single transcript,
compact status header, bottom composer, Session resume picker, and local slash
commands. The installed `little_code` entry point was then verified from an
arbitrary temporary directory with that directory selected as the workspace.
Final TUI revision suite: 576 passed.

## OpenAI-Compatible Relay Evidence

Current Task C16 and
`docs/superpowers/specs/2026-07-11-coding-agent-harness-openai-compatible-relay-design.md`
define the relay boundary before implementation. The existing
`OpenAIModelProvider` now selects a protocol strategy while Runtime remains
provider-neutral.

Deterministic evidence covers:

- custom `base_url` and opaque model aliases
- standard `/chat/completions` messages, function Tools, tool calls, text
  responses, usage, and cache fields
- compatible `/responses` endpoints
- compatible-provider credential setup/status through the existing store
- rejection of malformed URLs, embedded credentials/query data, unknown
  protocols, empty model ids, and invalid timeouts before transport calls
- one local HTTP relay integration test that runs the complete Runtime, sends a
  custom model and visible Tool schemas, and receives a terminal response

No real relay credentials or external network are required by the suite.
Latest `make test`: 619 passed.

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
| 2026-07-11 | Implement Textual TUI as an ingress/application adapter over the existing single Runtime. | accepted |
| 2026-07-11 | Add one OpenAI-compatible provider strategy with configurable Chat Completions/Responses protocol. | accepted |
| 2026-07-11 | Map user conversations to Sessions; keep Thread lifecycle internal and expose Workers read-only. | accepted |
| 2026-07-11 | Add opt-in SSE streaming for OpenAI Responses and compatible Chat/Responses with final-only Tool dispatch. | accepted |
| 2026-07-11 | Add global user config and credential fallback with workspace override precedence. | accepted |
| 2026-07-12 | Replace default plaintext credentials with OS Keyring; retain plaintext only by explicit opt-in. | accepted |
| 2026-07-12 | Do not implement WebUI in the final remediation despite the delivery requirement. | user decision; requirement remains unmet |
| 2026-07-12 | Keep `REFLECTION.md` for student authorship rather than AI ghostwriting. | required by academic rules |
