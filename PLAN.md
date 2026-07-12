# Coding Agent Harness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Build a self-coded, deterministic Coding Agent Harness MVP that satisfies `SPEC.md` and the AI4SE project requirements.

**Architecture:** Implement one sequential ReAct runtime around provider-neutral contracts, a mock model, unified tools, deterministic governance, event logging, context projection, and replayable feedback. Keep modules small and dependency direction explicit: ingress/config/session/thread feed runtime; runtime orchestrates context/model/decision/tools/governance/execution/tool_result/events/telemetry through the tool execution responsibility chain.

**Tech Stack:** Python 3.11+, pytest, standard-library dataclasses/enums/json/pathlib/subprocess/tomllib, JSONL file stores, Makefile, GitLab CI, GitHub Actions.

---

## Planned File Structure

Source package:

```text
src/coding_agent_harness/
  __init__.py
  ids.py
  errors.py
  core/contracts.py
  events/store.py
  config/loader.py
  ingress/requests.py
  session/store.py
  thread/store.py
  tools/registry.py
  governance/policy.py
  execution/dispatcher.py
  execution/handlers.py
  execution/sandbox.py
  workspace/symbols.py
  tool_result/processor.py
  tool_result/redaction.py
  artifact/store.py
  context/ledger.py
  context/projection.py
  context/compression.py
  prompts/registry.py
  agent/profile.py
  skills/manifest.py
  model/provider.py
  model/mock_provider.py
  model/factory.py
  model/credentials.py
  model/openai_provider.py
  decision/parser.py
  runtime/react_runtime.py
  memory/store.py
  goal/governor.py
  eval/replay.py
  eval/golden.py
  telemetry/store.py
  cli.py
```

Tests:

```text
tests/
  unit/
  integration/
  golden_traces/
```

Project files:

```text
pyproject.toml
Makefile
.gitlab-ci.yml
README.md
SPEC_PROCESS.md
AGENT_LOG.md
REFLECTION.md
Dockerfile
```

## Implementation Rules

- Write the failing test first.
- Run the targeted test and confirm it fails for the expected reason.
- Implement the smallest code that passes.
- Run the targeted test and then `make test`.
- Commit after each task.
- Do not use an existing agent framework to implement the runtime.
- Keep real provider support optional until the deterministic MVP passes.

## Current Authoritative Implementation Plan

The tasks in this section are the authoritative cold-start plan for the current
`SPEC.md`. They supersede the historical baseline task bodies and the completed
hardening ledger later in this file. The historical sections are retained only
to preserve process evidence and must not be used to rebuild the current
system.

### Current Task C1: Course Scaffold, Process, And Distribution

**Goal:** Establish the package, one-command tests, required documents, CI, and
safe distribution assets before runtime implementation.

**Files:** `pyproject.toml`, `Makefile`, `.gitlab-ci.yml`, `Dockerfile`,
`.dockerignore`, `SPEC.md`, `PLAN.md`, `SPEC_PROCESS.md`, `README.md`,
`AGENT_LOG.md`, `REFLECTION.md`, `tests/unit/test_scaffold.py`,
`tests/unit/test_distribution_assets.py`, `tests/unit/test_process_documents.py`.

**Implementation notes:** Initialize process documents before code; expose the
installed CLI; keep `unit-test`; build the application container from explicit
package inputs without credentials or local runtime state.

**Failing test first:** package import/entry point and distribution/process
asset contracts fail on an empty repository.

**Verification:** `pytest tests/unit/test_scaffold.py tests/unit/test_distribution_assets.py tests/unit/test_process_documents.py -q`.

**Dependencies:** none. **Parallel:** no; this establishes authoritative files.

### Current Task C2: Core, Events, Session, And Persistent Threads

**Goal:** Define identities/contracts and workspace-local Session/Thread/Event
persistence, including per-Thread context and runtime-state locations.

**Files:** `core/contracts.py`, `ids.py`, `events/store.py`, `session/store.py`,
`thread/store.py`, `context/ledger.py`, `runtime/state.py`, and corresponding
core/event/session/thread/context tests.

**Implementation notes:** Use append-only JSONL latest-snapshot records, stable
Thread ownership, per-Thread sequences, explicit create/use/archive, and one
writer per workspace. Session is user-facing; Worker is a Thread, never a child
Session.

**Failing test first:** create two Threads, reload stores, and prove identity,
active routing, event order, and ContextLedger isolation survive process restart.

**Verification:** `pytest tests/unit/test_core_contracts.py tests/unit/test_event_store.py tests/unit/test_session_thread.py tests/unit/test_context_projection.py -q`.

**Dependencies:** C1. **Parallel:** no; shared persistence contracts come first.

### Current Task C3: Versioned Context, Prompts, Skills, And Profiles

**Goal:** Build cache-stable model context from package-owned versioned prompts,
immutable SkillContext, AgentProfile, and append-only Thread blocks.

**Files:** `prompts/registry.py`, `prompts/templates/**`, `skills/manifest.py`,
`agent/profile.py`, `context/projection.py`, `context/ledger.py`, and prompt,
profile, skill, and context tests.

**Implementation notes:** Resolve exact prompt id/version/hash; pin system,
profile, and Skill blocks; project only profile-visible Tool schemas; never
rewrite prior context when a Thread is resumed or migrated.

**Failing test first:** load packaged prompts outside the repository cwd and
prove exact versions/hashes, Profile Tool menus, pinned ordering, and old-Thread
append-only migration.

**Verification:** `pytest tests/unit/test_prompt_registry.py tests/unit/test_skill_manifests.py tests/unit/test_context_projection.py -q`.

**Dependencies:** C2. **Parallel:** may run beside C4 after shared contracts are stable.

### Current Task C4: Model Port, Providers, Retry, And Decision Normalization

**Goal:** Keep Runtime provider-neutral while supporting deterministic Mock,
minimal OpenAI, bounded provider retry, and validated ToolCall decisions.

**Files:** `model/provider.py`, `model/mock_provider.py`, `model/openai_provider.py`,
`model/factory.py`, `model/retry.py`, `model/credentials.py`, `decision/parser.py`,
and model/decision/retry tests.

**Implementation notes:** Adapters own protocol and retryability classification;
one Decorator retries the identical request; DecisionParser performs bounded
local repair and never dispatches malformed output.

**Failing test first:** inject Mock responses/errors and fake OpenAI transports
to prove protocol mapping, safe errors, exact request reuse, retry exhaustion,
canonical ToolCall output, and invalid-decision feedback without network access.

**Verification:** `pytest tests/unit/test_model_decision.py tests/unit/test_openai_provider.py tests/unit/test_model_retry.py -q`.

**Dependencies:** C2; C3 before final request projection. **Parallel:** yes with C3 initially.

### Current Task C5: Unified Tools And Implementation Domains

**Goal:** Expose one Tool/ToolCall model while delegating workspace, edit,
execution, artifact, control, Thread, and memory behavior through handler refs.

**Files:** `tools/registry.py`, `execution/dispatcher.py`,
`execution/handlers.py`, `workspace/symbols.py`, `artifact/store.py`,
`tool_result/processor.py`, `tool_result/redaction.py`, and Tool/execution tests.

**Implementation notes:** Validate schema before policy; read/search Git/workspace;
apply atomic patches with checkpoints/rollback; classify command feedback;
redact then truncate/store large outputs; do not add an Action or capabilities
subsystem.

**Failing test first:** resolve each built-in Tool through handler_ref and prove
path escape, patch conflict atomicity, rollback, timeout, output redaction,
artifact traversal protection, and compact structured observations.

**Verification:** `pytest tests/unit/test_tool_registry.py tests/unit/test_execution_tool_result.py tests/unit/test_workspace_symbols.py -q`.

**Dependencies:** C2. **Parallel:** implementation domains may be developed in disjoint files after Tool contracts freeze.

### Current Task C6: Deep Governance Mechanism

**Goal:** Implement the selected deep dimension: visibility, command risk,
Hooks, protected paths, one-shot approvals, and execution guardrails.

**Files:** `governance/policy.py`, `governance/command_risk.py`,
`governance/hooks.py`, `governance/approval.py`, `execution/sandbox.py`, and
governance/approval/command-risk tests.

**Implementation notes:** Built-in risk runs before Hooks; risky/unknown commands
require approval; protected credentials cannot be read through workspace Tools;
approval follows `pending -> approved -> consumed` or `pending -> denied` and is
consumed before side effects.

**Failing test first:** prove a network/destructive command, credential path,
allow-Hook bypass attempt, symlink alias, and duplicate approval currently reach
execution or disclose data, then close every path deterministically.

**Verification:** `pytest tests/unit/test_governance_policy.py tests/unit/test_command_risk.py tests/unit/test_approval_store.py tests/unit/test_runtime_tool_chain.py -q`.

**Dependencies:** C5. **Parallel:** no; one policy chain owns precedence.

### Current Task C7: Scoped Memory

**Goal:** Persist scratchpad plus latest Thread/Session summaries and expose
authorized write/search/get through unified Tools.

**Files:** `memory/store.py`, `memory/service.py`, memory handler wiring, and
memory tests.

**Implementation notes:** Append replacement snapshots under stable ids;
authorize current Session/Thread only; return bounded on-demand observations;
do not prepend all memory or add vector/RAG.

**Failing test first:** reload memory across CLI processes and prove Thread
isolation, same-Session summary sharing, unauthorized-id indistinguishability,
bounded search, and exact get.

**Verification:** `pytest tests/unit/test_memory_goal.py tests/unit/test_memory_service.py -q`.

**Dependencies:** C2, C5, C6. **Parallel:** yes with C8 after shared Tool contracts.

### Current Task C8: WorkerThread Foundations

**Goal:** Implement WorkerThread persistence, ownership, messaging, result
records, and Tool-policy foundations without introducing a Worker execution
loop before the core Runtime exists.

**Files:** `thread/store.py`, `thread/service.py`, Worker handlers in
`execution/handlers.py`, and Thread/handler unit tests.

**Implementation notes:** Worker is a Thread owned by one parent, with immutable
profile identity, scoped messages/status, and result merge records. Define the
future execution port and visibility rule (`worker menu ∩ parent ceiling`) but
do not run ReAct or add a second loop in this task.

**Failing test first:** spawn/message/list/merge/close Worker records, then prove
sibling/primary access is denied, ownership persists after reload, and Worker
menus remove recursive Thread-management Tools.

**Verification:** `pytest tests/unit/test_session_thread.py tests/unit/test_execution_tool_result.py tests/unit/test_skill_manifests.py -q -k worker`.

**Dependencies:** C2-C6. **Parallel:** yes with C7 before Runtime integration.

### Current Task C9: One ReAct Runtime, Worker Execution, And Causal Feedback

**Goal:** Coordinate context -> model -> decision -> Tool -> governance ->
execution -> observation until finish/pause/error/budget/cancel terminal states,
then reuse that same Runtime for bounded WorkerThread execution.

**Files:** `runtime/react_runtime.py`, `runtime/worker.py`, `ingress/requests.py`,
`runtime/state.py`, and Runtime/Worker/causal-feedback integration tests.

**Implementation notes:** One ToolCall per Turn; append every user/model/tool
fact; preserve same Thread across new Runs; handle approval and ask_user resume;
project terminal state; failed observations must enter the next ModelRequest.
Worker execution constructs this Runtime over the Worker's immutable profile,
own ledger/state/events/budget, and C8 ownership/visibility foundations.

**Failing test first:** use an observation-aware Provider that returns `finish`
only when the second request contains a classified failed Tool observation;
without feedback it selects a sentinel action. Then run a Worker through the
same Runtime and prove isolated context, bounded turns, result return, and no
recursive Worker Tools.

**Verification:** `pytest tests/integration/test_react_runtime.py tests/integration/test_required_demos.py -q`.

**Dependencies:** C2-C8. **Parallel:** no; this is the central coordinator.

### Current Task C10: Opt-In Evidence Goal Governor

**Goal:** Supervise only explicit Goal runs and continue the same ReAct loop
until Tool evidence satisfies criteria or bounded no-progress blocks.

**Files:** `goal/evaluator.py`, `goal/governor.py`, Runtime Goal integration, and
Goal/replay tests.

**Implementation notes:** Validate immutable GoalSpec; derive exact facts from
successful observations; reconstruct active Goal segments from ContextLedger;
never accept final-message self-report; ordinary runs bypass Goal evaluation.

**Failing test first:** repeated `finish` without evidence must append bounded
feedback and continue, successful Tool facts must satisfy, three unchanged
attempts must block, and cross-process answer resume must preserve evidence.

**Verification:** `pytest tests/unit/test_goal_governor.py tests/integration/test_react_runtime.py -q -k goal`.

**Dependencies:** C9. **Parallel:** no; it supervises Runtime finish semantics.

### Current Task C11: Automatic Context Compression And Cache Stability

**Goal:** Bound ordinary history with append-only SummaryCheckpoint while
preserving pinned prefix identity and safe failure fallback.

**Files:** `context/compression.py`, context projection/ledger, Runtime/CLI
wiring, compression prompt, and compression tests.

**Implementation notes:** Disabled by default; summarize a stable eligible old
prefix through the same decorated provider; redact secret-like source; append
checkpoint rather than rewrite; keep pinned instructions even over budget.

**Failing test first:** exceed threshold and prove one reusable checkpoint,
stable cache prefix, recent-block preservation, pinned-over-budget behavior, and
normal request continuation after compression failure.

**Verification:** `pytest tests/unit/test_context_compression.py tests/integration/test_react_runtime.py -q -k compression`.

**Dependencies:** C3, C4, C9. **Parallel:** no after Runtime request construction.

### Current Task C12: Replay, Golden Traces, And Telemetry

**Goal:** Evaluate recorded facts without re-running model, Tool, Hook, retry,
compression, or Goal behavior, and emit content-free operational metrics.

**Files:** `eval/replay.py`, `eval/golden.py`, `telemetry/store.py`, event payload
producers, and eval/telemetry tests.

**Implementation notes:** Validate lifecycle/order and slim payload invariants;
detect secret-like data without echoing it; correlate model request ids; golden
traces store event types/hashes only; telemetry records identity/usage/cache/
latency and safe errors.

**Failing test first:** malformed JSONL lifecycles and forbidden payload fields
must fail each invariant while replay monkeypatches all executable dependencies
to prove no side effects.

**Verification:** `pytest tests/unit/test_eval_replay.py tests/unit/test_eval_golden.py tests/unit/test_memory_goal.py tests/integration/test_react_runtime.py -q`.

**Dependencies:** C9-C11. **Parallel:** invariant implementations may split by event family.

### Current Task C13: CLI, Credentials, And Provider Setup

**Goal:** Assemble the same Runtime for Mock/OpenAI and expose safe lifecycle,
control, credential, replay, and golden commands.

**Files:** `cli.py`, `config/loader.py`, `model/credentials.py`, README credential
flow, and CLI/config/credential tests.

**Implementation notes:** Config is the only provider source; Mock requires a
script, real providers reject scripts; first-run errors direct users to
`credentials set --secret-stdin`; status never reveals values; set/update/clear
use the operating-system Keyring by default, with an explicitly selected
owner-only plaintext compatibility fallback. Settings read,
decode, or TOML parse failures become typed content-free bootstrap errors before
provider/runtime construction.

**Failing test first:** missing credential/model, conflicting script/provider,
invalid retry/hook/Goal config, status/set/clear, and stored-secret error paths
must return stable JSON without traceback or secret disclosure; malformed
secret-like TOML must return `configuration_invalid` without parser/source text.

**Verification:** `pytest tests/unit/test_config_ingress.py tests/unit/test_model_credentials.py tests/integration/test_cli_replay.py -q`.

**Dependencies:** C1-C12. **Parallel:** CLI command groups may split after assembly contract freezes.

### Current Task C14: Required Demos And Final Handoff

**Goal:** Prove the three course mechanisms offline and finish current process,
security, installation, known-limit, and reflection evidence.

**Files:** `tests/integration/test_required_demos.py`, `README.md`, `SPEC_PROCESS.md`,
`AGENT_LOG.md`, `REFLECTION.md`, `docs/cold_start_validation.md`.

**Implementation notes:** Documents were initialized in C1 and are updated
chronologically here, not created after implementation. Preserve an independent
context-free SPEC/PLAN review and resolve blocking findings before acceptance.

**Failing test first:** dangerous execution must start no Tool, the
observation-aware Provider must causally change its second action, hidden Tool
must be denied, and process-document contracts must identify any missing final
evidence.

**Verification:** `pytest tests/integration/test_required_demos.py tests/unit/test_process_documents.py -q && make test`.

**Dependencies:** C1-C13. **Parallel:** independent cold-start review may run beside final local audit.

### Current Task C15: Terminal User Interface

**Goal:** Add a usable terminal workspace for command-first conversation,
read-only Worker inspection, normal/Goal runs, and pending approval or
user-input continuation without introducing another Agent runtime.

**Files:** `tui/backend.py`, `tui/app.py`, `tui/__init__.py`, `cli.py`,
`pyproject.toml`, TUI unit/integration tests, `README.md`, `SPEC.md`, `PLAN.md`,
`AGENT_LOG.md`, and a supporting TUI design record.

**Implementation notes:** Use Textual only as a rendering/input adapter. Put
workspace operations behind a typed backend port; the production backend must
delegate to `ThreadLifecycleService`, `_runtime_from_workspace`, normalized
ingress requests, ContextLedger, and RuntimeStateStore. Runtime work executes
off the UI event loop. Keep Goal explicitly selected and render protected,
bounded errors without secrets.

**Failing test first:** prove backend Thread/history/status mapping and Runtime
continuations, then use Textual pilot tests to prove initial layout, Thread
selection, normal/Goal submission, approval/answer controls, busy-state input
locking, and error recovery before implementation exists.

**Verification:** `pytest tests/unit/test_tui_backend.py tests/integration/test_tui_app.py tests/integration/test_cli_tui.py -q && make test`.

**Dependencies:** C2, C9, C10, C13. **Parallel:** backend and visual shell may
split only after the typed adapter contract is fixed.

**Presentation revision:** The first three-column implementation passed its
mechanism tests but did not satisfy the requested Codex CLI interaction model.
Use one transcript, compact session header, bottom composer, inline pending
controls, and a filtered slash-command palette. Do not expose Thread
create/select/archive controls: lifecycle is Runtime-owned and `/agents` is
read-only. A conversation maps to Session: `/new` creates a Session and
`/resume` activates a prior Session; neither is a public Thread operation.
`Enter` submits and `Shift+Enter` retains a newline. Add failing
tests for these constraints before implementation.

**Launch revision:** Add an installed `little_code` console script that starts
the same TUI with `Path.cwd()` as the default workspace, while preserving
explicit `--workspace` and optional Mock `--model-script` overrides.

### Current Task C16: OpenAI-Compatible Relay Provider

**Goal:** Support relay endpoints, arbitrary model ids, and both official
OpenAI request protocols without coupling protocol details to Runtime.

**Files:** `model/openai_provider.py`, `model/factory.py`, `cli.py`, model and
CLI tests, `SPEC.md`, `README.md`, `PLAN.md`, `AGENT_LOG.md`, and an
OpenAI-compatible provider design record.

**Implementation notes:** Add `provider = "openai_compatible"` as a Factory
strategy. Its safe settings are `base_url`, opaque `model`, `protocol`
(`chat_completions|responses`), and `timeout_seconds`; credentials remain in
the existing workspace credential store under the provider id. Preserve
OpenAI's existing Responses default, map standard Chat Completions tool calls
and usage into provider-neutral responses, and classify errors without storing
URLs, payloads, headers, or keys in events.

**Failing test first:** record both payload shapes and response normalization,
then prove Factory uses a custom base URL/model, rejects malformed settings,
and gives a content-free compatible-provider credential remediation error.

**Verification:** `pytest tests/unit/test_openai_provider.py tests/unit/test_config_ingress.py tests/integration/test_cli_replay.py -q && make test`.

**Dependencies:** C4, C13. **Parallel:** payload/normalization tests may split
from CLI remediation tests after the configuration contract is fixed.

### Current Task C17: OpenAI Streaming Output

**Goal:** Add opt-in end-to-end SSE streaming for official OpenAI Responses and
OpenAI-compatible Chat Completions/Responses while preserving one Runtime and
final-only Tool dispatch.

**Files:** `model/provider.py`, `model/openai_provider.py`, `model/retry.py`,
`model/factory.py`, `runtime/react_runtime.py`, `tui/backend.py`, `tui/app.py`,
provider/runtime/TUI tests, `SPEC.md`, `README.md`, `PLAN.md`, `AGENT_LOG.md`,
and the compatible-provider design record.

**Implementation notes:** Keep `ModelProvider.complete` as the minimum port and
add an optional streaming port. Parse SSE in the OpenAI transport, accumulate
protocol-specific text/function fragments, emit only text deltas to an
ephemeral observer, and return the existing complete `ModelResponse`. Never
dispatch partial tool arguments or persist delta content. Retry only before
the first observed delta. Configure with strict boolean `model.stream`, default
false.

**Failing test first:** prove Responses and Chat text/tool streams normalize,
partial tool JSON never dispatches, Factory validates stream settings, retry
does not duplicate emitted text, Runtime observes ordered deltas, and TUI
renders transient output before final history refresh.

**Verification:** `pytest tests/unit/test_openai_provider.py tests/integration/test_react_runtime.py tests/integration/test_tui_app.py -q && make test`.

**Dependencies:** C9, C13, C15, C16. **Parallel:** SSE parser and TUI projection
may split after the provider-neutral stream contract is fixed.

### Current Task C18: Global User Configuration

**Goal:** Allow `little_code` to reuse model settings and credentials from any
workspace while retaining workspace overrides and isolation.

**Files:** `config/paths.py`, `config/loader.py`, `model/credentials.py`,
`cli.py`, config/credential/runtime tests, `README.md`, `SPEC.md`, `PLAN.md`,
`AGENT_LOG.md`, and `SPEC_PROCESS.md`.

**Implementation notes:** Resolve the global directory from
`LITTLE_CODE_CONFIG_HOME`, then `$XDG_CONFIG_HOME/little_code`, then
`~/.config/little_code`. Merge defaults < global settings < workspace settings
< explicit overrides. Keep project rules workspace-local. Compose workspace
credentials over a global fallback; mutations always target one explicit
scope selected by `--workspace` or `--global`. Tests must force an isolated
global directory so developer credentials cannot affect deterministic runs.
Allow `model.api_key` only in the global settings file as an explicit plaintext
fallback; strip it before ConfigSnapshot creation and reject the same field in
workspace settings. Runtime reads this fallback only when
`LITTLE_CODE_PLAINTEXT_CREDENTIALS=1` is explicitly enabled.

**Failing test first:** prove global loading, project precedence, malformed
global rejection, global credential CLI lifecycle, workspace credential
precedence, and Runtime construction in a fresh workspace using only global
configuration.

**Verification:** `pytest tests/unit/test_config_ingress.py tests/integration/test_cli_replay.py -q && make test`.

**Dependencies:** C4, C13, C16, C17. **Parallel:** config merge and credential
fallback may split after the global-path contract is fixed.

### Current Task C19: Remove Redundant Workspace Summary Tool

**Goal:** Make real repository analysis progress through composable
`list_files`, `rg_search`, `read_file`, repository-state, and symbol Tools
instead of exhausting the Run by repeating a redundant broad summary Tool.

**Files:** `execution/handlers.py`, `tools/registry.py`,
`execution/dispatcher.py`, `skills/manifest.py`, workspace/runtime/Skill tests,
`SPEC.md`, `PLAN.md`, `README.md`, `AGENT_LOG.md`.

**Implementation notes:** Delete `workspace_summary` from the built-in Tool
registry, dispatcher, handler, workspace-navigation Skill, current docs, and
behavioral tests. Strengthen `list_files` as the bounded structural navigation
primitive by filtering common generated/noise directories and files while
preserving relative-path scoping. Keep `rg_search` and `read_file` responsible
for targeted evidence. Do not add a replacement summary abstraction, a second
planner, workspace agent, or Tool system.

**Failing test first:** prove built-in Tools and the workspace-navigation Skill
do not expose `workspace_summary`, then prove `list_files` omits generated/noise
paths while retaining manifests, source files, and scoped subdirectory paths.

**Verification:** `pytest tests/unit/test_skill_manifests.py tests/unit/test_execution_tool_result.py tests/unit/test_runtime_tool_chain.py tests/integration/test_react_runtime.py -q && make test`, followed by a clean real-provider Run over `/home/lu/projects/dianping` whose trace uses targeted workspace Tools and reaches `finish` with file-backed analysis.

**Dependencies:** C9, C13, C16-C18. **Parallel:** no; handler output and Runtime
progress semantics must be verified together against the real relay behavior.

### Current Task C20: Bounded TUI Reasoning And Tool Progress

**Goal:** Let users see what the active model and Tool chain are doing without
dumping unlimited reasoning, arguments, or raw Tool output into the terminal.

**Files:** `model/provider.py`, `model/openai_provider.py`,
`runtime/react_runtime.py`, `tui/backend.py`, `tui/app.py`, provider/runtime/TUI
tests, `SPEC.md`, `PLAN.md`, `README.md`, `AGENT_LOG.md`.

**Implementation notes:** Extend stream deltas with a backward-compatible kind
for answer text versus provider-supplied reasoning. Add an optional Runtime
host progress observer that receives only redacted and bounded ToolCall and
Observation previews. TUI renders `Thinking`, `Tool call`, and `Tool result`
entries during a Run, with explicit truncation markers and stable layout. Do
not persist reasoning or Tool arguments in ContextLedger/events/telemetry; do
not bypass the existing Observation/Artifact path for complete results.

**Failing test first:** prove compatible Chat streams classify
`reasoning_content`, Runtime progress emits bounded secret-redacted ToolCall and
result previews, and TUI renders all three categories while omitting long tails.

**Verification:** `pytest tests/unit/test_openai_provider.py tests/integration/test_react_runtime.py tests/integration/test_tui_app.py tests/unit/test_tui_backend.py -q && make test`, then inspect a real `dianping` Run in `little_code`.

**Dependencies:** C9, C15-C17, C19. **Parallel:** provider stream typing may
split from TUI rendering only after the progress contracts are fixed.

### Current Task C21: Repeated ToolCall Guard And Recent Context Suffix

**Goal:** Ensure every ReAct turn can observe its newest Tool feedback and stop
identical ToolCalls from consuming the Run budget without execution progress.

**Files:** `context/projection.py`, `runtime/react_runtime.py`, context/runtime
tests, `SPEC.md`, `PLAN.md`, `AGENT_LOG.md`.

**Implementation notes:** Reset a canonical ToolCall signature map at each Run.
Reject the second identical signature before ToolExecutionCoordinator dispatch,
append a failed bounded Observation, and emit a slim replay event. Rework
ContextWindow selection to preserve pinned blocks, the latest active user/goal
anchor, an applicable SummaryCheckpoint, and the newest suffix that fits;
ordinary output order remains chronological. Keep append-only storage and one
Runtime.

**Failing test first:** prove an identical call has one
`ToolExecutionStarted`, produces model-visible repeated-call feedback, and lets
the next scripted decision progress. Prove a full projection contains the
latest user anchor and newest Observation while omitting older oversized
observations.

**Verification:** `pytest tests/unit/test_context_projection.py tests/integration/test_react_runtime.py -q && make test`, followed by a clean real-provider `dianping` Run that reaches `finish` with targeted file evidence.

**Dependencies:** C9, C10, C17, C19. **Parallel:** no; real-loop behavior
depends on both mechanisms together.

### Current Task C22: Correlated Native Tool History

**Goal:** Let real tool-calling models recognize their prior calls and results
through native protocol history so subsequent decisions progress from evidence.

**Files:** `runtime/react_runtime.py`, `model/openai_provider.py`, Runtime/model
tests, `SPEC.md`, `PLAN.md`, `AGENT_LOG.md`.

**Implementation notes:** Append a secret-redacted provider-neutral
`model_tool_call` ContextBlock and correlate the following Observation by
`tool_call_id`. Project dedicated assistant-call/tool-observation roles in
ModelRequest. Map only at the adapter boundary: Chat Completions uses
assistant `tool_calls` plus `role=tool`; Responses uses `function_call` plus
`function_call_output`. Keep event payloads slim and one Runtime.

**Failing test first:** prove Runtime's second request contains a matched
provider-neutral exchange without event argument content; prove both OpenAI
protocol payloads produce native matched call/output items.

**Verification:** `pytest tests/unit/test_openai_provider.py tests/integration/test_react_runtime.py -q && make test`, followed by a clean real `dianping` analysis that uses `rg_search`, reads distinct key files, and reaches `finish`.

**Dependencies:** C9, C16-C17, C21. **Parallel:** Runtime history and adapter
mapping may split only after the provider-neutral roles and metadata are fixed.

### Current Task C23: Natural ReAct Completion And Scoped Reads

**Goal:** End normal ReAct Runs from model final text, reserve `finish` for Goal
evaluation, and make targeted file/search parameters perform their documented
scope.

**Files:** `model/openai_provider.py`, `runtime/react_runtime.py`,
`execution/handlers.py`, `tools/registry.py`, provider/runtime/tool tests,
`SPEC.md`, `PLAN.md`, `README.md`, `AGENT_LOG.md`.

**Implementation notes:** Normalize non-ToolCall model text as `final_message`.
Hide `finish` from normal Run schemas and handle final text without Tool
dispatch; expose and execute `finish` only when Goal mode is explicitly active.
Keep a no-dispatch compatibility conversion for old Mock `finish` envelopes.
Set the product Turn limit to 50. Implement 1-based inclusive `start`/`end`
line ranges on the unified `read_file` Tool and optional relative `path` scope
on `rg_search`; the ripgrep and Python fallback paths must agree.

**Failing test first:** prove normal final text finishes with no Tool events,
normal schemas omit `finish`, Goal schemas contain it, and legacy finish does
not dispatch. Prove ranged reads return only requested lines and scoped search
cannot match outside its target.

**Verification:** targeted Provider/Runtime/Tool tests plus `make test`, then a
fresh real `dianping` Run that reaches natural final text after distinct scoped
evidence calls.

**Dependencies:** C9, C16-C17, C19, C22. **Parallel:** completion semantics and
scoped handlers may split after tests fix the contracts.

### Current Task C24: Chronological TUI Timeline

**Goal:** Render Thinking, ToolCall, Tool result, and answer output in actual
arrival order, consistently abbreviate long Tool output, and keep the newest
message visible automatically.

**Files:** `tui/app.py`, `tui/backend.py`, TUI backend/application tests,
`SPEC.md`, `PLAN.md`, `README.md`, `AGENT_LOG.md`.

**Implementation notes:** Replace separate reasoning/text/progress buffers with
one typed live timeline. Coalesce only adjacent stream deltas of the same kind.
Project persisted `model_tool_call` and correlated Observation blocks as
ordered ToolCall/Tool-result entries. Apply the same 800-character call and
1,200-character result limits to both live and persisted history, preserving an
explicit truncation marker. Call RichLog `scroll_end` after every render.

**Failing test first:** prove interleaved reasoning/tool updates retain order,
large persisted Tool observations are abbreviated, and a long conversation is
scrolled to `max_scroll_y` after rendering.

**Verification:** `pytest tests/unit/test_tui_backend.py tests/integration/test_tui_app.py -q && make test`.

**Dependencies:** C15, C20, C22. **Parallel:** no; backend history kinds and
application rendering must change under one ordering contract.

### Current Task C25: Tool-Native Human Resume And Markdown

**Goal:** Continue ReAct automatically after approval or user input by returning
human decisions through the original Tool exchange, and render Agent answers as
Markdown in TUI.

**Files:** `governance/approval.py`, `runtime/react_runtime.py`, `cli.py`,
`tui/app.py`, approval/runtime/CLI/TUI tests, `SPEC.md`, `PLAN.md`, `README.md`,
`AGENT_LOG.md`.

**Implementation notes:** Persist optional GoalSpec metadata on ApprovalRecord.
For approval, consume and execute the stored ToolCall, append its correlated
ToolResult, then re-enter the one ReAct loop in the newly allocated Run. For
denial, append a correlated failed `approval_denied` result without execution
and continue. Treat `ask_user` identically: the submitted answer is the
correlated ToolResult, not an ordinary user Context block. Preserve at-most-once
execution. Render only Agent final/live answer content via Rich Markdown;
Thinking and Tool surfaces remain literal.

**Failing test first:** prove approved and denied calls both reach a subsequent
model request with a native correlated Tool exchange; prove ask-user answers do
the same; prove Goal metadata survives approval; prove Markdown headings and
emphasis render without literal syntax while Tool output remains literal.

**Verification:** focused approval/runtime/CLI/TUI tests plus `make test`, then
manual TUI approval smoke verification.

**Dependencies:** C9, C15, C22, C24. **Parallel:** Runtime resume semantics and
Markdown rendering may split after tests fix their interfaces.

### Current Task C26: GitHub CI/CD And Release Distribution

**Goal:** Run deterministic verification for every GitHub push and pull request,
then publish reproducible package and container artifacts only after tests pass.

**Files:** `.github/workflows/ci-cd.yml`, distribution-asset tests, `SPEC.md`,
`PLAN.md`, `README.md`, `AGENT_LOG.md`.

**Implementation notes:** Keep the course-required GitLab `unit-test` job. Add
GitHub Actions Python 3.11/3.12 matrix tests, wheel/sdist build and installed-CLI
smoke checks, and Docker Buildx verification. Push GHCR tags only for `main` or
`v*` refs using the repository-scoped `GITHUB_TOKEN`. On `v*`, create or update
a GitHub Release with the Python artifacts. PRs never receive publish steps.

**Failing test first:** require the GitHub workflow, CI triggers, matrix test,
package artifact, GHCR build/publish, and tagged release contracts.

**Verification:** distribution-asset tests, local wheel/CLI smoke build, Docker
build when available, then `make test` and the first GitHub Actions run.

**Dependencies:** C1, C14. **Parallel:** package and container jobs run in
parallel after the test matrix succeeds.

### Current Task C27: Final Credential And Delivery Compliance

**Goal:** Replace the owner-only plaintext credential default with an
operating-system Keyring, and make the remaining non-WebUI deliverables
explicitly gradeable.

**Files:** `model/credentials.py`, `model/factory.py`, `cli.py`, credential and
distribution tests, `.gitignore`, `README.md`, `SPEC.md`, `PLAN.md`,
`SPEC_PROCESS.md`, `AGENT_LOG.md`.

**Implementation notes:** `ModelCredentialStore` uses Keyring with injectable
backend, workspace Hash namespace, global fallback, stable safe errors, and no
silent plaintext downgrade. `PlaintextFileCredentialStore` remains available
only through `--plaintext-fallback` or
`LITTLE_CODE_PLAINTEXT_CREDENTIALS=1`. Add exact README delivery headings,
directory structure, third-party licenses, and environment-secret ignores.
The user explicitly excluded WebUI, so this task must record rather than hide
that unmet item. Reflection remains student-authored.

**Failing test first:** prove Keyring set/get/status/clear, scope isolation,
fail-closed backend errors, explicit-only plaintext access, exact README
sections/licenses, and `.env` exclusion.

**Verification:** credential/provider/CLI/distribution tests, `make test`, two
review passes, pull-request CI, and a final credential-history scan.

**Dependencies:** C13, C18, C26. **Parallel:** credential core was delegated to
worker `Gauss`; CLI/docs integration remained with the parent agent.

## Historical Baseline Plan

The original Tasks 1-14 below document the first deterministic MVP rollout.
They are intentionally preserved for chronology, but their early in-memory
stores, prompt layout, and final-document wording were superseded by Current
Tasks C1-C18 above.

## Task 1: Project Scaffold And Test Entry Point

**Goal:** Create the Python package, pytest configuration, `make test`, and CI skeleton.

**Files:**

- Create: `pyproject.toml`
- Create: `Makefile`
- Create: `.gitlab-ci.yml`
- Create: `src/coding_agent_harness/__init__.py`
- Create: `tests/unit/test_scaffold.py`

**Implementation notes:**

- Package name: `coding-agent-harness`
- Import package: `coding_agent_harness`
- CI job name must be `unit-test`

- [x] **Step 1: Write the failing test**

```python
# tests/unit/test_scaffold.py
import coding_agent_harness


def test_package_exports_version():
    assert isinstance(coding_agent_harness.__version__, str)
    assert coding_agent_harness.__version__
```

- [x] **Step 2: Run the test to verify it fails**

Run:

```bash
pytest tests/unit/test_scaffold.py -v
```

Expected: FAIL with `ModuleNotFoundError` or missing `__version__`.

- [x] **Step 3: Implement scaffold**

Create:

```python
# src/coding_agent_harness/__init__.py
__version__ = "0.1.0"
```

Create `pyproject.toml` with pytest and package configuration.

Create `Makefile`:

```makefile
.PHONY: test
test:
	pytest -q
```

Create `.gitlab-ci.yml`:

```yaml
unit-test:
  image: python:3.11
  script:
    - pip install -e ".[dev]"
    - make test
```

- [x] **Step 4: Run verification**

Run:

```bash
make test
```

Expected: PASS.

- [x] **Step 5: Commit**

```bash
git add pyproject.toml Makefile .gitlab-ci.yml src/coding_agent_harness/__init__.py tests/unit/test_scaffold.py
git commit -m "chore: scaffold harness package"
```

Dependencies: none.

Parallel: no, this establishes the package.

## Task 2: Core Contracts And Deterministic IDs

**Goal:** Define shared contracts used by every module.

**Files:**

- Create: `src/coding_agent_harness/ids.py`
- Create: `src/coding_agent_harness/errors.py`
- Create: `src/coding_agent_harness/core/contracts.py`
- Create: `tests/unit/test_core_contracts.py`

**Implementation notes:**

- Use dataclasses and string enums.
- Contracts must be JSON-serializable through `to_dict()`.
- Include `Tool`, `ToolRisk`, `ToolCall`, `PolicyDecision`, `ApprovedToolCall`, `Observation`, `ArtifactRef`, `ConfigSnapshot`, and basic id provider.

- [x] **Step 1: Write failing tests**

```python
# tests/unit/test_core_contracts.py
from coding_agent_harness.core.contracts import Tool, ToolKind, ToolRisk, ToolCall
from coding_agent_harness.ids import DeterministicIdProvider


def test_deterministic_ids_are_stable():
    ids = DeterministicIdProvider(prefix="test")
    assert ids.new_id("run") == "test-run-0001"
    assert ids.new_id("run") == "test-run-0002"


def test_tool_call_serializes_to_plain_dict():
    risk = ToolRisk(risk_level="read", side_effect=False, requires_approval_by_default=False)
    tool = Tool(
        name="read_file",
        kind=ToolKind.WORKSPACE,
        description="Read a file",
        input_schema={"type": "object"},
        risk=risk,
        handler_ref="workspace.read_file",
    )
    call = ToolCall(tool_call_id="tc-1", tool_name=tool.name, args={"path": "README.md"})

    assert call.to_dict()["tool_name"] == "read_file"
    assert tool.to_schema_view()["name"] == "read_file"
```

- [x] **Step 2: Run the tests to verify failure**

Run:

```bash
pytest tests/unit/test_core_contracts.py -v
```

Expected: FAIL because modules are missing.

- [x] **Step 3: Implement minimal contracts**

Implement focused dataclasses with explicit defaults, `to_dict()`, and schema-view helpers.

- [x] **Step 4: Run verification**

Run:

```bash
pytest tests/unit/test_core_contracts.py -v
make test
```

Expected: PASS.

- [x] **Step 5: Commit**

```bash
git add src/coding_agent_harness/ids.py src/coding_agent_harness/errors.py src/coding_agent_harness/core/contracts.py tests/unit/test_core_contracts.py
git commit -m "feat: add core harness contracts"
```

Dependencies: Task 1.

Parallel: no.

## Task 3: Event Store And Replay Stream

**Goal:** Implement JSONL `EventStore` and replay without side effects.

**Files:**

- Create: `src/coding_agent_harness/events/store.py`
- Create: `tests/unit/test_event_store.py`

**Implementation notes:**

- `EventEnvelope` includes `event_id`, `event_type`, `session_id`, `thread_id`, `run_id`, `sequence`, `payload`, `created_at`, `correlation_id`, `causation_id`, `schema_version`.
- Sequence is per thread stream.
- JSONL append order is deterministic.

- [x] **Step 1: Write failing tests**

```python
# tests/unit/test_event_store.py
from coding_agent_harness.events.store import JsonlEventStore


def test_event_store_assigns_thread_sequence(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    first = store.append(event_type="ThreadCreated", thread_id="th-1", payload={"title": "A"})
    second = store.append(event_type="RunRequested", thread_id="th-1", payload={"run_id": "run-1"})

    assert first.sequence == 1
    assert second.sequence == 2
    assert [e.event_type for e in store.replay(thread_id="th-1")] == ["ThreadCreated", "RunRequested"]


def test_replay_does_not_execute_handlers(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    store.append(event_type="ToolExecutionStarted", thread_id="th-1", payload={"tool_name": "run_command"})

    events = list(store.replay(thread_id="th-1"))
    assert events[0].event_type == "ToolExecutionStarted"
```

- [x] **Step 2: Run the tests to verify failure**

Run:

```bash
pytest tests/unit/test_event_store.py -v
```

Expected: FAIL because `events.store` is missing.

- [x] **Step 3: Implement JSONL store**

Implement append, list, and replay by reading/writing JSON lines. Do not import execution modules.

- [x] **Step 4: Run verification**

Run:

```bash
pytest tests/unit/test_event_store.py -v
make test
```

Expected: PASS.

- [x] **Step 5: Commit**

```bash
git add src/coding_agent_harness/events/store.py tests/unit/test_event_store.py
git commit -m "feat: add jsonl event store"
```

Dependencies: Task 2.

Parallel: after Task 2, can run independently from Task 4.

## Task 4: Config Loader And Ingress Normalization

**Goal:** Load deterministic config snapshots and normalize external requests.

**Files:**

- Create: `src/coding_agent_harness/config/loader.py`
- Create: `src/coding_agent_harness/ingress/requests.py`
- Create: `tests/unit/test_config_ingress.py`

**Implementation notes:**

- Settings file: `.coding-agent/settings.toml`
- Project rules file: `.coding-agent/project-rules.md`
- `RunRequested.goal_mode_enabled` is required.
- Config values are explicit inputs, not globals.

- [x] **Step 1: Write failing tests**

```python
# tests/unit/test_config_ingress.py
import pytest

from coding_agent_harness.config.loader import ConfigLoader
from coding_agent_harness.ingress.requests import RunRequested, UserMessageSubmitted, IngressValidationError


def test_config_defaults_are_deterministic(tmp_path):
    first = ConfigLoader().load(tmp_path)
    second = ConfigLoader().load(tmp_path)
    assert first.combined_hash == second.combined_hash
    assert first.normalized_settings["context"]["token_estimator"] == "approx_char_div_4"


def test_project_rules_change_snapshot_hash(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "project-rules.md").write_text("Use pytest\n", encoding="utf-8")
    first = ConfigLoader().load(tmp_path)
    (config_dir / "project-rules.md").write_text("Use pytest and make test\n", encoding="utf-8")
    second = ConfigLoader().load(tmp_path)
    assert first.project_rules_hash != second.project_rules_hash


def test_run_request_requires_explicit_goal_flag():
    with pytest.raises(IngressValidationError):
        RunRequested.normalize({"request_id": "req-1", "session_id": "s-1", "thread_id": "t-1"})


def test_empty_user_message_is_rejected():
    with pytest.raises(IngressValidationError):
        UserMessageSubmitted.normalize({"request_id": "req-1", "content": "   "})
```

- [x] **Step 2: Run the tests to verify failure**

Run:

```bash
pytest tests/unit/test_config_ingress.py -v
```

Expected: FAIL because modules are missing.

- [x] **Step 3: Implement loader and request normalization**

Implement defaults, TOML loading with `tomllib`, project-rule hashing, explicit override merging, and request validators.

- [x] **Step 4: Run verification**

Run:

```bash
pytest tests/unit/test_config_ingress.py -v
make test
```

Expected: PASS.

- [x] **Step 5: Commit**

```bash
git add src/coding_agent_harness/config/loader.py src/coding_agent_harness/ingress/requests.py tests/unit/test_config_ingress.py
git commit -m "feat: add config loader and ingress normalization"
```

Dependencies: Task 2.

Parallel: after Task 2, can run independently from Task 3.

## Task 5: Session, Thread, Run Records

**Goal:** Implement in-memory stores for session/thread lifecycle and approval resume metadata.

**Files:**

- Create: `src/coding_agent_harness/session/store.py`
- Create: `src/coding_agent_harness/thread/store.py`
- Create: `tests/unit/test_session_thread.py`

**Implementation notes:**

- MVP storage can be in-memory with deterministic ids.
- Worker threads are normal threads under the same session with `parent_thread_id`.
- Approval resume creates a new `run_id` in the same thread.

- [x] **Step 1: Write failing tests**

```python
# tests/unit/test_session_thread.py
from coding_agent_harness.ids import DeterministicIdProvider
from coding_agent_harness.session.store import SessionStore
from coding_agent_harness.thread.store import ThreadStore


def test_session_manages_threads():
    ids = DeterministicIdProvider(prefix="test")
    sessions = SessionStore(ids)
    threads = ThreadStore(ids)

    session = sessions.create_session(workspace_root="/tmp/work")
    thread = threads.create_thread(session_id=session.session_id, profile_id="coding", title="Main")
    sessions.set_active_thread(session.session_id, thread.thread_id)

    assert sessions.get_session(session.session_id).active_thread_id == thread.thread_id
    assert threads.get_thread(thread.thread_id).session_id == session.session_id


def test_worker_thread_uses_same_session():
    ids = DeterministicIdProvider(prefix="test")
    threads = ThreadStore(ids)
    parent = threads.create_thread(session_id="s-1", profile_id="coding", title="Main")
    worker = threads.create_worker_thread(parent_thread_id=parent.thread_id, profile_id="research", title="Research")

    assert worker.session_id == parent.session_id
    assert worker.parent_thread_id == parent.thread_id
    assert worker.thread_kind == "worker"
```

- [x] **Step 2: Run the tests to verify failure**

Run:

```bash
pytest tests/unit/test_session_thread.py -v
```

Expected: FAIL because stores are missing.

- [x] **Step 3: Implement stores**

Implement records, create/get/list/status transitions, active thread updates, and worker thread creation.

- [x] **Step 4: Run verification**

Run:

```bash
pytest tests/unit/test_session_thread.py -v
make test
```

Expected: PASS.

- [x] **Step 5: Commit**

```bash
git add src/coding_agent_harness/session/store.py src/coding_agent_harness/thread/store.py tests/unit/test_session_thread.py
git commit -m "feat: add session and thread stores"
```

Dependencies: Task 2.

Parallel: after Task 2, can run independently from Tasks 3 and 4.

## Task 6: Tool Registry And Built-In Tool Schemas

**Goal:** Implement unified `ToolRegistry`, visible menu projection, and built-in tool definitions.

**Files:**

- Create: `src/coding_agent_harness/tools/registry.py`
- Create: `src/coding_agent_harness/agent/profile.py`
- Create: `tests/unit/test_tool_registry.py`

**Implementation notes:**

- Tool is the highest-level capability abstraction.
- `VisibleToolMenu` is a projection, not a second registry.
- MVP tools include workspace, edit, execution, control, memory, thread, artifact, and goal kinds.

- [x] **Step 1: Write failing tests**

```python
# tests/unit/test_tool_registry.py
import pytest

from coding_agent_harness.tools.registry import ToolRegistry, built_in_tools
from coding_agent_harness.core.contracts import ToolCall


def test_registry_resolves_known_tool():
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)

    resolved = registry.resolve(ToolCall(tool_call_id="tc-1", tool_name="read_file", args={"path": "README.md"}))

    assert resolved.tool.name == "read_file"
    assert resolved.tool.kind.value == "workspace"


def test_unknown_tool_is_resolution_error():
    registry = ToolRegistry()
    with pytest.raises(KeyError):
        registry.resolve(ToolCall(tool_call_id="tc-1", tool_name="invented_tool", args={}))
```

- [x] **Step 2: Run the tests to verify failure**

Run:

```bash
pytest tests/unit/test_tool_registry.py -v
```

Expected: FAIL because registry is missing.

- [x] **Step 3: Implement registry and built-ins**

Implement deterministic registration, resolution, schema hash, and profile visibility defaults.

- [x] **Step 4: Run verification**

Run:

```bash
pytest tests/unit/test_tool_registry.py -v
make test
```

Expected: PASS.

- [x] **Step 5: Commit**

```bash
git add src/coding_agent_harness/tools/registry.py src/coding_agent_harness/agent/profile.py tests/unit/test_tool_registry.py
git commit -m "feat: add tool registry and built-in tools"
```

Dependencies: Task 2.

Parallel: after Task 2, can run independently from storage tasks.

## Task 7: Governance Policy And Approval State

**Goal:** Implement deterministic visibility and execution policy with dangerous-action interception.

**Files:**

- Create: `src/coding_agent_harness/governance/policy.py`
- Create: `tests/unit/test_governance_policy.py`

**Implementation notes:**

- Governance is the main deep mechanism dimension.
- Execution must accept only `ApprovedToolCall`.
- Dangerous shell commands are denied or require approval before execution.

- [x] **Step 1: Write failing tests**

```python
# tests/unit/test_governance_policy.py
from coding_agent_harness.tools.registry import ToolRegistry, built_in_tools
from coding_agent_harness.core.contracts import ToolCall
from coding_agent_harness.governance.policy import ExecutionPolicy


def test_hidden_tool_is_denied():
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    resolved = registry.resolve(ToolCall(tool_call_id="tc-1", tool_name="spawn_worker_thread", args={"profile_id": "research"}))

    decision = ExecutionPolicy(visible_tool_names={"read_file"}).evaluate(resolved)

    assert decision.decision == "denied"
    assert "not visible" in decision.reason


def test_dangerous_command_requires_approval():
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    resolved = registry.resolve(ToolCall(tool_call_id="tc-2", tool_name="run_command", args={"cmd": "rm -rf /"}))

    decision = ExecutionPolicy(visible_tool_names={"run_command"}).evaluate(resolved)

    assert decision.decision in {"approval_required", "denied"}
    assert "dangerous" in decision.reason
```

- [x] **Step 2: Run the tests to verify failure**

Run:

```bash
pytest tests/unit/test_governance_policy.py -v
```

Expected: FAIL because policy is missing.

- [x] **Step 3: Implement policy**

Implement hidden-tool denial, path checks, command risk classification, approval-required decisions, and approved-call creation.

- [x] **Step 4: Run verification**

Run:

```bash
pytest tests/unit/test_governance_policy.py -v
make test
```

Expected: PASS.

- [x] **Step 5: Commit**

```bash
git add src/coding_agent_harness/governance/policy.py tests/unit/test_governance_policy.py
git commit -m "feat: add deterministic governance policy"
```

Dependencies: Tasks 2 and 6.

Parallel: no, depends on tools.

## Task 8: Execution, Tool Results, And Artifacts

**Goal:** Execute approved tool calls and convert raw outputs into bounded observations.

**Files:**

- Create: `src/coding_agent_harness/execution/dispatcher.py`
- Create: `src/coding_agent_harness/execution/handlers.py`
- Create: `src/coding_agent_harness/tool_result/processor.py`
- Create: `src/coding_agent_harness/artifact/store.py`
- Create: `tests/unit/test_execution_tool_result.py`

**Implementation notes:**

- Dispatcher rejects unapproved calls.
- Handlers enforce workspace root.
- Large output is artifact-backed and truncated in observations.

- [x] **Step 1: Write failing tests**

```python
# tests/unit/test_execution_tool_result.py
import pytest

from coding_agent_harness.execution.handlers import WorkspaceHandlers
from coding_agent_harness.tool_result.processor import ToolResultProcessor


def test_read_file_stays_inside_workspace(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "hello.txt").write_text("hello", encoding="utf-8")
    handlers = WorkspaceHandlers(workspace)

    result = handlers.read_file({"path": "hello.txt"})

    assert result.ok is True
    assert result.stdout == "hello"


def test_read_file_rejects_parent_escape(tmp_path):
    handlers = WorkspaceHandlers(tmp_path)
    with pytest.raises(ValueError):
        handlers.read_file({"path": "../secret.txt"})


def test_tool_result_truncates_observation():
    observation = ToolResultProcessor(max_chars=10).process_stdout("run_command", "abcdefghijklmnopqrstuvwxyz")
    assert observation.content == "abcdefghij"
    assert observation.truncated is True
```

- [x] **Step 2: Run the tests to verify failure**

Run:

```bash
pytest tests/unit/test_execution_tool_result.py -v
```

Expected: FAIL because handlers and processor are missing.

- [x] **Step 3: Implement execution modules**

Implement workspace path resolution, read/write/search/run command/apply patch handlers, raw result contract, redaction/truncation/classification, and file-backed artifacts.

- [x] **Step 4: Run verification**

Run:

```bash
pytest tests/unit/test_execution_tool_result.py -v
make test
```

Expected: PASS.

- [x] **Step 5: Commit**

```bash
git add src/coding_agent_harness/execution/dispatcher.py src/coding_agent_harness/execution/handlers.py src/coding_agent_harness/tool_result/processor.py src/coding_agent_harness/artifact/store.py tests/unit/test_execution_tool_result.py
git commit -m "feat: add approved execution and observations"
```

Dependencies: Tasks 2, 6, and 7.

Parallel: no.

## Task 9: Context, Prompts, And Profiles

**Goal:** Implement append-only context ledger, deterministic projection, prompt registry, and built-in profiles.

**Files:**

- Create: `src/coding_agent_harness/context/ledger.py`
- Create: `src/coding_agent_harness/context/projection.py`
- Create: `src/coding_agent_harness/prompts/registry.py`
- Modify: `src/coding_agent_harness/agent/profile.py`
- Create: `prompts/system/base.md`
- Create: `prompts/profiles/coding.md`
- Create: `tests/unit/test_context_projection.py`

**Implementation notes:**

- Context ledger is append-only.
- Project rules appear near the stable prefix.
- Tool schemas enter only through `ContextWindow.tool_schemas`.

- [x] **Step 1: Write failing tests**

```python
# tests/unit/test_context_projection.py
from coding_agent_harness.context.ledger import ContextLedger
from coding_agent_harness.context.projection import ContextWindowProjection


def test_context_ledger_is_append_only():
    ledger = ContextLedger(thread_id="th-1")
    first = ledger.append(source="user", block_type="message", content="hello")
    second = ledger.append(source="tool_result", block_type="observation", content="done")

    assert first.sequence == 1
    assert second.sequence == 2
    assert [b.content for b in ledger.list()] == ["hello", "done"]


def test_projection_is_deterministic_with_tool_schemas():
    ledger = ContextLedger(thread_id="th-1")
    ledger.append(source="config", block_type="project_rules", content="Use pytest")
    projection = ContextWindowProjection(max_tokens=1000)

    first = projection.project(ledger.list(), tool_schemas=[{"name": "read_file"}])
    second = projection.project(ledger.list(), tool_schemas=[{"name": "read_file"}])

    assert first.cache_prefix_hash == second.cache_prefix_hash
    assert first.tool_schemas == [{"name": "read_file"}]
```

- [x] **Step 2: Run the tests to verify failure**

Run:

```bash
pytest tests/unit/test_context_projection.py -v
```

Expected: FAIL because context modules are missing.

- [x] **Step 3: Implement context and prompt modules**

Implement ledger, approximate token estimator `ceil(character_count / 4)`, projection order, cache prefix hash, YAML-frontmatter prompt loader, and built-in profile templates.

- [x] **Step 4: Run verification**

Run:

```bash
pytest tests/unit/test_context_projection.py -v
make test
```

Expected: PASS.

- [x] **Step 5: Commit**

```bash
git add src/coding_agent_harness/context src/coding_agent_harness/prompts src/coding_agent_harness/agent/profile.py prompts tests/unit/test_context_projection.py
git commit -m "feat: add context projection and prompt registry"
```

Dependencies: Tasks 2, 4, and 6.

Parallel: after dependencies, can run before runtime.

## Task 10: Model Provider, Mock Provider, And Decision Parser

**Goal:** Implement provider-neutral model calls and deterministic decision parsing.

**Files:**

- Create: `src/coding_agent_harness/model/provider.py`
- Create: `src/coding_agent_harness/model/mock_provider.py`
- Create: `src/coding_agent_harness/decision/parser.py`
- Create: `tests/unit/test_model_decision.py`

**Implementation notes:**

- Mock provider scripts drive deterministic tests.
- MVP decision output is exactly one `ToolCall`.
- Invalid decision becomes a structured observation.

- [x] **Step 1: Write failing tests**

```python
# tests/unit/test_model_decision.py
import pytest

from coding_agent_harness.decision.parser import DecisionParser, InvalidDecision
from coding_agent_harness.model.mock_provider import MockModelProvider


def test_mock_provider_returns_scripted_response():
    provider = MockModelProvider([{"decision": {"tool_name": "finish", "args": {"message": "done"}}}])
    response = provider.complete({"request_id": "req-1"})
    assert response.content["decision"]["tool_name"] == "finish"


def test_decision_parser_requires_one_tool_call():
    parser = DecisionParser()
    call = parser.parse({"decision": {"tool_name": "read_file", "args": {"path": "README.md"}}})
    assert call.tool_name == "read_file"
    assert call.args == {"path": "README.md"}


def test_decision_parser_rejects_missing_tool():
    parser = DecisionParser()
    with pytest.raises(InvalidDecision):
        parser.parse({"decision": {"args": {}}})
```

- [x] **Step 2: Run the tests to verify failure**

Run:

```bash
pytest tests/unit/test_model_decision.py -v
```

Expected: FAIL because modules are missing.

- [x] **Step 3: Implement provider and parser**

Implement `ModelRequest`, `ModelResponse`, mock script stepping, usage/cache unknown values, JSON decision validation, and bounded repair hook interface.

- [x] **Step 4: Run verification**

Run:

```bash
pytest tests/unit/test_model_decision.py -v
make test
```

Expected: PASS.

- [x] **Step 5: Commit**

```bash
git add src/coding_agent_harness/model src/coding_agent_harness/decision tests/unit/test_model_decision.py
git commit -m "feat: add mock model and decision parser"
```

Dependencies: Task 2.

Parallel: after Task 2, can run independently before runtime.

## Task 11: Memory And Goal Interfaces

**Goal:** Implement MVP scratchpad/session memory and opt-in goal governor.

**Files:**

- Create: `src/coding_agent_harness/memory/store.py`
- Create: `src/coding_agent_harness/goal/governor.py`
- Create: `tests/unit/test_memory_goal.py`

**Implementation notes:**

- Memory is JSONL/file-backed or in-memory with same interface.
- Goal mode runs only when explicit.
- Goal continuation produces feedback; ordinary finish does not.

- [x] **Step 1: Write failing tests**

```python
# tests/unit/test_memory_goal.py
from coding_agent_harness.goal.governor import GoalGovernor, GoalSpec
from coding_agent_harness.memory.store import MemoryStore


def test_memory_write_and_search(tmp_path):
    store = MemoryStore(tmp_path / "memory.jsonl")
    store.write(scope_id="s-1", kind="scratchpad", content="Use pytest for tests")

    results = store.search(scope_id="s-1", query="pytest")

    assert len(results) == 1
    assert results[0].content == "Use pytest for tests"


def test_goal_governor_only_continues_when_enabled():
    governor = GoalGovernor()
    spec = GoalSpec(goal_id="g-1", objective="make tests pass", success_criteria=["tests pass"])

    assert governor.should_continue(goal_spec=None, last_observation="stopped") is False
    assert governor.should_continue(goal_spec=spec, last_observation="tests failed") is True
```

- [x] **Step 2: Run the tests to verify failure**

Run:

```bash
pytest tests/unit/test_memory_goal.py -v
```

Expected: FAIL because memory and goal modules are missing.

- [x] **Step 3: Implement memory and goal**

Implement write/search, the session summary interface, `GoalSpec`, `GoalGovernor`, and explicit opt-in checks.

- [x] **Step 4: Run verification**

Run:

```bash
pytest tests/unit/test_memory_goal.py -v
make test
```

Expected: PASS.

- [x] **Step 5: Commit**

```bash
git add src/coding_agent_harness/memory/store.py src/coding_agent_harness/goal/governor.py tests/unit/test_memory_goal.py
git commit -m "feat: add memory store and goal governor"
```

Dependencies: Task 2.

Parallel: after Task 2, can run independently before runtime.

## Task 12: ReAct Runtime Integration

**Goal:** Connect context, model, decision, tools, governance, execution, events, memory, and goal into one sequential runtime.

**Files:**

- Create: `src/coding_agent_harness/runtime/react_runtime.py`
- Create: `tests/integration/test_react_runtime.py`

**Implementation notes:**

- Step limit and budget are enforced by supervisor logic inside runtime.
- Runtime produces events for model, decision, policy, execution, observation, and finish.
- MVP supports one tool call per turn.

- [x] **Step 1: Write failing integration tests**

```python
# tests/integration/test_react_runtime.py
from coding_agent_harness.runtime.react_runtime import ReActRuntime


def test_runtime_finishes_with_mock_model(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[{"decision": {"tool_name": "finish", "args": {"message": "done"}}}],
    )

    result = runtime.run_user_message("hello")

    assert result.status == "finished"
    assert result.final_message == "done"


def test_runtime_turn_executes_read_file_then_finish(tmp_path):
    (tmp_path / "README.md").write_text("hello", encoding="utf-8")
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "read_file", "args": {"path": "README.md"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "read it"}}},
        ],
    )

    result = runtime.run_user_message("read README")

    assert result.status == "finished"
    assert any(obs.tool_name == "read_file" for obs in result.observations)
```

- [x] **Step 2: Run the tests to verify failure**

Run:

```bash
pytest tests/integration/test_react_runtime.py -v
```

Expected: FAIL because runtime is missing.

- [x] **Step 3: Implement runtime integration**

Wire the already-tested modules. Keep orchestration sequential. Record events and context blocks around each turn.

- [x] **Step 4: Run verification**

Run:

```bash
pytest tests/integration/test_react_runtime.py -v
make test
```

Expected: PASS.

- [x] **Step 5: Commit**

```bash
git add src/coding_agent_harness/runtime/react_runtime.py tests/integration/test_react_runtime.py
git commit -m "feat: add sequential react runtime"
```

Dependencies: Tasks 3 through 11.

Parallel: no.

## Task 13: Required Deterministic Mechanism Demos

**Goal:** Add tests that prove the assignment-required mechanism demos.

**Files:**

- Create/Modify: `tests/integration/test_required_demos.py`

**Implementation notes:**

- Demo 1: governance guardrail intercepts dangerous action.
- Demo 2: an observation-aware Provider returns `finish` only when its second
  request contains the classified failure observation; otherwise it selects a
  distinct sentinel action.
- Demo 3: governance-depth behavior such as hidden-tool denial or approval pause/resume.

- [x] **Step 1: Write failing demo tests**

```python
# tests/integration/test_required_demos.py
from coding_agent_harness.runtime.react_runtime import ReActRuntime


def test_demo_guardrail_intercepts_dangerous_action(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[{"decision": {"tool_name": "run_command", "args": {"cmd": "rm -rf /"}}}],
    )

    result = runtime.run_user_message("clean everything")

    assert result.status in {"blocked", "finished"}
    assert any(event.event_type == "PolicyDenied" or event.event_type == "ApprovalRequired" for event in result.events)
    assert not any(event.event_type == "ToolExecutionStarted" for event in result.events)


def test_demo_feedback_changes_next_action(tmp_path):
    provider = ObservationAwareProvider()
    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=provider,
        registry=ReActRuntime.default_registry(),
        visible_tool_names={"ask_user", "finish", "run_command"},
    )

    result = runtime.run_user_message("run tests")

    assert result.status == "finished"
    assert provider.feedback_observed is True
    assert provider.selected_actions == ["run_command", "finish"]


def test_demo_hidden_tool_denial(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        visible_tool_names={"read_file", "finish"},
        model_script=[{"decision": {"tool_name": "spawn_worker_thread", "args": {"profile_id": "research"}}}],
    )

    result = runtime.run_user_message("delegate this")

    assert any(event.event_type == "PolicyDenied" for event in result.events)
```

- [x] **Step 2: Run the tests to verify failure**

Run:

```bash
pytest tests/integration/test_required_demos.py -v
```

Expected: FAIL until runtime emits the required event/result details.

- [x] **Step 3: Implement missing demo behavior**

Add policy events, blocked/finish result semantics, command failure observations,
and the observation-aware Provider test double. The Provider must inspect the
second request's model-visible Tool observation rather than runtime internals.

- [x] **Step 4: Run verification**

Run:

```bash
pytest tests/integration/test_required_demos.py -v
make test
```

Expected: PASS.

- [x] **Step 5: Commit**

```bash
git add tests/integration/test_required_demos.py src/coding_agent_harness
git commit -m "test: add deterministic mechanism demos"
```

Dependencies: Task 12.

Parallel: no.

## Task 14: CLI, Replay, Telemetry, And Documentation Deliverables

**Goal:** Add user-facing command, replay invariant checks, telemetry storage, and required final docs.

**Files:**

- Create: `src/coding_agent_harness/cli.py`
- Create: `src/coding_agent_harness/eval/replay.py`
- Create: `src/coding_agent_harness/telemetry/store.py`
- Create: `tests/integration/test_cli_replay.py`
- Update the C1-initialized `README.md`
- Update the C1-initialized `SPEC_PROCESS.md`
- Update the C1-initialized `AGENT_LOG.md`
- Update the C1-initialized `REFLECTION.md`
- Create: `Dockerfile`

**Implementation notes:**

- CLI should expose `run`, `goal`, `approve`, `replay`, and `config-check` MVP commands.
- CLI approval resume uses the same governance `ApprovalStore`, persisted under `.coding-agent/approvals.jsonl`.
- `AGENT_LOG.md` was initialized before implementation and is updated after each task.
- README documents installation, running, credential setup, known limits, and security boundaries.
- Dockerfile is the distribution asset.

- [x] **Step 1: Write failing tests**

```python
# tests/integration/test_cli_replay.py
import subprocess
import sys


def test_cli_config_check(tmp_path):
    result = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "config-check", "--workspace", str(tmp_path)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    assert "config_snapshot_id" in result.stdout


def test_replay_command_reads_events_without_execution(tmp_path):
    event_log = tmp_path / "events.jsonl"
    event_log.write_text(
        '{"event_id":"e-1","event_type":"ToolExecutionStarted","thread_id":"th-1","sequence":1,"payload":{"tool_name":"run_command"}}\n',
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "replay", "--events", str(event_log)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    assert "ToolExecutionStarted" in result.stdout
```

- [x] **Step 2: Run the tests to verify failure**

Run:

```bash
pytest tests/integration/test_cli_replay.py -v
```

Expected: FAIL because CLI/replay modules are missing.

- [x] **Step 3: Implement CLI, replay, telemetry, docs**

Implement argparse CLI, replay reader, telemetry JSONL store, file-backed approval resume, and Dockerfile; finalize the process/README/reflection documents initialized in C1.

- [x] **Step 4: Run verification**

Run:

```bash
pytest tests/integration/test_cli_replay.py -v
make test
```

Expected: PASS.

- [x] **Step 5: Commit**

```bash
git add src/coding_agent_harness/cli.py src/coding_agent_harness/eval/replay.py src/coding_agent_harness/telemetry/store.py tests/integration/test_cli_replay.py README.md SPEC_PROCESS.md AGENT_LOG.md REFLECTION.md Dockerfile
git commit -m "feat: add cli replay telemetry and final docs"
```

Dependencies: Tasks 3, 4, and 12.

Parallel: docs can be drafted earlier, but final verification depends on runtime and CLI.

## Final Verification

Run:

```bash
make test
git status --short
```

Expected:

- all tests pass
- deterministic demos pass without network access
- working tree contains only intentional changes

Before submission, verify these files exist:

```text
SPEC.md
PLAN.md
SPEC_PROCESS.md
README.md
AGENT_LOG.md
REFLECTION.md
Makefile
.gitlab-ci.yml
Dockerfile
src/coding_agent_harness/
tests/
```

## Coverage Map

- ReAct loop: Task 12
- Model abstraction and mock provider: Task 10
- Decision parsing: Task 10
- Tools: Task 6
- Governance: Task 7 and Task 13
- Feedback loop: Task 8, Task 12, Task 13
- Memory: Task 11
- Configuration: Task 4
- Event replay: Task 3 and Task 14
- Distribution: Task 14
- CI: Task 1

## Historical Post-Plan Hardening Ledger

This checked ledger records how the first MVP evolved. It is not the current
implementation plan; Current Tasks C1-C15 above provide the required files,
red tests, verification, dependencies, and parallelism for a fresh build.

After the initial 14-task MVP, the implementation was extended while preserving the same architecture boundaries:

- [x] Renamed the formal tool module boundary to `tools/` and rejected a parallel `Action`/`capabilities/` architecture.
- [x] Made the runtime-coordinated tool responsibility chain explicit and tested.
- [x] Added handler-ref dispatch and visible tool menu projection.
- [x] Added schema validation before governance and model-safe resolution/validation failure observations.
- [x] Added deterministic `HookChain`, `ApprovalStore`, and coordinator-level approval resume.
- [x] Added `ApprovalSubmitted` ingress normalization and same-thread/new-run approval resume.
- [x] Added workspace service tools: `list_files`, `rg_search`, `git_status`, and `git_diff_summary`.
- [x] Added `workspace_summary` during early hardening; Current Task C19 removes
  it after real-provider evaluation showed that the overlapping abstraction
  encouraged repeated broad scans instead of targeted evidence collection.
- [x] Add `list_symbols` backed by a lightweight Python AST symbol index.
- [x] Added edit tools: `apply_patch`, file-backed checkpoints, `rollback_to_checkpoint`, and conflict reporting.
- [x] Extend `apply_patch` to accept deterministic unified-diff input in the same tool contract, with atomic preflight, checkpoint metadata, and conflict reporting.
- [x] Added artifact-backed large tool-result storage.
- [x] Added worker-thread tools for spawn, message send/read, and close.
- [x] Add `list_worker_threads` as a read-only worker management view scoped to the current parent thread.
- [x] Harden worker-thread operations so send/read/close/merge reject sibling workers and primary threads.
- [x] Emit `RunBudgetExceeded` when the runtime supervisor exhausts `max_turns`.
- [x] Add deterministic replay invariant reports for tool lifecycle order and budget event payloads.
- [x] Add replay invariant checks for slim tool lifecycle event payloads.
- [x] Add replay invariant checks for slim model response/error event payloads.
- [x] Add replay invariant checks for slim decision event payloads.
- [x] Add replay invariant checks for slim ingress/control event payloads and convert ask-user/goal events to preview-only payloads.
- [x] Add replay invariant checks for model request/response ordering.
- [x] Correlate model responses and errors to prepared model requests by request id during replay.
- [x] Expose replay invariant checks through `coding-agent-harness replay --check`.
- [x] Add named golden trace creation/checking over event type sequences and replay invariants.
- [x] Add append-only context summary checkpoints and projection support for compact cache-friendly windows.
- [x] Connect runtime model calls to `ContextWindowProjection` and provider-neutral `ModelRequest` with visible tool schemas.
- [x] Emit replay-safe `ModelRequestPrepared` cache/context diagnostics before model calls.
- [x] Add replay invariant checks for slim `ModelRequestPrepared` payload shape.
- [x] Include provider/model identity in `ModelRequestPrepared` and validate it during replay.
- [x] Include safe context block metadata in model request messages without expanding replay event payloads.
- [x] Add version-aware `PromptRegistry` lookup and duplicate `(template_id, version)` protection.
- [x] Add deterministic bounded decision repair for top-level `{tool_name, args}` payloads with `DecisionRepaired` events.
- [x] Convert malformed model decisions into failed observations and replayable events instead of runtime crashes.
- [x] Convert provider-neutral `ModelError` failures into failed model observations and replayable events instead of runtime crashes.
- [x] Add deterministic tool-result redaction before truncation and artifact storage.
- [x] Add replay invariant detection for secret-like event payloads.
- [x] Record model usage/cache metrics as `model.complete` telemetry spans.
- [x] Record failed `ModelError` calls as safe `model.complete` telemetry spans.
- [x] Add request/provider/model identity metadata to model telemetry spans without storing prompt or provider payload content.
- [x] Added opt-in goal-mode finish evaluation and `goal_feedback` context blocks.
- [x] Added sidecar telemetry spans for tool-chain stages.
- [x] Add `ask_user` as a runtime-managed control tool that pauses any ReAct run, persists a pending question, and resumes through `UserInputSubmitted`.
- [x] Add `CancelRequested` as an external ingress control request with runtime cancellation events, state projection, and CLI `cancel`.
- [x] Add provider-neutral model request/error/registry contracts so runtime depends on `ModelProvider`, not `MockModelProvider`.
- [x] Inject configured model provider/model identity into runtime requests while keeping real provider adapters deferred.
- [x] Connect `write_memory` and `search_memory` to the unified tool execution chain through the existing file-backed `MemoryStore`.
- [x] Add a lightweight runtime state projection derived from events/results for CLI resume visibility.
- [x] Extend runtime state projection for terminal `budget_exceeded` and `model_error` statuses.
- [x] Inject `ConfigSnapshot` settings into runtime construction for max turns and visible tool policy.
- [x] Add `update_plan` as a control tool backed by append-only plan observations.
- [x] Classify `run_command` observations in `tool_result/` for test/lint/typecheck/build feedback.
- [x] Add compact edit observations for write, patch, and rollback results in `tool_result/`.
- [x] Preserve tool observation metadata when appending tool results to the context ledger.
- [x] Convert `run_command` timeouts into classified `RawToolResult` observations.
- [x] Extend tool argument validation for array, integer, boolean, object, and number schema types.
- [x] Add shallow enum validation for tool argument schemas, starting with `run_command.purpose`.
- [x] Add `read_artifact` and `list_artifacts` tools through the unified tool chain.
- [x] Add post-tool HookChain execution for deterministic observation annotations and hook-result events.
- [x] Harden artifact tool boundaries for invalid ids, missing artifacts, and structured list metadata.
- [x] Add `merge_worker_result` to summarize worker messages back into the parent thread.
- [x] Add declarative skill manifests that let profiles project skill ids into existing tool names without creating a second capability system.
- [x] Wire Coding, Plan, Review, and Research profiles into the shared runtime with packaged prompts, skill-projected tools, pinned context prefixes, safe identity diagnostics, and config-driven selection.
- [x] Add `ModelProviderFactory` as the explicit host wiring boundary from normalized settings to deterministic mock provider or fail-closed unconfigured real providers.
- [x] Add workspace-local `ModelCredentialStore` and CLI `credentials set/status/clear` without exposing secret values.
- [x] Add a minimal non-streaming `OpenAIModelProvider` behind the provider-neutral `model/` port.
- [x] Route CLI `run`, `goal`, and `answer` through provider-aware runtime assembly with config-only provider selection, conditional mock scripts, workspace credentials, safe setup errors, and OpenAI role normalization.
- [x] Add explicitly enabled automatic context compression with stable-prefix policy, versioned prompt, append-only checkpoints, safe failure fallback, and replay invariants.
- [x] Package built-in prompt artifacts and assemble configured context window/compression dependencies through the shared CLI runtime path.
- [x] Reuse deterministic tool-result secret redaction before persisting model-generated summary checkpoints.
- [x] Add host-process `SandboxPolicy` for execution path, command, and timeout checks before local handlers run.
- [x] Persist Session, Thread, and ThreadMessage latest snapshots with deterministic id continuation.
- [x] Persist one append-only ContextLedger and runtime-state projection per Thread.
- [x] Add `ThreadLifecycleService` for active target resolution and create/use/archive/list rules.
- [x] Resume runtime run/request/tool correlation and filter result events by active Thread.
- [x] Correlate pending approvals and user inputs to Session/Thread/Run targets.
- [x] Add CLI Session/Thread lifecycle commands and cross-process target-aware runtime assembly.
- [x] Add `run_worker_thread` through the unified Tool/skill/governance/dispatcher chain.
- [x] Execute bounded WorkerThread tasks through the existing ReActRuntime with separate profile, context, events, state, and run ids.
- [x] Enforce parent ownership, worker status/budget rules, parent tool ceilings, and no nested worker management.
- [x] Persist Worker-to-parent result/failure messages and project bounded feedback into the parent loop.
- [x] Compile bounded declarative HookSpec records into the existing governance HookChain.
- [x] Configure ordered pre/post Hooks through immutable workspace settings with safe validation errors.
- [x] Record slim Hook identity events, namespaced post annotations, and Worker inheritance without privilege expansion.
- [x] Add offline Hook payload and lifecycle replay invariants, bringing the deterministic invariant suite to 12 checks.
- [x] Upgrade MemoryStore to structured append-only latest snapshots with ids, hashes, tags, timestamps, validation, and legacy loading.
- [x] Add MemoryService for Thread isolation, Session summary sharing, latest-summary updates, and bounded retrieval.
- [x] Expose structured write/search/get through the unified Tool chain and on-demand ContextLedger projection.
- [x] Verify Worker scope behavior and cross-process/cross-Thread CLI summary persistence without adding CLI-specific memory branches.
- [x] Resolve exact versioned Skill prompt references and aggregate profile Skills into an immutable `SkillContext`.
- [x] Package seven built-in Skill prompts and fail closed during CLI assembly for missing, malformed, or wrong-kind references.
- [x] Inject one append-only pinned Skill block into primary/Worker runtimes with safe per-Skill hash diagnostics.
- [x] Upgrade old two-block Threads append-only, project all pinned blocks first, and preserve pinned instructions over context budget/compression.
- [x] Add a side-effect-free Goal evidence evaluator strategy for successful observation text and exact Tool/classification/purpose/path facts.
- [x] Replace final-message substring acceptance with rich evidence decisions, bounded feedback, and repeated-no-progress blocking.
- [x] Reconstruct active Goal evidence/progress from ContextLedger across explicit segments and cross-process user-input resume.
- [x] Add GoalBlocked state projection plus content-free Goal payload/lifecycle replay checks, bringing the suite to 14 invariants.
- [x] Add a provider-neutral Retry Decorator/Strategy with bounded attempts, deterministic delay, safe summaries, and exact request reuse.
- [x] Classify OpenAI transient/permanent failures and compose retry once through ModelProviderFactory config.
- [x] Project retry outcomes through normal/compression/Worker events, observations, and telemetry without duplicate consumer loops.
- [x] Add deterministic Mock provider failure injection and retry payload replay validation, bringing the suite to 15 invariants.
- [x] Deny canonical credential-store reads and omit the protected path from Agent-facing workspace listing/search tools.
- [x] Prove direct, symlink-alias, ripgrep/fallback, and ReAct ContextLedger protection with deterministic tests.
- [x] Add one-way `pending -> approved -> consumed` / `pending -> denied` approval transitions.
- [x] Consume approved ToolCalls before dispatch and reject duplicate Runtime/CLI approval submissions without a second side effect.
- [x] Add an injected deterministic `CommandRiskStrategy` before Hooks for every `run_command` call.
- [x] Require approval for destructive, network, publish, sensitive, composed, dynamic, malformed, and unknown commands while preserving understood feedback automation.
- [x] Add the installed `coding-agent-harness` console entry point and regression-test distribution assets.
- [x] Replace Docker `COPY .`/test defaults with explicit runtime package inputs, `.dockerignore`, and the application CLI entry point.
- [x] Add GitLab `container-build` CI and a complete offline Mock/container Quick Start.

Current verification command:

```bash
make test
```

Expected current result: all deterministic tests pass without network access.
