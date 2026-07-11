# Coding Agent Harness

This repository contains a self-coded deterministic Coding Agent Harness for the AI4SE final project.

The harness implements its own ReAct runtime, persisted Session/Thread lifecycle, per-Thread append-only context projection with automatic model-generated summary checkpoints, versioned prompt registry, declarative skill manifests for profile-driven Tool menus and pinned Skill context, mock model provider, decision parser, unified tool registry, governance policy with pre/post tool hooks, file-backed approval resume, workspace/edit/thread/memory/control/artifact tools, lightweight Python symbol indexing, bounded WorkerThread ReAct execution and result merging, compact workspace summaries, classified command feedback observations, compact edit observations, memory, opt-in goal supervision, event replay, runtime state projection, artifact-backed tool results, model error observations, and model/tool telemetry sidecar spans.

## Install

```bash
git clone git@github.com:lukangyu/coding_agent_harness.git
cd coding_agent_harness
python -m venv .venv
. .venv/bin/activate
python -m pip install .
```

For development and tests:

```bash
python -m pip install -e ".[dev]"
```

## Quick Start

Create an isolated workspace and a deterministic two-turn Mock model script:

```bash
workspace=$(mktemp -d)
cat > "$workspace/model.json" <<'JSON'
[
  {"decision": {"tool_name": "list_files", "args": {"path": "."}}},
  {"decision": {"tool_name": "finish", "args": {"message": "workspace inspected"}}}
]
JSON

coding-agent-harness run \
  --workspace "$workspace" \
  --message "inspect this workspace" \
  --model-script "$workspace/model.json"
```

The command returns a terminal result like:

```json
{"final_message":"workspace inspected","session_id":"workspace-session-0001","status":"finished","thread_id":"workspace-thread-0001"}
```

Validate the recorded trace without re-running the model or Tools:

```bash
coding-agent-harness replay \
  --events "$workspace/.coding-agent/events.jsonl" \
  --check
```

## Test

```bash
make test
```

The tests use `MockModelProvider` or fake provider transports and do not require network access or real model credentials. The deterministic suite covers the ReAct loop, automatic context compression and failure fallback, provider-neutral model contracts, OpenAI adapter normalization, tool dispatch, governance hooks, approval resume, worker thread management, goal supervision, event replay invariants, artifact handling, and telemetry.

Built-in agent profiles declare default Skill ids. `SkillRegistry` resolves those declarations into existing Tool names and one immutable versioned SkillContext. The context guides capability use; actual calls still require a visible Tool schema and pass through `ToolRegistry`, governance, Hooks, execution, events, and replay.

## CLI

```bash
python -m coding_agent_harness.cli config-check --workspace .
python -m coding_agent_harness.cli replay --events .coding-agent/events.jsonl
python -m coding_agent_harness.cli replay --events .coding-agent/events.jsonl --check
python -m coding_agent_harness.cli golden create --trace-id basic --events .coding-agent/events.jsonl --store tests/golden_traces
python -m coding_agent_harness.cli golden check --trace-id basic --events .coding-agent/events.jsonl --store tests/golden_traces
printf "%s" "$OPENAI_API_KEY" | python -m coding_agent_harness.cli credentials set --workspace . --provider openai --secret-stdin
python -m coding_agent_harness.cli credentials status --workspace . --provider openai
python -m coding_agent_harness.cli credentials clear --workspace . --provider openai
python -m coding_agent_harness.cli session status --workspace .
python -m coding_agent_harness.cli thread list --workspace .
python -m coding_agent_harness.cli thread create --workspace . --profile plan --title "Plan work"
python -m coding_agent_harness.cli thread use --workspace . --thread-id workspace-thread-0002
python -m coding_agent_harness.cli thread archive --workspace . --thread-id workspace-thread-0001
python -m coding_agent_harness.cli run --workspace . --message "inspect README" --model-script model.json
python -m coding_agent_harness.cli goal --workspace . --message "finish the task" --objective "tests pass" --criteria "fact:classification:test_passed" --model-script model.json
python -m coding_agent_harness.cli approve --workspace . --approval-id approval-0001 --decision approved
python -m coding_agent_harness.cli answer --workspace . --question-id question-0001 --answer "Use pytest" --model-script next.json
python -m coding_agent_harness.cli cancel --workspace . --reason "user stopped the run"
```

With the default `model.provider = "mock"`, `run`, `goal`, and `answer` require a deterministic model script JSON array. Normal runs reuse the active primary Thread and its persisted context; `run` and `goal` also accept `--thread-id`. Risky tool calls can return an `approval_id`; `approve` reloads the workspace-backed approval record and routes the stored call to its owning Thread. `ask_user` tool calls return a `question_id`; `answer` resolves the owning Thread, appends the answer to its ledger, and resumes. An explicit control `--thread-id` must match the pending record. `cancel` records a cancellation for the selected or active Thread.

`run_command` is classified before workspace Hooks. Destructive and privileged operations, network/publish commands, credential paths, shell pipelines/chaining/redirection/substitution, dynamic interpreter snippets such as `python -c`, malformed commands, and unknown executables require approval. Read-only inspection and understood feedback commands remain automatic. Test/lint/typecheck/build commands must set the matching `purpose` argument; examples include `python -m pytest ...`, `ruff check ...`, `mypy ...`, and `make test`.

`.coding-agent/settings.toml` is loaded into an immutable `ConfigSnapshot` before runtime construction. The CLI currently injects `runtime.max_turns` and `tools.visible` into the run instead of reading hidden global config inside the loop.
The CLI also injects configured `model.provider` and `model.model` values into runtime construction so provider-neutral model requests carry the active model identity. Config is the only provider source; there is no `--provider` override. Non-mock providers reject `--model-script`, while mock runs fail closed when it is absent.
Unreadable, non-UTF-8, or malformed TOML settings fail before provider/runtime construction with exit code `2` and `{"error":{"code":"configuration_invalid"}}`; parser details, source content, and local paths are not printed.

Provider retry is explicit and disabled by default:

```toml
[model.retry]
enabled = true
max_attempts = 3
base_delay_ms = 250
max_delay_ms = 2000
```

The provider Decorator retries only adapter-classified transient failures. OpenAI 408/409/429/5xx, timeout, and network errors are retryable; normal 4xx, credentials/configuration failures, and malformed responses are permanent. Attempts reuse the same request and cache prefix. Runtime, compression, and Workers share the Decorator. Retry summaries contain only counts, stable error codes, bounded delays, and exhaustion state.

Declarative governance Hooks can be configured without loading executable workspace code:

```toml
[[governance.hooks]]
id = "review-shell"
version = "1"
point = "before_tool_call"
tools = ["run_command"]
effect = "require_approval"
reason = "workspace policy requires shell review"

[[governance.hooks]]
id = "mark-reads"
point = "after_tool_call"
tools = ["read_file", "rg_search"]
effect = "annotate"
annotations = { reviewed_by = "workspace-policy" }
```

Hooks run in declaration order. Pre Hooks can allow, warn, deny, or require the normal approval flow; post Hooks can warn or attach namespaced static metadata to bounded observations. Invalid declarations fail before model/tool execution with safe `hook_configuration_invalid` JSON. Hook events record ids, result classes, and a canonical Hook-set hash, not reasons, annotations, Tool arguments, or output content. Worker runtimes inherit the same Hook chain.

Persistent runtime state is workspace-local:

```text
.coding-agent/sessions.jsonl
.coding-agent/threads.jsonl
.coding-agent/thread-messages.jsonl
.coding-agent/context/<thread_id>.jsonl
.coding-agent/runtime-state/<thread_id>.json
.coding-agent/events.jsonl
.coding-agent/approvals.jsonl
.coding-agent/user-inputs.jsonl
```

Session/Thread files are append-only latest-snapshot logs. Context files contain immutable ordered blocks. The workspace event log remains global but each event sequence and runtime result is scoped to its Thread.

## Agent Profiles

Select the workspace profile in `.coding-agent/settings.toml`:

```toml
[agent]
profile = "plan"
```

Built-in profiles use the same ReAct runtime:

- `coding`: workspace, edit, execution, control, artifact, and worker-thread tools
- `plan`: workspace, control, and artifact tools
- `review`: workspace, control, and artifact tools
- `research`: workspace, control, artifact, and scratchpad-memory tools

The Coding profile can delegate through `spawn_worker_thread` followed by `run_worker_thread`. A worker executes synchronously with its own profile, versioned Skill context, append-only history, events, state, and turn budget, then returns a bounded observation to the parent. Worker tools cannot exceed the parent's configured visible-tool ceiling and cannot recursively manage other workers. `get_worker_messages` and `merge_worker_result` read both inbound tasks and outbound worker results.

The Research profile exposes scoped memory Tools:

- `write_memory`: append a scratchpad note or update the latest Thread/Session summary
- `search_memory`: bounded text/tag retrieval over authorized current scopes
- `get_memory`: exact authorized retrieval by memory id

Scratchpad and Thread summaries are isolated to the active Thread. Session summaries are shared only among Threads in the same Session. Search/get results enter model context as bounded Tool observations on demand; the harness does not prepend all memory to every request. Memory records are append-only latest snapshots in `.coding-agent/memory.jsonl` with stable ids, hashes, timestamps, tags, and scope identity.

Goal mode is explicit through the `goal` command. An Agent `finish` call requests evaluation but cannot satisfy criteria by repeating them in its final message. Plain criteria match bounded content from successful Tool observations. `fact:` criteria match exact derived facts such as:

```text
fact:tool:apply_patch:succeeded
fact:classification:test_passed
fact:purpose:test:passed
fact:path_changed:src/app.py
```

Missing evidence produces an append-only `goal_feedback` block and the same ReAct loop continues. Three consecutive finish attempts with no satisfied/missing criterion progress return `blocked` by default. Evidence and progress are reconstructed from the active Goal segment in ContextLedger, including after cross-process `answer` resume. New explicit Goal submission starts a new segment.

System, profile, and seven built-in Skill prompts are exact versioned package artifacts. Runtime aggregates the active Profile's Skill prompts into one pinned `developer` block beside pinned system/profile context. Compression never summarizes or replaces pinned blocks, and Projection retains all pinned instructions even if they exceed the configured ordinary-history budget. Existing Threads append the Skill block without rewriting history; a later incompatible bundle fails closed. `tools.visible = "all"` uses the selected profile menu; a list can only narrow it.

Profile identity is stored on `ThreadRecord` and remains fixed for that Thread. Use `thread create --profile ID` to start another trajectory with a different profile; changing workspace `agent.profile` affects only subsequently created default Threads.

## First-Run Credential Setup

No API keys are required for deterministic scripts or tests. To run the configured OpenAI adapter, first select it in workspace config, then store a credential, and invoke the same command without `--model-script`:

```bash
mkdir -p .coding-agent
printf '[model]\nprovider = "openai"\nmodel = "gpt-5.2"\n' > .coding-agent/settings.toml
printf "%s" "$OPENAI_API_KEY" | coding-agent-harness credentials set --workspace . --provider openai --secret-stdin
coding-agent-harness run --workspace . --message "inspect README and report risks"
coding-agent-harness goal --workspace . --message "make the requested change" --objective "tests pass" --criteria "make test passes"
```

`credentials set/status/clear` manages workspace-local provider secrets under `.coding-agent/credentials.json`. Status output reports only `configured` and `secret_ref`; it never prints secret values. `.coding-agent/credentials.json` is ignored by git and written with best-effort owner-only `0600` permissions. It is still a plaintext local file, not an encrypted keychain; local users or processes with sufficient filesystem access can read it. The minimal OpenAI provider adapter reads through this boundary when host wiring passes a `ModelCredentialStore`, without putting secrets in config snapshots, events, observations, telemetry, or artifacts.

Use `credentials status` to check configuration without revealing the value:

```bash
coding-agent-harness credentials status --workspace . --provider openai
```

Run `credentials set` again to update the stored value. Remove it explicitly when no longer needed:

```bash
coding-agent-harness credentials clear --workspace . --provider openai
```

This owner-restricted JSON store is a plaintext fallback, not an OS keychain or encrypted secret service. `--secret-stdin` keeps the value out of command arguments, but it may still be observable to sufficiently privileged local processes and remains on disk until cleared.

Expected provider setup failures exit with code `2` and write stable JSON to stderr. A missing OpenAI credential includes a content-free setup command with the literal token `WORKSPACE`; it never includes the actual path or secret. These errors omit exception messages, script contents, credentials, provider payloads, and context content.

## Security Boundaries

Governance runs before execution. Hidden tools are denied. Dangerous shell commands such as destructive recursive deletion are intercepted before execution. `SandboxPolicy` then enforces path, protected-read, command-shape, and timeout checks before local handlers touch files or spawn commands. Workspace path escapes and invalid command/timeout values become failed sandbox observations instead of uncaught execution errors.

Agent-facing `read_file`, `list_files`, and `rg_search` cannot read or expose `.coding-agent/credentials.json`; canonical checks also reject symlink aliases. Denial is recorded as a bounded `protected_path` sandbox observation without credential content. Credential setup/status/clear remain host CLI operations.

Risky calls can pause for approval. An `ApprovalSubmitted` input resumes the same thread with a new run id and preserves correlation to the blocked tool call. CLI approval state is stored in `.coding-agent/approvals.jsonl` so a later `approve` command can resume work across processes. Records move only through `pending -> approved -> consumed` or `pending -> denied`; dispatch consumes approval before side effects, and duplicate or terminal submissions are rejected without creating another Tool execution.

Worker-thread tools are scoped to the current parent thread. Sibling workers and primary threads cannot be messaged, closed, read, or merged through another parent.

Clarification calls can pause for user input. A `UserInputSubmitted` input resumes the same thread with a new run id and stores the answer in model-visible context. CLI pending questions are stored in `.coding-agent/user-inputs.jsonl`.

Runtime writes a lightweight current-state projection to `.coding-agent/runtime-state/<thread_id>.json`. The event log remains the source of truth; each state file is a resumability and inspection view for one Thread.
The projection records terminal states including `finished`, `blocked`, `cancelled`, `budget_exceeded`, and `model_error`.

Before each model call, runtime projects the append-only context ledger into model request messages and includes only the visible tool schemas in the provider-neutral request.
Model request messages carry stable block identity, content hashes, and an explicit safe subset of structured block metadata such as classifications, success state, truncation state, edit summaries, checkpoints, artifact summaries, goal ids, question ids, and summary coverage fields. Arbitrary block metadata is not copied into message metadata.
The event log records a slim `ModelRequestPrepared` diagnostic event with provider/model identity, cache, and count fields, not prompt text.
Tool observations appended to the context ledger preserve structured metadata such as classifications, edit summaries, success state, truncation state, and artifact reference summaries.

Automatic context compression is disabled by default. Enable it for CLI-created runtimes with:

```toml
[context]
max_tokens = 4000

[context.compression]
enabled = true
trigger_ratio = 0.8
target_ratio = 0.5
min_blocks = 2
prompt_id = "builtin.compression.context-summary"
prompt_version = "1"
```

The CLI validates these settings before model execution and constructs the policy and compressor over the same configured provider used by normal turns. Above the threshold, runtime summarizes a stable old prefix, applies deterministic secret-like redaction, appends a `summary_checkpoint`, places it before recent blocks in the projected window, and reuses it on later turns. Failed compression records safe `ContextCompressionFailed` and `model.compress` diagnostics and continues the normal model request.

For deterministic mock runs, a turn that triggers compression consumes `{"summary":"..."}` from the script immediately before that turn's normal `{"decision":...}` response. Built-in system, profile, and compression prompts are shipped as Python package data and resolve independently of the current working directory.

Cancellation is an ingress control request, not an agent-callable tool. A valid cancellation records `CancelRequested` and `RunCancelled`; a mismatched thread target records `CancelRejected`.

When a run exhausts `runtime.max_turns`, the harness records a `RunBudgetExceeded` event and returns `budget_exceeded`.

Replay invariant evaluation reads JSONL event facts without re-running tools, model retries, compression, Hooks, or Goal evaluation and can report malformed tool lifecycle, model request ordering, slim model/retry/decision/ingress/compression/Hook/Goal payloads, Goal lifecycle ordering, budget, or secret-like events. Use `replay --check` to emit a JSON report over the 15 invariant classes and a non-zero exit code when checks fail.
Hook event payload and lifecycle ordering are also replay-validated without re-running Hook code.
Golden trace commands snapshot only event type sequences and hashes, not raw payloads. `golden check` also runs replay invariants and returns a non-zero exit code when the trace or invariant checks fail.
Model response events carry request ids so replay can correlate successful responses to prepared model requests without storing response content.

Tool results are redacted before entering model-visible context. Large redacted results are truncated and stored as file-backed artifacts referenced by `ArtifactRef`.

Malformed model decisions become failed `decision` observations and `InvalidDecisionReceived` events, allowing the next turn to recover within the normal turn budget.

The decision parser performs one bounded local repair: top-level `{tool_name, args}` payloads are wrapped into the canonical decision shape and recorded with `DecisionRepaired`.

`ModelProviderFactory` creates the deterministic mock provider from normalized settings, creates the minimal OpenAI provider when explicit credentials are available, and fails closed for providers whose adapters or credentials are not configured.
The OpenAI protocol adapter preserves supported `system`, `developer`, `user`, and `assistant` roles and maps harness-only or unknown roles to `user` without changing provider-neutral context records.
Provider-neutral `ModelError` failures become failed `model` observations and `ModelErrorReceived` events after any configured retry policy is exhausted. Model calls write aggregate `model.complete` telemetry spans with safe request/provider/model identity and retry metadata. Failed model calls include safe error codes without the raw provider message.

## Known Limits

- Anthropic and other real provider adapters are deferred. The OpenAI adapter is minimal and non-streaming; adapter tests use fake transports, while an actual OpenAI CLI run requires network access.
- Provider retry is synchronous, has no jitter, and cannot currently be cancelled during sleep. A timeout after provider acceptance may produce duplicate billed generations; Tool side effects still execute only after one response succeeds.
- Provider fallback, profile/cost-aware model routing, circuit breakers, and cross-provider retry budgets are deferred.
- Runtime already depends on the provider-neutral `ModelProvider` port, and `ModelProviderFactory` is the host wiring boundary for provider adapters.
- Docker sandboxing is not implemented; the MVP uses a host-process `SandboxPolicy` boundary.
- `run_command` is still a host shell process. Deterministic risk classification intercepts known risky and unknown shapes, but allowlisted build/test tools execute workspace code and are not filesystem/network isolation. Container or OS process isolation is deferred.
- Full LSP-backed symbol indexing is deferred; `list_symbols` uses a deterministic Python AST index.
- File-backed scoped scratchpad and latest Thread/Session summaries are implemented; semantic ranking, embeddings, Vector/RAG, cross-Session long-term memory, and automatic background summarization are deferred.
- Web UI and remote MCP are deferred.
- Dynamic Skill/plugin loading, workspace-authored Skill trust, and Skill hot reload are deferred; built-in Skill prompt references are exact and package-owned.
- The MVP runtime is sequential and supports one tool call per turn.
- Worker execution is synchronous. Concurrent/background workers, nested workers, cancellation propagation, and direct CLI continuation of worker approval or user-input pauses are deferred.
- Workspace Hook config supports only bounded declarative built-in effects. Dynamic Python/shell Hooks, signed plugins, trust sandboxes, Hook subprocess timeouts, and hot reload are deferred.
- Session, Thread, and Context persistence uses append-only workspace-local files and assumes one writer per workspace. File locking, transactional cross-file recovery, and compaction are deferred.
- Approval consumption provides at-most-once dispatch only under that one-writer assumption. Concurrent CLI writers are not locked, and a crash after consumption may lose an uncertain Tool result rather than retry the side effect.
- Profiles are selected per Thread at creation time; mid-Thread profile switching is intentionally unsupported.
- Compression uses the normal turn provider. Separate compression model routing, streaming compression, and hierarchical summaries are deferred.
- Patch support handles legacy old/new replacement and deterministic unified diff hunks. Binary patches, renames, mode changes, and fuzzy matching are deferred.
- Goal evaluation is deterministic and observation-backed; semantic model judges, arbitrary verifier commands, temporal criteria, and external CI status adapters are deferred. Plain text criteria are weaker than exact `fact:` criteria.

## Distribution

The repository supports Python wheel/console installation and an application container. The image contains only package inputs and starts the Harness CLI by default.

```bash
docker build -t coding-agent-harness .
docker run --rm coding-agent-harness --help
docker run --rm \
  -v "$PWD:/workspace" \
  coding-agent-harness \
  config-check --workspace /workspace
```

The bind mount is writable by default. Agent-approved workspace edits and commands can modify the mounted host directory. Container packaging does not by itself provide a read-only workspace, disabled network, rootless execution, or a hardened seccomp profile; configure those controls when using the image with untrusted code.
