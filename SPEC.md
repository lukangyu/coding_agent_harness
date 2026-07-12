# Coding Agent Harness SPEC

Status: implemented MVP baseline

Date: 2026-07-10

## 1. Problem Statement

This project builds a self-coded **Coding Agent Harness** for the AI4SE final project.

The harness turns a single-step LLM decision capability into a reliable software-engineering agent by owning the runtime loop and mechanisms around the model:

```text
Agent = LLM + Harness
```

The delivered project must implement its own deterministic harness kernel. It must not delegate the agent loop, tool dispatch, memory, governance, hook, or skill behavior to LangChain AgentExecutor, AutoGen, CrewAI, LlamaIndex agent runners, coding-agent SDK runners, or host-agent features.

## 2. Target Users

Primary users:

- students and evaluators who need to inspect a deterministic coding-agent harness
- developers who want a small local coding agent runtime with mock-LLM tests
- researchers who want replayable traces for agent-loop behavior

Secondary users:

- future maintainers who need clear module boundaries
- plugin/tool authors who need stable tool contracts
- security reviewers who need deterministic guardrail behavior

## 3. INVEST User Stories

1. As a course evaluator, I want to run one command that executes deterministic mock-LLM tests, so that I can verify the harness without network access.
2. As a developer, I want the agent to read files, search the workspace, apply patches, and run commands through one tool abstraction, so that tool governance and tracing are consistent.
3. As a security reviewer, I want dangerous commands and writes to be intercepted by deterministic policy code, so that safety does not depend on prompt instructions.
4. As a user, I want goal mode to start only when I explicitly request it, so that ordinary runs do not unexpectedly continue after a normal stop.
5. As a maintainer, I want each run to record events and telemetry, so that failures can be replayed and diagnosed.
6. As a developer, I want context construction to be append-only and cache-friendly, so that repeated turns can preserve a stable model-input prefix.
7. As a tester, I want to inject mock model decisions and command failures, so that feedback behavior can be verified deterministically.
8. As a user, I want approvals to pause risky work and resume in the same thread, so that human-in-the-loop control is explicit and auditable.

## 4. Functional Specification By Module

The architecture is:

```text
Session-managed, Thread-based, Event-sourced ReAct Coding Agent Runtime
```

Core hierarchy:

```text
Session -> Thread -> Run -> Turn -> Event
```

### ingress/

Normalizes external input into typed requests:

- `UserMessageSubmitted`
- `RunRequested`
- `GoalSubmitted`
- `ApprovalSubmitted`
- `UserInputSubmitted`
- `CancelRequested`

Ingress calls session/thread targeting ports. It does not store session or thread state.
`CancelRequested` is an external user/system control request, not a tool and not an agent-callable capability.

### tui/

Provides an optional terminal application adapter over the existing ingress,
Thread lifecycle, Runtime assembly, and persistent projections. The TUI is not
a second Agent runtime and must not implement decision, Tool, governance,
memory, Goal, or replay semantics itself.

The runnable minimum includes:

- `coding-agent-harness tui --workspace PATH`
- `little_code` using the current directory as its default workspace
- a conversation view projected from the active primary Thread's ContextLedger
- read-only WorkerThread inspection without user Thread lifecycle controls
- normal Run and explicit Goal submission modes
- non-blocking Runtime execution so the terminal remains responsive
- pending approval approve/deny controls
- pending `ask_user` answer submission
- provider, model, Profile, and Runtime status visibility
- a conversation-first single-column layout without persistent management sidebars
- local `/help`, `/agents`, `/skills`, `/resume`, `/compact`, `/new`, and
  `/mode` commands with a filtered palette
- `/new` creates a user-visible Session and `/resume` switches Sessions through
  a title/status picker while keeping Primary Thread ids and Workers hidden
- `/compact` manually invokes Runtime context compression and records the same
  request/completion/failure events and SummaryCheckpoint as automatic compression
- `Enter` submission and `Shift+Enter` multiline input
- bounded error presentation without traceback or secret values

The TUI must use the same workspace-local stores and Runtime composition path
as the CLI. Thread creation, reuse, worker coordination, and closure remain
Runtime or lifecycle-service decisions. Submitting a message constructs or
resumes the same `ReActRuntime`; approval and answer controls use the existing
normalized ingress objects and one-shot state machines.

TUI rendering is an application concern. Tests may use an in-memory backend or
Textual pilot, but core Agent behavior must remain testable without importing
or launching the TUI.

### config/

Loads deterministic settings and project rules:

- `$XDG_CONFIG_HOME/little_code/settings.toml` or
  `~/.config/little_code/settings.toml`
- `.coding-agent/settings.toml`
- `.coding-agent/project-rules.md`
- built-in defaults
- explicit overrides

Precedence is built-in defaults, global settings, workspace settings, then
explicit overrides. `LITTLE_CODE_CONFIG_HOME` may replace the global directory
for isolated tests or managed installations. Project rules remain
workspace-local and are never loaded globally.

Real-provider credentials use the same scope model. Workspace credentials are
checked first, then the global credential store. Set/status/clear operations
must explicitly select `--workspace PATH` or `--global`; secrets are never
copied between scopes automatically.

As an explicit plaintext fallback, the user-level `settings.toml` may contain
`model.api_key`. ConfigLoader must remove this field before normalized settings,
hashes, Runtime options, events, or telemetry are constructed. Workspace
`settings.toml` must reject `model.api_key` to reduce accidental Git commits.
The default credential path is the operating-system Keyring. The global-file
fallback is documented as plaintext, is lower assurance, and is read only when
`LITTLE_CODE_PLAINTEXT_CREDENTIALS=1` is explicitly enabled.

Each run uses an immutable `ConfigSnapshot`.
Runtime construction receives settings explicitly from this snapshot. MVP settings include `agent.profile`, `runtime.max_turns`, `tools.visible`, model provider metadata, `context.max_tokens`, and disabled-by-default `context.compression` policy defaults; config must not be read as hidden global state inside the run loop. CLI run paths resolve the profile, exact system/profile/Skill prompts, skill-projected tool menu, model identity, and context options before runtime construction. When compression is enabled, CLI assembly constructs `CompressionPolicy` and `ModelContextCompressor` over the selected provider and exact configured prompt version before the run starts.

Settings file read, UTF-8 decode, and TOML parse failures become typed
`ConfigLoadError(code="configuration_invalid")`. CLI returns stable JSON with
exit code 2 and no provider id, traceback, parser detail, source content, or
local path because provider configuration was not safely available.

### session/ and thread/

`Session` is the user-facing container. `Thread` is the agent work trajectory.

Required behavior:

- create, resume, archive sessions and threads
- track active thread
- represent worker threads for subagent-style work
- preserve approval resume in the same thread with a new `run_id`
- preserve user-input resume in the same thread with a new `run_id`
- persist Session and Thread latest snapshots in workspace-local JSONL stores
- persist one append-only `ContextLedger` and derived runtime-state projection per Thread
- keep `ThreadRecord.profile_id` immutable across workspace configuration changes
- route pending approvals and user inputs by their persisted Session/Thread/Run identity

The CLI exposes explicit `session status` and `thread list/create/use/archive` lifecycle operations. A run without `--thread-id` reuses the active non-archived primary Thread or creates one. An archived Thread is resumed only through explicit `thread use`; it is never silently selected by a normal run. The MVP assumes one writer per workspace and does not provide cross-file transactions or file locking.

### runtime/

Owns the ReAct loop:

```text
assemble context -> call model -> parse decision -> resolve tool -> govern -> execute -> observe -> continue or finish
```

MVP runtime is a sequential `TurnCoordinator`, not a distributed actor system.

Runtime also writes a lightweight per-Thread state projection under `.coding-agent/runtime-state/<thread_id>.json`. The projection is derived from events and run results; it is not a second source of truth. It stores only the current resumable state: status, last event sequence, pending approval id, pending question id, and final message. Terminal projection statuses include `finished`, `cancelled`, `budget_exceeded`, and `model_error`.

The product default is `runtime.max_turns = 50`, which leaves enough steps for
multi-file repository analysis while retaining a hard Supervisor bound; tests
and constrained workspaces may configure a smaller value. When the limit is
exhausted, runtime emits `RunBudgetExceeded` before returning
`budget_exceeded` so replay and eval can distinguish a supervisor stop from an
unclassified failure.

When runtime receives `CancelRequested` for the active thread, it emits `CancelRequested` and `RunCancelled`, returns `cancelled`, and updates the derived state projection to `cancelled`. Mismatched thread ids emit `CancelRejected` and do not cancel the active thread.

Before each model call, runtime projects the append-only ledger into a `ContextWindow`, includes only visible tool schemas, and sends a provider-neutral `ModelRequest` containing configured provider/model/profile identity, context messages, tool schemas, cache prefix hash, estimated tokens, template hashes, and projection diagnostics. The default context budget is 200,000 estimated tokens and may be explicitly reduced for constrained providers or deterministic tests. Exact system, profile, and aggregate Skill context are pinned and project to `system`, `developer`, and `developer` roles; ordinary harness context remains `context`. Every pinned block is retained even when its total exceeds `context.max_tokens`; the budget truncates ordinary history rather than silently dropping governing instructions. Each context message includes stable block metadata plus an explicit safe subset of structured block metadata. Runtime emits a replay-safe `ModelRequestPrepared` event with identity, cache, template-hash, and count fields; it must not include message content, per-message metadata, or full tool schemas.

Every completed model-selected Tool exchange is represented in ContextLedger as
a provider-neutral `model_tool_call` block followed by its correlated
Observation carrying the same `tool_call_id`. This applies to successful,
failed, validation, repeated-call, and finish feedback that may precede another
turn. Model-generated argument JSON is secret-redacted before persistence;
events keep only slim Tool identity fields. The Chat Completions adapter maps
the pair to `assistant.tool_calls` and `role=tool`; the Responses adapter maps
it to `function_call` and `function_call_output`. Runtime never constructs
provider-specific history objects.

When explicitly enabled, runtime evaluates `CompressionPolicy` before the normal turn request. At the 80 percent trigger it asks `ModelContextCompressor` to summarize a stable old prefix with the versioned compression prompt, deterministically redacts secret-like summary output through the shared `tool_result/` redactor, appends the result as a `summary_checkpoint`, and re-projects the window. Pinned system/profile/Skill blocks are never summary sources and remain byte-identical before every checkpoint. The newest user/recent blocks remain unmodified. Compression failures emit safe events and telemetry, skip identical failed coverage, and continue the normal ReAct turn.

When runtime appends tool observations to the context ledger, it preserves observation metadata, success state, truncation state, and artifact reference summaries in the context block metadata.

### events/

Provides `EventEnvelope`, JSONL event storage, and replay stream support.

Replay must never execute tools or side effects.

### agent/

Defines `AgentProfile` and built-in profiles:

- Coding
- Plan
- Review
- Research

Profiles configure context, prompts, decision contracts, tool visibility preferences, and policy presets. Profiles do not create separate runtimes. `AgentProfileRegistry` resolves the configured built-in profile and fails closed for unknown ids.

Profiles declare default skill ids. Skill ids are resolved through `skills/` into existing tool names and one versioned `SkillContext`; the resolved tools still flow through `ToolRegistry`, governance, execution, events, and replay. `tools.visible="all"` means the profile menu, while an explicit list can only narrow that menu. Coding exposes edit/execution/worker tools; Plan and Review do not; Research adds scratchpad memory but not edit/execution.

### skills/

Defines declarative `SkillManifest` values and a deterministic `SkillRegistry`.

Skill manifests group existing tools and reference exact versioned operating instructions. They are not a second callable capability model:

```text
AgentProfile -> skill ids -> SkillRegistry -> tool names -> ToolRegistry/governance
                                     -> SkillContext -> ContextLedger
```

`PromptRegistry.resolve_ref` resolves `<template-id>@<version>` exactly. `SkillRegistry.build_context` preserves Profile declaration order, requires `kind=skill`, and aggregates selected instructions into one immutable bundle with per-Skill and aggregate SHA-256 hashes. Built-in Skills include workspace navigation, code editing, command execution, conversation control, scratchpad memory, worker threads, and artifact access. Every built-in manifest has a package-owned version-1 Skill prompt; a deliberately Tool-only external manifest may omit one.

Primary and Worker Threads receive profile-appropriate Skill context through the same ReActRuntime. Skill instructions cannot expand visible Tools: Worker visibility remains the Worker Profile menu intersected with the parent ceiling, with Thread-management Tools removed.

Dynamic plugin loading, remote MCP skill discovery, and skill sandboxing are deferred.

### prompts/

Stores versioned context templates, including:

- system prompts
- profile prompts
- skill prompts
- decision contracts
- compression prompts
- subagent prompts
- goal prompts

Prompt templates are package-owned artifacts with version and hash metadata, included in the Python distribution rather than resolved from the current working directory.
`PromptRegistry` supports built-in loading, external-directory loading, multiple versions per template id, exact version/reference lookup, latest-version lookup, deterministic listing, and duplicate `(template_id, version)` rejection.

### context/

Builds model input from an append-only `ContextLedger`.

Required behavior:

- append `ContextBlock`
- project deterministic `ContextWindow`
- include visible tool schemas only through `ContextWindow.tool_schemas`
- project all pinned system/profile/Skill blocks before ordinary history
- append `summary_checkpoint` blocks instead of rewriting history
- deterministically select stable old prefixes through `CompressionPolicy`
- generate validated summaries through provider-neutral `ModelContextCompressor`
- emit cache diagnostics

Projection places every pinned block first in ledger sequence order. It then
keeps the latest active user message, Goal, or user-input block as an anchor and
fills the remaining ordinary budget from the newest visible blocks backward;
selected ordinary blocks are sent chronologically. The latest visible summary
checkpoint replaces covered earlier ordinary blocks and remains before its
recent suffix. A full window must never preserve an old ordinary prefix while
silently dropping every newly appended Tool Observation; the newest feedback is
retained even when that single block exceeds the nominal ordinary remainder.
Existing two-block Threads append the new trailing pinned Skill block without
rewriting prior records; projection moves it into the model prefix. A changed
existing Skill bundle fails with `thread_context_incompatible`. Automatic
compression reuses its checkpoint until additional old blocks become eligible,
preserving a stable pinned cache prefix across later turns.

Runtime uses this projection as the source of model request messages and tool schemas.

### model/

Defines provider-neutral model interfaces:

- `ModelProvider`
- `MockModelProvider`
- `ModelRequest`
- `ModelResponse`
- `ModelProviderRegistry`
- `ModelProviderFactory`
- provider-neutral `ModelError`
- configured provider routing
- optional `RetryingModelProvider`
- optional `StreamingModelProvider` and ephemeral `ModelStreamDelta`
- deterministic `ModelRetryPolicy`
- usage and cache metrics

Runtime depends only on the `ModelProvider` port and feature-detects the
optional `StreamingModelProvider` port. `ModelProviderFactory` converts
normalized settings into a provider instance for host/CLI wiring. It creates
`MockModelProvider` for `provider="mock"` and `OpenAIModelProvider` for
`provider="openai"` or `provider="openai_compatible"` when explicit model and
credential settings are available.

`openai_compatible` supports both standard OpenAI request shapes:

```toml
[model]
provider = "openai_compatible"
base_url = "https://relay.example.com/v1"
protocol = "chat_completions" # chat_completions or responses
model = "relay-model-id"
timeout_seconds = 60
stream = true # optional; defaults to false
```

`model` is an opaque provider model id and is sent unchanged. The compatible
provider reads its key from the selected `CredentialStore` under
`openai_compatible`; the
URL, model id, protocol, timeout, and credential id are validated before any
network call. Keys and authorization headers never belong in TOML. `openai`
continues to default to the official Responses API, while
`openai_compatible` defaults to Chat Completions for relay compatibility.

When `stream = true`, the OpenAI adapter uses SSE for Responses and Chat
Completions. Text deltas may be forwarded to an ephemeral Runtime observer.
Function name and argument fragments must not become a `ToolCall` until the
stream terminates, complete argument JSON validates, and the normal Decision
pipeline accepts it. ContextLedger and EventStore receive only final complete
facts; delta content is not persisted. Final response metadata records only
bounded stream diagnostics such as chunk count and protocol.

Provider-supplied reasoning deltas are typed separately from answer-text
deltas and may be projected by an interactive host as a bounded `Thinking`
preview. This is an ephemeral UI projection, not a new Context block and not a
claim that all model-internal reasoning is available. Runtime also exposes an
optional host progress observer for bounded, secret-redacted ToolCall argument
previews and Tool-result previews. Long reasoning, arguments, and results are
truncated with an explicit omission marker; complete durable Tool output
continues through the existing Observation and Artifact path. UI progress
projection must not change the append-only ContextLedger or stable cache
prefix.

The TUI consumes reasoning, answer-text, ToolCall, and Tool-result updates into
one arrival-ordered live timeline; it must not render reasoning in a separate
region that reorders it ahead of later Tool activity. Adjacent deltas of the
same kind may coalesce, but crossing a Tool boundary creates a new entry.
Persisted `model_tool_call` and Observation blocks project as ordered ToolCall
and Tool-result history entries after a refresh. Both live and persisted Tool
results use the same 1,200-character preview limit and explicit
`[preview truncated]` marker. Every timeline redraw or append scrolls the
conversation view to its newest message.

Agent final answers and live answer-text entries render through Rich Markdown,
including headings, lists, emphasis, tables, links, and fenced code. User
messages, Thinking, ToolCall JSON, and Tool results remain literal text so
commands, logs, and source snippets are not reinterpreted as Markdown.

The factory fails closed for missing credentials or invalid model/protocol/URL
configuration, and fails closed with `provider_adapter_not_configured` for real
providers whose adapters are not implemented. When `[model.retry]` is
explicitly enabled, Factory decorates the selected provider once; normal turns,
compression, and Workers therefore share the same bounded policy without
Runtime-specific loops.

CLI `run`, `goal`, and `answer` use one provider-aware runtime assembly path. `ConfigSnapshot.model.provider` is the only provider source: mock mode requires a JSON-array `--model-script`, while non-mock mode rejects scripts and receives the workspace credential store. Expected bootstrap and provider setup failures return exit code `2` with stable JSON containing only an error code and optional provider id. Runtime receives the constructed `ModelProvider` and contains no provider-specific branch.

At the OpenAI protocol boundary, supported `system`, `developer`, `user`, and
`assistant` roles are preserved. Harness-only ordinary roles are mapped to
`user`; the provider-neutral correlated Tool exchange roles are mapped to each
protocol's native assistant-call and tool-output items.

Adapters classify `ModelError` as permanent or retryable. The deterministic retry policy allows 1..5 total attempts, bounded exponential or numeric Retry-After delay, and no jitter. Every attempt reuses the exact provider-neutral request and does not mutate ContextLedger. OpenAI 408/409/429/5xx and timeout/network errors are retryable; ordinary 4xx, configuration/credential failures, and invalid responses are permanent.

Streaming retry is allowed only before the first externally observed text
delta. Once output has been emitted, failure terminates instead of replaying
duplicate text.

Successful retry and exhaustion produce bounded summaries in response/error metadata. Runtime emits content-free `ModelRetryCompleted`/`ModelRetryExhausted` events and aggregate telemetry; compression carries the same summary in its existing events/spans. Final failures are converted into failed `model` observations, append-only context blocks, and `ModelErrorReceived` events. Raw provider error messages, bodies, headers, credentials, and requests are not copied into events or telemetry.

### decision/

Parses and validates provider-neutral responses into exactly one MVP `ToolCall`.

Decision owns:

- schema validation
- bounded repair
- normalization
- invalid decision observations

Unknown well-formed tools are resolved by `ToolRegistry`, not by provider-specific logic.
Tool argument validation supports the MVP schema subset needed before governance: required fields, string, array, integer, boolean, object, and number property types, plus shallow enum constraints.
MVP bounded repair is deterministic and local: a top-level `{tool_name, args}` payload is wrapped into canonical `{decision: ...}` shape and recorded with `DecisionRepaired`.
Malformed model decisions are converted by runtime into failed `decision` observations, `InvalidDecisionReceived` events, and context feedback instead of uncaught exceptions.

### tools/

Owns the unified tool abstraction:

```text
Tool = agent-callable capability
ToolCall = one runtime invocation
ToolKind = workspace | edit | execution | control | thread | memory | artifact | goal
```

`ToolRegistry` stores all tools. `VisibleToolMenu` is a per-turn projection.

Tool execution follows a responsibility chain coordinated by `runtime/`:

```text
decision -> tools -> governance -> execution -> tool_result -> context/events/telemetry
```

The chain must not introduce a second tool subsystem. `tools/` owns registry/schema resolution; governance owns visibility, policy, approval, and hooks; execution receives only `ApprovedToolCall`.

### governance/

Owns deterministic safety and permission mechanisms:

- visibility policy
- execution policy
- risk classification
- approval required / denied / approved / consumed
- deterministic local hook chain for pre-tool policy decisions and post-tool observation annotations

Workspace Hooks are declarative governance rules compiled from ordered `[[governance.hooks]]` records. A Hook has a unique id/version, `before_tool_call` or `after_tool_call` point, registered Tool names, and an allowed built-in effect. Pre effects are `allow`, `warn`, `deny`, or `require_approval`; post effects are `warn` or static `annotate`. Unknown fields, tools, effects, duplicates, invalid types, or oversized content fail runtime assembly with `hook_configuration_invalid`.

Configured Hooks execute through the existing `HookChain`. Built-in dangerous-command and visibility rules run first and cannot be weakened by an allow Hook. Post Hooks receive only the bounded Observation after result processing and place static annotations under `observation.metadata.hook_annotations[hook_id]`. Primary and Worker runtimes share the compiled chain; Worker visibility remains a strict ceiling.

Approval records follow one deterministic state machine: `pending -> approved -> consumed` or `pending -> denied`. Grant and denial accept only pending records. An approved record is consumed immediately before Tool dispatch, so a repeated approval submission cannot execute the stored ToolCall again. After approval, the original Tool executes, its correlated ToolResult is appended, and the same Thread enters a new Run that automatically continues ReAct. A denial does not execute the Tool; it appends a correlated failed `approval_denied` ToolResult and likewise continues ReAct so the model can choose a safer alternative. Persisted approval records retain optional GoalSpec resume metadata. Terminal replay of consumed or denied records is rejected without a second side effect. This provides at-most-once dispatch under the existing one-writer-per-workspace assumption.

Every visible `run_command` passes through an injected `CommandRiskStrategy` before workspace Hooks. The built-in classifier requires approval for destructive/privileged/process-control commands, network and publish operations, protected secret paths, active shell composition, dynamic interpreter snippets, malformed quoting, feedback commands without an explicit purpose, and unknown executables. It automatically allows understood read-only command shapes and purpose-tagged test/lint/typecheck/build shapes. Assessments contain only decision, stable reason code, and risk class; they never retain command text. An allow Hook cannot override an approval-required assessment.

`PreHookEvaluated` and `PostHookEvaluated` events contain only Tool name, Hook ids, result classifications, and the canonical Hook-set hash. Hook reasons and annotations are not copied into events. Arbitrary Python imports, shell commands, network Hooks, dynamic plugin discovery, and untrusted Hook execution are not supported by workspace config.
- hidden-tool protection

Execution receives only `ApprovedToolCall`.

### execution/

Dispatches approved tool calls to handlers with sandbox scope and timeouts.
`SandboxPolicy` centralizes host-process path, command, and timeout checks after governance and before local handlers perform filesystem or subprocess work.
Command timeouts are converted into failed `RawToolResult` values with timeout classification metadata; timeout exceptions must not escape the tool execution chain.

Required handlers:

- read file
- write file
- run command
- apply patch
- workspace search

### tool_result/

Transforms raw tool output into model-safe observations:

- redact
- classify
- truncate
- summarize
- reference large output through artifacts

`run_command` observations include deterministic classification metadata and a compact header for command, test, lint, typecheck, and build feedback.
Timeout command results are classified as `timeout` by the same `tool_result/` path.
Edit observations for `write_file`, `apply_patch`, and `rollback_to_checkpoint` include compact changed/restored path summaries and checkpoint metadata when available.
Secret-like output is redacted before truncation and artifact storage so model-visible observations and stored artifacts do not retain obvious bearer tokens, environment secrets, or API keys.

### workspace/

Provides file-tree, search, git status, diff summary, lightweight symbol indexing, and workspace diagnostics behind tools.
Repository navigation uses composable evidence Tools instead of a high-level summary Tool. `list_files` provides a bounded path listing, excludes common VCS, harness-state, IDE, dependency-cache, build-output, coverage, operating-system metadata, and generated binary paths, and accepts a relative `path` so the model can narrow scope. `rg_search` locates manifests, declarations, configuration, and call sites; `read_file` supplies the source evidence; `git_status`, `git_diff_summary`, and `list_symbols` add focused repository state. The removed `workspace_summary` abstraction duplicated these capabilities and encouraged repeated broad scans without evidence progress.
`list_symbols` uses deterministic local indexing for Python functions, async functions, classes, and methods. Full LSP-backed symbol indexing is deferred.

The Runtime maintains canonical ToolCall signatures per Run. The first call is
resolved and governed normally; a second identical `(tool_name, args)` call is
intercepted before dispatch and becomes a bounded failed
`repeated_tool_call` Observation. The feedback tells the model to change scope,
arguments, or Tool and is appended through the normal ContextLedger path. No
Tool-specific loop or second planner is introduced, and counters reset when a
new Run starts.

Normal ReAct Runs do not expose `finish` in the model Tool menu. A provider
response with ordinary non-ToolCall text is normalized to a provider-neutral
`final_message`, and Runtime appends the final answer and ends the Run without
Tool resolution, governance, or execution events. `finish` is exposed only
during explicit Goal mode, where it means “request objective evaluation” and
must pass GoalGovernor evidence checks before the Run can end. Runtime accepts
legacy scripted normal-mode `finish` decisions only as a compatibility final
envelope and never dispatches them as ToolCalls.

### edit/

Owns patch validation, patch application, conflict detection, checkpoints, and rollback interface.
Edit execution returns structured changed/restored path metadata so `tool_result/` can produce compact model-facing edit observations.

### artifact/

Stores durable large outputs through a file-backed artifact store.
`read_artifact` and `list_artifacts` expose stored artifacts through the unified tool chain so large truncated outputs can be inspected later without bypassing governance.
Artifact ids are validated as safe file-backed ids before storage access; invalid and unknown artifacts become failed tool observations.

### memory/

Implements structured, workspace-local MVP memory:

- Thread-isolated append-only scratchpad records
- latest-wins Thread summaries
- latest-wins Session summaries shared across Threads in the same Session
- bounded deterministic text/tag search
- authorized exact `get_memory` retrieval
- unified `write_memory`, `search_memory`, and `get_memory` Tool execution
- append-only latest-snapshot JSONL records with ids, hashes, timestamps, tags, source, metadata, and schema version

`MemoryService` owns current Session/Thread scope authorization. Agent ToolCalls cannot select arbitrary Session or Thread ids; legacy `scope_id` is accepted only when it equals the active Thread. Unknown and unauthorized exact ids both return `memory_not_found`.

Scratchpad writes create new records. Thread and Session summary writes append replacement snapshots under one stable memory id. Search defaults to five and is bounded at twenty records, newest first. Memory content enters ContextLedger only through explicit search/get observations; summaries are not silently injected into every model request and remain separate from context-compression checkpoints.

Legacy three-field memory records remain readable by their original Thread only. The workspace memory file follows the same one-writer assumption as Session/Thread persistence.

Long-term vector memory is deferred.

### goal/

Implements explicit opt-in goal mode:

- `GoalSpec`
- `GoalEvidenceEvaluator` strategy
- `GoalGovernor`
- successful Tool-observation evidence checks
- satisfied/missing criterion progress signatures
- bounded continuation feedback
- repeated-no-progress blocking

`finish` is an Agent claim and an evaluation trigger, not success evidence. The deterministic evaluator checks plain criteria against successful observation content and exact `fact:` criteria against derived Tool/classification/purpose/path facts. Failed observations never satisfy criteria. Goal evaluation reconstructs observations after the latest matching `goal_spec` block, so evidence survives Context compression, persisted Thread reload, and user-input pause/resume.

`GoalGovernor` returns `satisfied`, `not_satisfied_continue`, or `blocked` with evidence/progress hashes, counts, satisfied/missing criteria, attempt, and repeat count. By default, three finish attempts with the same satisfied/missing criterion state block the run. New criterion progress resets the repeat count; unrelated extra evidence does not. Feedback is bounded and appended to ContextLedger, while Goal events contain only identity, hashes, and counts.

Ordinary runs do not invoke goal supervision.

### eval/

Provides deterministic replay invariants and golden trace tests.

MVP replay invariants include tool lifecycle order checks, slim tool-event payload validation, slim model response/error payload validation, slim decision-event payload validation, slim ingress/control-event payload validation, model request/response correlation by request id, `ModelRequestPrepared` payload-shape validation including provider/model identity fields, `RunBudgetExceeded` payload validation, context-compression event payload validation, Hook event payload/lifecycle validation, Goal event payload/lifecycle validation, model-retry payload validation, and secret-like event payload detection. The current suite has 15 invariant classes. Invariant evaluation reads JSONL events only and must not execute model calls, retries, compression, tools, hooks, Goal evaluators, or handlers.
The CLI exposes these checks through `replay --check`, returning JSON and exit code `1` when invariants fail.
`GoldenTraceStore` persists named event-type sequences, counts, and hashes without storing event payloads. Golden checks compare the candidate sequence and also run the replay invariant suite. The CLI exposes this through `golden create` and `golden check`.

### telemetry/

Records trace ids, spans, latency, tokens, cache fields, stable metadata, and unknown metrics explicitly.
Runtime records `model.complete` spans with provider-neutral usage and cache metrics from `ModelResponse`, configured request/provider/model identity metadata, safe error metadata for `ModelError`, and tool-chain spans for resolution, governance, execution, and result processing. Explicit compression calls use separate `model.compress` spans with prompt identity, coverage, usage/cache metrics, and stable errors without source or summary content.

## 5. Non-Functional Requirements

- Deterministic tests must run without network access.
- Core mechanisms must remain testable with a mock or stub model.
- Runtime must preserve module boundaries and avoid hidden global config.
- Event logs must be JSONL and replayable.
- Tool output must be bounded before entering model context.
- Context projection must be deterministic for identical inputs.
- File paths must stay within configured workspace boundaries unless explicitly allowed.
- MVP should be understandable as a course project, not an overbuilt distributed system.

## 6. Security Design

### Threat Model

Threats:

- prompt-injected tool calls
- dangerous shell commands
- destructive filesystem writes
- writes outside workspace
- secret exposure in logs, events, observations, or telemetry
- accidental network or publish operations
- stale approval reuse
- raw provider payloads containing sensitive data

### Guardrails

Governance must intercept risky behavior before execution:

- deny hidden or unavailable tools
- deny unknown or unresolved tools
- require approval for high-risk shell commands
- deny writes outside workspace
- deny credential-file reads unless explicitly allowed
- deny destructive commands by deterministic pattern and risk rules
- record policy decisions as events
- consume each approved ToolCall once and reject terminal approval replay

Execution sandbox policy must reject path escapes, invalid commands, and invalid timeout values as failed tool results with `sandbox_violation` metadata. Docker/process isolation remains a future replacement for the host-process sandbox policy.

Agent-facing workspace reads use a canonical protected-path rule in `SandboxPolicy`. Direct `read_file`, `list_files`, and both ripgrep/Python `rg_search` paths deny or omit `.coding-agent/credentials.json`, including in-workspace symlink aliases. A denied direct read becomes a failed observation with stable `protected_path` code and never appends credential content to ContextLedger. Credential management remains host ingress through `credentials set/status/clear`; no Agent-callable bypass exists.

This protected workspace-read rule does not confine `run_command`. Deterministic command classification reduces obvious risky behavior and routes it to one-shot approval, but an allowed build/test process still executes workspace code and can access host filesystem or network resources. Process isolation remains security work, not an implied property of command governance or the path resolver.

### Credential Design

MVP deterministic tests use `MockModelProvider` and require no credentials.

`ModelCredentialStore` uses the operating-system Keyring as the default local
credential boundary. It separates global and workspace accounts, hashes the
canonical workspace path into a non-reversible namespace, keeps secrets out of
project files and `ConfigSnapshot`, and exposes only safe status fields:

- `provider_id`
- `configured`
- `secret_ref`

The CLI exposes `credentials set --secret-stdin`, `credentials status`, and `credentials clear`. CLI output must never print secret values. Provider bootstrap errors must also omit credential values, raw exception messages, model scripts, provider payloads, and model-visible context.

On the first OpenAI run without a configured secret, CLI returns stable
`provider_credentials_missing` JSON with a safe installed-CLI setup command
using literal `WORKSPACE` and `--secret-stdin`. The setup flow documents set,
value-free status, update by setting again, and clear. No actual workspace path
or secret is copied into remediation output.

Keyring backend failures become stable `credential_store_unavailable` errors
without raw backend text or Secret values; there is no silent downgrade. An
explicit `PlaintextFileCredentialStore` compatibility path is available only
through `--plaintext-fallback` or
`LITTLE_CODE_PLAINTEXT_CREDENTIALS=1`. It writes a Git-ignored JSON file with
best-effort `0600` permissions and remains inside the documented threat model.
Version `0.2.0` intentionally changes the exported `ModelCredentialStore` to
the secure Keyring contract; legacy path-based integrations must explicitly use
`PlaintextFileCredentialStore`. Status references include the backend kind so
operators can inspect and clear Keyring and plaintext copies independently;
`--keyring` overrides an environment-level plaintext selection.

Future real provider support must still include:

- adapter-specific credential validation
- optional environment variable discovery with explicit plaintext-risk documentation
- redaction from logs, events, telemetry, raw artifacts, and observations

## 7. Observability

The harness records:

- thread event stream
- run and turn lifecycle events
- model request/response references
- decision validation results
- tool resolution and policy decisions
- raw result artifact references
- model-safe observations
- telemetry spans, latency, token usage, and cache metrics

Replay uses events and artifacts. Replay does not execute tools.

## 8. System Architecture

Top-level flow:

```text
ingress
  -> config snapshot
  -> session/thread target
  -> runtime run
  -> context projection
  -> model provider
  -> decision parser
  -> tool registry resolution
  -> governance
  -> execution
  -> tool_result observation
  -> context/event/telemetry update
```

The runtime has one ReAct loop. Coding, Plan, Review, Research, and goal behavior are expressed by profile, context, tools, prompts, decision contract, and policy configuration.

CLI and TUI are sibling adapters at the ingress edge. Neither may bypass the
Runtime or unified Tool chain.

## 9. Data Model

Core persistent or replay-relevant records:

- `SessionRecord`
- `ThreadRecord`
- `RunRecord`
- `TurnReference`
- `EventEnvelope`
- `ContextBlock`
- `ContextWindowProjection`
- `SummaryCheckpoint`
- `AgentProfile`
- `PromptTemplate`
- `Tool`
- `ToolCall`
- `PolicyDecision`
- `ApprovalRecord`
- `ApprovedToolCall`
- `RawToolResult`
- `Observation`
- `ArtifactRef`
- `MemoryRecord`
- `GoalSpec`
- `TelemetrySpan`
- `ConfigSnapshot`

Contracts are defined in:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-core-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-event-payload-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tool-policy-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-model-decision-contracts-design.md`

## 10. Credential And Distribution Design

### Credentials

The MVP ships with mock-provider tests first. Real providers are interface-compatible but not required for grading the core deterministic mechanisms.

Real Provider secrets are stored in the operating-system Keyring by default.
Set/status/update/clear never reveal values. Headless environments may opt into
the documented owner-only plaintext fallback, but it is never selected
silently and must remain outside committed files.

### Distribution

The project supports two local distribution paths:

- Python wheel installation with the `coding-agent-harness` console entry point
- application Docker image with the same CLI as its entry point

Docker copies only package inputs, excludes `.coding-agent` and local build/runtime state through `.dockerignore`, installs no development extra, and defaults to CLI help. Workspace access requires an explicit bind mount. GitLab CI retains the course-required `unit-test` job and separately builds the image in `container-build`.

GitHub Actions provides the repository CI/CD path. Every push and pull request runs the deterministic suite on Python 3.11 and 3.12, then builds the Python distribution and application container. Pull requests and non-release branches build without publishing. Successful `main` and `v*` pushes publish tagged images to `ghcr.io/<owner>/<repository>` using the repository-scoped `GITHUB_TOKEN`; `v*` tags additionally create a GitHub Release containing the wheel and source archive. Model/API credentials are never required or injected into CI.

The final README must document installation, running tests, credential setup, known limits, and security boundaries.

## 11. Technology Choices And Rationale

Recommended MVP stack:

- Python 3.11+
- `pytest` for tests
- standard-library `dataclasses` or small typed models for contracts
- `tomllib` for `.coding-agent/settings.toml`
- JSONL files for events, memory, telemetry, and golden traces
- file-backed artifacts under `.coding-agent/artifacts/`
- `subprocess` with explicit timeout for command execution
- `apply_patch` accepts both the legacy `{path, old, new}` replacement form and a `{patch}` unified-diff form.
- Unified diff support is intentionally local and deterministic: file headers (`---`/`+++`), normal hunks, additions, deletions, and context lines are supported; binary patches, rename metadata, mode changes, and fuzzy matching are deferred.
- Patch application is preflighted before writing. Any hunk conflict rejects the whole patch and leaves files unchanged.

Rationale:

- Python keeps the harness inspectable for the course.
- Mock-model tests are straightforward.
- JSONL and file-backed stores make replay and debugging easy.
- Avoiding heavy frameworks proves the harness mechanisms are self-coded.

## 12. Domain And Mechanism Design

### Coding-Domain Tools

MVP tools:

- `read_file`
- `write_file`
- `search_workspace`
- `list_symbols`
- `git_status`
- `git_diff`
- `apply_patch`
- `run_command`
- `ask_user`
- `update_plan`
- `finish`

`ask_user` is a normal control Tool, not a goal-mode special case. Any visible profile may use it when the current ReAct turn needs user clarification. Runtime persists the pending ToolCall and returns `input_required` with a `question_id`. `UserInputSubmitted` becomes the correlated successful ToolResult for that `ask_user` call, then resumes the same Thread under a new Run. The answer is not injected as an unrelated user message. GoalSpec metadata survives the pause.
`update_plan` is a control tool for maintaining a compact task plan through the unified tool chain. It appends plan observations to context instead of creating a second planning runtime or mutable hidden plan store.
- `write_memory`
- `search_memory`
- `get_memory`
- `read_artifact`
- `list_artifacts`
- `spawn_worker_thread`
- `run_worker_thread`
- `send_worker_message`
- `list_worker_threads`
- `close_worker_thread`
- `get_worker_messages`
- `merge_worker_result`

Worker-thread tools must only operate on worker threads owned by the current parent thread. Sibling workers, primary threads, and unknown thread ids produce failed observations without mutating messages, statuses, or parent context.

`run_worker_thread` synchronously executes a bounded task through the same `ReActRuntime` on the WorkerThread's immutable profile, persisted context, state, and event stream. Its visible tools are `worker profile tools ∩ parent visible-tool ceiling`, with all Thread-management tools removed to prevent recursive workers. Completion or failure is written as a Worker-to-parent `ThreadMessage` and returned as a bounded parent observation. Worker runs may be resumed explicitly and continue their own run/request ids. Async workers, nested workers, and direct worker approval/user-input continuation are deferred.

There is no separate `read_file_range` in the MVP; `read_file` reads a bounded workspace file through the unified tool path.

There is no separate `run_tests`; test, lint, typecheck, and build feedback use `run_command(..., purpose="test|lint|typecheck|build")` and are classified by `tool_result/`.

### Objective Feedback Signals

Feedback signals are deterministic observations:

- command exit code
- stdout/stderr classification
- patch validation result
- policy denial
- approval requirement
- invalid decision observation
- test/build/lint/typecheck command classification
- goal progress check when goal mode is active

These signals are appended to context through `Observation` records, not raw output dumps.

### Dangerous Actions

Dangerous actions include:

- destructive shell commands
- writes outside workspace
- deleting important paths
- touching credentials or secret files
- publishing externally
- network operations when not allowed
- database deletion or migration-like operations
- hidden or fabricated tool calls

Governance handles them with deterministic code before execution.

### Memory Needs

MVP memory:

- scratchpad notes
- session summary
- project rules loaded by config
- memory search interface
- memory tool observations that summarize write/search results instead of loading all memory eagerly

Memory is projected into context on demand. The harness does not load all memory into every context window.

### Chosen Deep Mechanism Dimension

The main deep mechanism dimension is **governance**.

Governance is the best primary contribution because:

- dangerous action handling is required by the assignment
- it is deterministic and mock-LLM-testable
- it proves the harness has real code mechanisms beyond prompts
- it connects naturally to approval, visibility, events, telemetry, replay, and feedback

The feedback loop is also implemented because it is required by the assignment, but governance is the main depth focus.

### Mechanisms Implemented In Code

The MVP must implement these mechanisms as code:

- ReAct loop
- context projection
- model abstraction and mock provider
- decision parsing and validation
- tool dispatch
- governance guardrails
- approval pause/resume
- raw-result processing into observations
- memory read/write
- finish/stop behavior
- event recording
- replay invariants

Prompt instructions alone do not count.

## 13. Acceptance Criteria

The project is acceptable when:

- `make test` runs deterministic tests without network access
- the ReAct loop runs with `MockModelProvider`
- decision parsing produces one normalized `ToolCall` per MVP turn
- `ToolRegistry` resolves all tool calls
- governance intercepts a dangerous action before execution
- an injected failure becomes an observation and changes the next mock-model action
- memory write/search behavior is tested
- context projection is deterministic and includes tool schemas only through `ContextWindow`
- events are written to JSONL
- replay reads events without executing tools
- goal mode is opt-in only
- goal completion requires successful Tool evidence rather than final-message self-report
- configuration loads deterministic defaults and snapshots
- CI includes a `.gitlab-ci.yml` job named `unit-test`
- README documents installation, tests, credentials, limits, and security boundaries
- an installed console command and container entry point can run the deterministic Mock Quick Start
- `coding-agent-harness tui --workspace PATH` opens a responsive terminal UI
  that can select/create Threads, submit normal and explicit Goal runs, render
  persisted Context, and complete pending approval or user-input flows through
  the existing Runtime mechanisms
- TUI runs project bounded `Thinking`, ToolCall, and Tool-result previews while
  work is in progress, without exposing unlimited reasoning or raw large output
- Agent-facing workspace read/query tools cannot disclose the workspace credential store
- repeated approval submissions cannot dispatch the same stored ToolCall twice
- risky or unknown shell commands require approval before Hooks and execution, while understood feedback commands remain automatic
- malformed workspace settings fail with content-free `configuration_invalid` JSON rather than a traceback
- OpenAI-compatible relay configuration sends the configured model id unchanged
  through either Chat Completions or Responses format and fails closed before
  network access for invalid endpoint/protocol/timeout settings
- noisy repositories can be navigated through bounded `list_files` scopes,
  targeted `rg_search`, and evidence-bearing `read_file` calls without a
  redundant high-level workspace summary Tool

Required deterministic demos:

1. Governance guardrail intercepts a dangerous action.
2. Injected failure enters the feedback loop and an observation-aware Provider
   selects its next action from the classified observation in the second model
   request; a fixed predetermined second response is insufficient evidence.
3. A governance-depth behavior, such as hidden-tool denial or approval-required pause/resume, is verified.

## 14. Risks And Deferred Decisions

Risks:

- implementing too many future-facing modules before the loop works
- letting event sourcing become a heavy distributed architecture
- allowing config to become hidden global state
- mixing profile/mode with separate runtimes
- storing raw secret-bearing output in events or observations
- overbuilding memory with vector/RAG before MVP

Resolved implementation decisions:

- package layout follows `src/coding_agent_harness/`
- shared contracts use Python dataclasses rather than Pydantic
- CLI commands are `config-check`, `replay`, `replay --check`, `golden create`, `golden check`, `credentials set/status/clear`, `session status`, `thread list/create/use/archive`, `run`, `goal`, `approve`, `answer`, and `cancel`
- file-backed approval and user-input records preserve blocked `ToolCall` snapshots and target identity so CLI controls resume the owning Thread across processes
- workspace-local Session/Thread snapshots, per-Thread ContextLedger files, and per-Thread runtime-state projections provide deterministic cross-process resume under a one-writer assumption
- the deterministic MVP scope is implemented and verified by `make test`

Deferred decisions:

- richer unified-diff patch metadata support for binary patches, renames, mode changes, and fuzzy matching
- additional real provider API adapters, fallback/multi-model routing, circuit breaking, and adapter-specific credential validation
- Docker sandboxing
- vector/RAG long-term memory
- Web UI and remote MCP integration; the local TUI is implemented separately
- separate compression-model routing, streaming compression, and hierarchical summary trees

## 15. Supporting Design Records

Primary design records:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-architecture-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-documentation-readiness-review.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-architecture-consistency-review.md`
- `docs/superpowers/specs/2026-07-11-coding-agent-harness-automatic-context-compression-design.md`
- `docs/superpowers/specs/2026-07-11-coding-agent-harness-cli-context-compression-wiring-design.md`
- `docs/superpowers/specs/2026-07-11-coding-agent-harness-agent-profile-runtime-wiring-design.md`
- `docs/superpowers/specs/2026-07-11-coding-agent-harness-versioned-skill-context-design.md`
- `docs/superpowers/specs/2026-07-11-coding-agent-harness-evidence-goal-governor-design.md`
- `docs/superpowers/specs/2026-07-11-coding-agent-harness-provider-retry-design.md`
- `docs/superpowers/specs/2026-07-11-coding-agent-harness-protected-workspace-read-design.md`
- `docs/superpowers/specs/2026-07-11-coding-agent-harness-one-shot-approval-design.md`
- `docs/superpowers/specs/2026-07-11-coding-agent-harness-command-risk-classifier-design.md`

Detailed module records live under:

```text
docs/superpowers/specs/
```

The top-level `SPEC.md` is the implementation contract. The detailed docs are supporting references.
