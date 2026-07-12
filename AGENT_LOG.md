# Agent Log

## Course Process Index

This index maps the detailed chronological entries below to the course-required
process fields. Commit timestamps are authoritative Git author timestamps. A
`none` entry is intentional and does not imply unrecorded skill or subagent use.

| Timestamp | Task / Phase | Superpowers Skill | Key Prompt / Context | Subagent Output / Commit | Human Intervention | Lesson Learned |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-07-10T14:28:09+08:00 | Requirements and architecture brainstorming | `superpowers:brainstorming` | Convert the AI4SE Project A handout and the user's full Coding Agent concept into explicit scope. | `7234185`, then architecture records through `dbdf1ba`; no implementation subagent. | User rejected heavy DDD, mode-specific runtimes, parent/child Sessions, prompt-centric naming, and parallel Action/Tool abstractions. | One ReAct runtime, Session-managed Threads, append-only ContextLedger, opt-in Goal, and unified Tool make the system explainable and cache-oriented. |
| 2026-07-10T16:37:04+08:00 | SPEC/PLAN handoff | `superpowers:brainstorming` | Consolidate module records into course-ready SPEC, executable TDD PLAN, and process history before code. | `0a271dd`, `72a5f03`; no implementation subagent. | User required the complete prior design rather than a reduced MVP architecture. | Top-level documents must carry the authoritative architecture; detailed records support rather than replace them. |
| 2026-07-10T16:46:18+08:00 | PLAN Tasks 1-14 deterministic MVP | none (direct TDD) | Implement scaffold through ReAct loop, required demos, CLI/replay, and distribution skeleton using Mock LLM tests first. | `c3666a5` through `5a7b6d8`; no subagent output. | User required design -> failing test -> implementation -> verification for every feature. | A network-free Mock provider makes loop, governance, feedback, memory, and finish semantics independently testable. |
| 2026-07-10T17:26:09+08:00 | Unified Tool and governance responsibility chain | none (direct TDD) | Correct `capabilities/` drift, route one Tool abstraction through visibility, policy, approval, dispatch, result processing, events, and telemetry. | `837d18e`, `620302e`, `29a85ad` and subsequent focused commits. | User explicitly corrected AGENTS.md and required workspace/edit/execution to remain implementation domains behind ToolRegistry. | Responsibility Chain and Strategy patterns are useful only when they preserve one callable model rather than create parallel systems. |
| 2026-07-11T13:57:44+08:00 | Persistent Thread, Worker, profile, context, Skill, and memory hardening | none (direct TDD) | Make Session/Thread semantics, Worker ReAct execution, scoped memory, automatic compression, profiles, and pinned versioned Skill context work across CLI processes. | Representative completions: `50ceed3`, `c001710`; no subagent output. | User required Threads instead of child Sessions, explicit reuse, profile-injected modes, subagents, and append-only cache stability. | Persist identity and context at Thread boundaries; profiles and Workers should reuse the same runtime and governance chain. |
| 2026-07-11T14:26:58+08:00 | Evidence Goal Governor and provider retry | none (direct TDD) | Replace self-reported Goal success with Tool evidence and add provider-level retry without creating consumer-specific loops. | `adaa231`..`c58e70a`, `a939d84`..`8411174`; no subagent output. | User required Goal only when explicitly started and asked for full mainstream model/runtime behavior. | Optional supervision and provider resilience belong around one loop; evidence and adapter classification remain deterministic. |
| 2026-07-11T15:40:43+08:00 | Protected workspace reads | none (direct TDD) | Reproduce and close Agent-facing credential disclosure through read, listing, search fallback, symlink, and ContextLedger paths. | `1f2ff85`, `ae220e3`, `b8d65b0`; no subagent output. | User authorized implementation after reviewing the release gap audit. | Redaction is not authorization; canonical resource checks belong in SandboxPolicy and must cover every query path. |
| 2026-07-11T15:55:26+08:00 | One-shot approval state machine | none (direct TDD) | Prevent stale approval replay and duplicate side effects while preserving one approved-before-consume crash recovery path. | `abae845`, `de05414`, `43f6920`; no subagent output. | User authorized implementation of the identified P0 governance gaps. | `pending -> approved -> consumed` gives at-most-once dispatch under the documented single-writer assumption. |
| 2026-07-11T16:13:25+08:00 | Command risk Strategy | none (direct TDD) | Keep understood feedback automatic while requiring approval for destructive, network, publish, sensitive, composed, dynamic, malformed, and unknown commands. | `1b61576`, `68440cd`, `9ff8e4c`; no subagent output. | User prioritized software-engineering patterns without overdesign. | A focused injectable Strategy keeps Shell semantics out of policy orchestration and lets built-in risk run before Hooks. |
| 2026-07-11T16:25:02+08:00 | Release readiness | none (direct TDD) | Add installed CLI, safe Docker context/application entry point, container CI, and a runnable Mock Quick Start. | `06e4913`, `3f43146`, `2b784e7`; no subagent output. | User requested a project that is not only course-complete but runnable and usable. | Distribution assets need executable contracts; application packaging is not process isolation. |
| 2026-07-11T16:32:46+08:00 | Final process evidence and cold-start review | none (direct TDD) locally; independent reviewer separately | Add course-required process fields and obtain a context-free review using only SPEC, PLAN, and assignment requirements. | Design `849cf85`; independent reviewer id/output recorded in `docs/cold_start_validation.md`. | User required continued implementation through final completeness assessment. | Claims of independent validation need durable scope, reviewer identity, findings, and repository response. |
| 2026-07-12T12:18:03+08:00 | C27 final credential and delivery compliance | direct TDD plus worker delegation | Replace plaintext-default credentials and make mandatory README evidence explicit. | Worker `Gauss` (`019f547d-39dd-7cb2-8d6a-5c9bfd47b37f`) implemented the injectable Keyring core and deterministic tests; parent integrated CLI/docs. | User explicitly excluded WebUI and requested AI-written reflection; WebUI remains unmet and reflection remains reserved for student authorship. | Compliance audits must distinguish a present file from a satisfied mechanism, especially for encrypted credentials, process history, and deployment. |

## 2026-07-10

- Created top-level `SPEC.md`, `PLAN.md`, and `SPEC_PROCESS.md`.
- Started implementation on branch `codex/implement-harness-mvp`.
- Used TDD for each implementation task.
- Implemented scaffold, core contracts, event store, config/ingress, session/thread, tool registry, governance, execution, context, mock model, memory/goal, runtime, deterministic demos, and CLI/replay scaffolding.
- Verification after Task 13: `make test` passed with 30 tests.
- Verification after Task 14: `make test` passed with 32 tests.
- Corrected the formal module boundary from `capabilities/` to `tools/`.
- Added an explicit runtime-coordinated tool execution responsibility chain.
- Verification after responsibility-chain work: `make test` passed with 34 tests.
- Added handler-ref dispatch, profile-based visible tool menu projection, tool argument validation, and model-safe tool resolution/validation failure observations.
- Verification after tool-chain validation work: `make test` passed with 38 tests.
- Added deterministic HookChain and single-call ApprovalStore correlation.
- Verification after governance approval/hook work: `make test` passed with 44 tests.
- Corrected `AGENTS.md` to make `tools/` the single top-level tool abstraction and reject a parallel `Action`/`capabilities/` architecture.
- Added coordinator-level approval resume with stored `ToolCall` snapshots and correlated `ApprovalGranted` events.
- Verification after approval resume work: `make test` passed with 45 tests.
- Added MVP workspace service tool handlers for `list_files`, `rg_search`, `git_status`, and `git_diff_summary`, with compatibility aliases for the earlier names.
- Verification after workspace service tool work: `make test` passed with 46 tests.
- Added MVP edit tool support for `apply_patch`, file-backed checkpoints, `rollback_to_checkpoint`, and patch conflict reporting.
- Verification after edit tool work: `make test` passed with 49 tests.
- Added artifact-backed large tool-result handling through `ToolResultProcessor` and `FileArtifactStore`.
- Verification after artifact-backed result work: `make test` passed with 51 tests.
- Added MVP worker-thread tool handling for spawn, message send/read, and close through `ThreadHandlers` and `ThreadStore`.
- Verification after worker-thread tool work: `make test` passed with 53 tests.
- Added opt-in goal-mode finish evaluation with goal feedback context blocks and continuation until criteria are satisfied.
- Verification after goal finish evaluation work: `make test` passed with 55 tests.
- Added sidecar telemetry spans for the runtime-coordinated tool chain stages.
- Verification after telemetry span work: `make test` passed with 57 tests.
- Added `ApprovalSubmitted` ingress normalization and runtime same-thread/new-run approval resume.
- Verification after ingress approval resume work: `make test` passed with 59 tests.
- Aligned README, PLAN, SPEC status, REFLECTION, and design completion review with the implemented MVP state.
- Completed final deliverable audit updates for SPEC patch scope, Docker run instructions, and SPEC_PROCESS cold-start validation result.
- Added CLI `run`, `goal`, and `approve` commands backed by deterministic mock scripts and file-backed approval records.
- Verification after CLI end-to-end work: `make test` passed with 64 tests.
- Extended `apply_patch` to support deterministic unified diff hunks while preserving legacy old/new patches, checkpoint metadata, and atomic conflict behavior.
- Verification after unified-diff patch work: `make test` passed with 66 tests.
- Added `ask_user` runtime pause/resume through `UserInputSubmitted`, file-backed pending questions, context ledger answer blocks, CLI `answer`, and preserved goal supervision across input pauses.
- Verification after ask-user resume work: `make test` passed with 70 tests.
- Added provider-neutral `ModelRequest`, usage/cache metrics contracts, `ModelError`, `ModelProviderRegistry`, and runtime dependency on the `ModelProvider` port.
- Verification after model provider contract work: `make test` passed with 73 tests.
- Connected `write_memory` and `search_memory` to the unified tool execution chain through file-backed scratchpad memory.
- Verification after memory tool-chain work: `make test` passed with 75 tests.
- Added runtime state projection to `.coding-agent/runtime-state.json` as a derived resumability view over events and run results.
- Verification after runtime state projection work: `make test` passed with 76 tests.
- Injected `ConfigSnapshot` settings into CLI runtime construction for `runtime.max_turns` and `tools.visible`.
- Verification after config runtime injection work: `make test` passed with 79 tests.
- Added `workspace_summary` as a compact model-facing observation tool for file counts, representative paths, git status, and git diff summary.
- Verification after workspace summary tool work: `make test` passed with 81 tests.
- Added design draft for `update_plan` as the next control-tool capability, keeping plan state append-only and inside the unified tool lifecycle.
- Implemented `update_plan` as a control tool with deterministic plan validation and append-only plan observations.
- Verification after update-plan tool work: `make test` passed with 85 tests.
- Added design draft for `run_command` result classification in `tool_result/`, keeping `run_command` as the single execution tool.
- Implemented deterministic `run_command` result classification for test, lint, typecheck, build, command-not-found, permission, timeout, and generic command outcomes.
- Verification after command result classification work: `make test` passed with 89 tests.
- Added design draft for compact edit observations in `tool_result/`, using existing edit metadata instead of a new module.
- Implemented compact edit observations for `write_file`, `apply_patch`, and `rollback_to_checkpoint` with changed/restored paths and checkpoint metadata.
- Verification after edit observation work: `make test` passed with 93 tests.
- Added design draft for `run_command` timeout handling as a normal classified `RawToolResult`.
- Implemented `run_command` timeout handling so `TimeoutExpired` becomes a failed classified raw result and model-visible timeout observation.
- Verification after command timeout handling work: `make test` passed with 95 tests.
- Added design draft for basic tool argument type validation in the existing runtime tool-chain validator.
- Implemented MVP tool argument type validation for array, integer, boolean, object, and number schema types before governance.
- Verification after tool argument type validation work: `make test` passed with 99 tests.
- Added design draft for shallow tool argument enum validation in the existing runtime validator.
- Implemented shallow enum validation and constrained `run_command.purpose` to `test`, `lint`, `typecheck`, or `build`.
- Verification after tool argument enum validation work: `make test` passed with 102 tests.
- Added design draft for `read_artifact` and `list_artifacts` as unified artifact tools.
- Implemented file-backed artifact read/list storage APIs and unified `read_artifact`/`list_artifacts` tools.
- Verification after artifact tool work: `make test` passed with 105 tests.
- Added design draft for artifact boundary hardening and structured list metadata.
- Hardened artifact ids against path traversal and added structured `list_artifacts` metadata for ids and kinds.
- Verification after artifact boundary work: `make test` passed with 108 tests.
- Added design draft for `merge_worker_result` as a unified worker-thread result merge tool.
- Implemented `merge_worker_result` to summarize worker messages and append a result message to the current thread.
- Verification after worker result merge work: `make test` passed with 110 tests.
- Added design draft for post-tool HookChain execution in the existing governance/runtime responsibility chain.
- Implemented `after_tool_call` hook execution with observation metadata annotations and `PostHookEvaluated` events.
- Verification after post-tool hook work: `make test` passed with 112 tests.
- Added design draft for `list_worker_threads` as a read-only worker management tool in the existing thread tool path.
- Implemented `list_worker_threads` with parent-thread scoping, status filtering, dispatcher routing, and runtime coverage.
- Verification after worker listing work: `make test` passed with 114 tests.
- Added design draft for worker-thread boundary hardening in existing `ThreadHandlers`.
- Implemented ownership guards so send/read/close/merge reject sibling workers, primary threads, and unknown worker ids without side effects.
- Verification after worker boundary hardening: `make test` passed with 116 tests.
- Added design draft for explicit runtime budget-exhaustion events.
- Implemented `RunBudgetExceeded` emission when `max_turns` is exhausted in normal and goal-mode runs.
- Verification after runtime budget event work: `make test` passed with 118 tests.
- Added design draft for replay invariant evaluation in existing `eval/replay.py`.
- Implemented deterministic replay invariant reports for tool lifecycle order and `RunBudgetExceeded` payload shape.
- Verification after replay invariant work: `make test` passed with 121 tests.
- Added design draft for CLI `replay --check` as a thin wrapper around eval replay invariants.
- Implemented JSON replay invariant reports and failing exit codes for CLI replay checks.
- Verification after CLI replay check work: `make test` passed with 123 tests.
- Added design draft for append-only context summary checkpoints in the existing `context/` module.
- Implemented `append_summary_checkpoint` and projection support for dropping covered visible blocks from the model window.
- Verification after context summary checkpoint work: `make test` passed with 126 tests.
- Added design draft for version-aware prompt registry lookup.
- Implemented multi-version `PromptRegistry` indexing, exact/latest lookup, deterministic listing, and duplicate version rejection.
- Verification after prompt registry version work: `make test` passed with 129 tests.
- Added design draft for invalid decision observations at the decision/runtime boundary.
- Implemented runtime handling for `InvalidDecision` as failed `decision` observations with `InvalidDecisionReceived` events and context feedback.
- Verification after invalid decision observation work: `make test` passed with 131 tests.
- Added design draft for deterministic `tool_result/` redaction.
- Implemented bearer-token, environment-secret, and API-key redaction before observation truncation and artifact storage.
- Verification after tool-result redaction work: `make test` passed with 133 tests.
- Added design draft for secret-like event payload replay invariants.
- Implemented `secret_like_event_payload` checks in `eval/replay.py` and CLI `replay --check` reports without echoing secrets.
- Verification after event secret invariant work: `make test` passed with 135 tests.
- Added design draft for model usage/cache telemetry.
- Implemented `model.complete` telemetry spans carrying provider-neutral `ModelResponse.usage` and `ModelResponse.cache` fields.
- Verification after model telemetry work: `make test` passed with 136 tests.
- Added design draft for provider-neutral model error observations in the existing runtime/model boundary.
- Implemented runtime handling for `ModelError` as failed `model` observations with safe `ModelErrorReceived` events and context feedback.
- Verification after model error observation work: `make test` passed with 137 tests.
- Added design draft for `CancelRequested` as an external ingress control request rather than a tool.
- Implemented runtime cancellation with `CancelRequested`/`RunCancelled` events, `cancelled` state projection, rejection for mismatched thread ids, and CLI `cancel`.
- Verification after cancel request work: `make test` passed with 142 tests.
- Added design draft for deterministic bounded decision repair in the existing `decision/` module.
- Implemented `DecisionParser.parse_result()` with repair metadata and runtime `DecisionRepaired` events for top-level `{tool_name, args}` payloads.
- Verification after bounded decision repair work: `make test` passed with 144 tests.
- Added design draft for terminal runtime state projection.
- Implemented projection of `RunBudgetExceeded` and `ModelErrorReceived` to `budget_exceeded` and `model_error` state snapshots.
- Verification after terminal state projection work: `make test` passed with 146 tests.
- Added design draft for runtime model requests built from `ContextWindowProjection`.
- Implemented provider-neutral `ModelRequest` construction with context messages, visible tool schemas, cache prefix hash, token estimate, and projection diagnostics.
- Verification after runtime model request context work: `make test` passed with 147 tests.
- Added design draft for model error telemetry on the existing `model.complete` span path.
- Implemented safe `model.complete` telemetry spans for `ModelError` without recording raw provider messages.
- Verification after model error telemetry work: `make test` passed with 147 tests.
- Added design draft for replay-safe `ModelRequestPrepared` diagnostics.
- Implemented `ModelRequestPrepared` events with cache prefix hash, token estimate, selected block count, and tool schema count before provider calls.
- Verification after model request prepared event work: `make test` passed with 147 tests.
- Added design draft for model request ordering replay invariants.
- Implemented `model_request_order` invariant checks for `ModelRequestPrepared` before `ModelResponseReceived` or `ModelErrorReceived`.
- Verification after model request order invariant work: `make test` passed with 149 tests.
- Added design draft for `ModelRequestPrepared` payload-shape replay invariants.
- Implemented `model_request_prepared_payload` checks requiring slim cache/count fields and rejecting `messages`, `tool_schemas`, and `content`.
- Verification after model request payload invariant work: `make test` passed with 151 tests.
- Added design draft for slim tool lifecycle event payload replay invariants.
- Implemented `tool_event_payload` checks rejecting tool args, commands, content, stdout, and stderr in tool lifecycle events.
- Verification after tool event payload invariant work: `make test` passed with 153 tests.
- Added design draft for preserving tool observation metadata in append-only context.
- Implemented runtime helper for appending tool observations with metadata, success state, truncation state, and artifact reference summaries.
- Verification after tool observation ledger metadata work: `make test` passed with 153 tests.
- Added design draft for safe context block metadata in model request messages.
- Implemented runtime projection of block identity, content hashes, and allowlisted block metadata into provider-neutral model request messages without expanding replay event payloads.
- Verification after model request block metadata work: `make test` passed with 154 tests.
- Added design draft for configured model identity in provider-neutral model requests.
- Implemented explicit runtime model provider/model ids and CLI injection from `ConfigSnapshot` model settings.
- Verification after configured model identity work: `make test` passed with 156 tests.
- Added design draft for model telemetry identity metadata.
- Implemented request/provider/model identity metadata on `model.complete` telemetry spans without recording prompt or provider payload content.
- Verification after model telemetry identity work: `make test` passed with 156 tests.
- Added design draft for provider/model identity in replay-safe `ModelRequestPrepared` events.
- Implemented prepared-request identity payload fields and replay invariant validation without expanding events to prompt content or tool schemas.
- Verification after prepared-request identity work: `make test` passed with 158 tests.
- Added design draft for correlating successful model responses to prepared requests.
- Implemented `ModelResponseReceived.request_id` and replay request-id matching for model responses and errors.
- Verification after model response request correlation work: `make test` passed with 160 tests.
- Added design draft for slim model response/error event payload replay invariants.
- Implemented `model_event_payload` checks rejecting model content, messages, raw provider payloads, raw errors, prompts, stdout, and stderr in model lifecycle events.
- Verification after model event payload invariant work: `make test` passed with 162 tests.
- Added design draft for slim decision event payload replay invariants.
- Implemented `decision_event_payload` checks rejecting raw decisions, tool calls, arguments, prompts, model content, stdout, and stderr in decision lifecycle events.
- Verification after decision event payload invariant work: `make test` passed with 165 tests.
- Added design draft for slim ingress/control event payload replay invariants.
- Implemented `ingress_event_payload` checks and converted `UserInputRequired`/`GoalSubmitted` runtime events to preview/count payloads.
- Verification after ingress/control event payload invariant work: `make test` passed with 168 tests.
- Added design draft for declarative skill manifests as profile-driven projections into existing tool names.
- Implemented `SkillManifest`, `SkillRegistry`, built-in skill manifests, and profile skill projections without adding a second capability system.
- Verification after skill manifest projection work: `make test` passed with 172 tests.
- Added design draft for `ModelProviderFactory` as the settings-to-provider host wiring boundary.
- Implemented deterministic mock provider construction and fail-closed errors for unconfigured real provider adapters without echoing secret-like settings.
- Verification after model provider factory work: `make test` passed with 176 tests.
- Added design draft for host-process execution sandbox policy.
- Implemented `SandboxPolicy`/`SandboxViolation` and connected workspace handlers to return sandbox-classified failed tool results for path, command, and timeout violations.
- Verification after execution sandbox policy work: `make test` passed with 181 tests.
- Added design draft for a lightweight workspace symbol index.
- Implemented Python AST `SymbolIndex` and exposed `list_symbols` through the unified tool chain and workspace navigation skill.
- Verification after workspace symbol index work: `make test` passed with 187 tests.
- Added design draft for named golden trace creation and regression checks.
- Implemented `GoldenTraceStore` plus CLI `golden create`/`golden check`, comparing event type sequences and replay invariants without storing raw event payloads.
- Verification after golden trace evaluation work: `make test` passed with 194 tests.
- Added design draft for a workspace-local model credential store as the safe boundary before real provider adapters.
- Implemented `ModelCredentialStore` plus CLI `credentials set/status/clear`, keeping raw secrets out of config snapshots, events, observations, telemetry, and CLI status output.
- Verification after model credential store work: `make test` passed with 199 tests.
- Added design draft for a minimal OpenAI provider adapter in `model/`, keeping OpenAI request and response shapes out of `runtime/`.
- Implemented `OpenAIModelProvider` with Responses API payload mapping, function-call normalization, safe provider errors, credential-store factory wiring, and fake-transport tests.
- Verification after OpenAI provider adapter work: `make test` passed with 206 tests.
- Added and accepted the automatic context compression design and implementation plan, keeping policy/protocol logic in `context/` and orchestration in `runtime/`.
- Implemented deterministic stable-prefix selection, provider-neutral model compression, versioned compression prompt, append-only checkpoint projection, safe failure fallback, retry suppression, `model.compress` telemetry, disabled-by-default config, and replay-safe compression event invariants.
- Verification after automatic context compression work: `make test` passed with 237 tests.
- Post-implementation review extracted shared secret redaction into `tool_result/redaction.py`, applied it before checkpoint hashing/persistence, and corrected recompression coverage metadata to include every covered block id.
- Verification after context-compression review hardening: `make test` passed with 239 tests.
- Added and accepted the provider-aware CLI wiring design and implementation plan, keeping config as the sole provider source and runtime provider-neutral.
- Added OpenAI protocol-boundary role normalization, mapping harness-only and unknown roles to `user` while preserving supported public roles.
- Replaced script-only CLI assembly with one provider-aware path for `run`, `goal`, and `answer`; mock mode requires scripts, OpenAI mode uses workspace credentials, and conflicting inputs fail before provider construction.
- Added stable JSON setup errors with exit code `2` and process tests proving stored credentials are not disclosed. All provider construction and OpenAI transport tests remain network-free.
- Verification after provider-aware CLI wiring: `make test` passed with 255 tests.
- Added and accepted the CLI context compression wiring design, assigning package loading to `prompts/` and settings translation to the existing CLI composition root.
- Moved built-in prompt artifacts into package data, added CWD-independent `PromptRegistry.load_builtin()`, and verified all three Markdown templates inside a built wheel.
- Added fail-closed context/compression settings translation with exact prompt version and kind validation over the already selected provider.
- Wired `context.max_tokens` and optional compression dependencies into the shared `run`/`goal`/`answer` runtime path, with deterministic checkpoint and safe CLI error tests.
- Verification after CLI context compression wiring: `make test` passed with 274 tests.
- Added and accepted the agent profile runtime wiring design, keeping profile registry in `agent/`, tool projection in `skills/`, prompt artifacts in `prompts/`, and composition in CLI.
- Added executable Coding, Plan, Review, and Research profiles with exact packaged prompt references and CWD-independent artifacts.
- Added config-driven profile composition, safe prompt/profile/tool validation, and profile menus that explicit `tools.visible` lists can only narrow.
- Injected pinned system/profile context into the shared ReAct runtime, projected system/developer roles, and recorded safe profile/template identity in model requests, events, and telemetry.
- Hardened context compression so pinned profile prefixes are never summarized or removed by checkpoints, preserving append-only cache stability.
- Verification after agent profile runtime wiring: `make test` passed with 303 tests.
- Added and accepted the persistent Thread runtime design and implementation plan, extending existing stores and adding only `ThreadLifecycleService` for cross-store lifecycle rules.
- Added append-only latest-snapshot Session/Thread/ThreadMessage persistence, deterministic id continuation, and corruption-safe reconstruction.
- Added per-Thread append-only ContextLedger persistence, pinned-prefix compatibility checks, and per-Thread runtime-state projection paths.
- Added explicit runtime Session/Thread targets, continued run/request/tool correlation, thread-scoped result events, and persisted pending-control target identity with legacy-record compatibility.
- Added CLI `session status` and `thread list/create/use/archive`, optional run/goal targets, immutable per-Thread profile assembly, and target-aware answer/approve/cancel resume.
- Verified cross-process context reuse, archived-thread handling, pending-control mismatch rejection, and profile stability with mock providers.
- Final verification after persistent Thread runtime: `make test` passed with 335 tests; `git diff --check` and wheel construction passed.
- Persistent Thread runtime commits:
  - `5a3be35` persist session and thread stores
  - `e075e71` persist thread context ledgers
  - `c88aa8f` add persistent thread lifecycle service
  - `08e0dcb` resume persistent thread runtime
  - `31ed26e` correlate pending controls to threads
  - `da70cdc` manage persistent CLI threads
- Added and accepted the Worker ReAct execution design and plan, preserving one runtime and one Tool abstraction.
- Added `run_worker_thread` to the worker skill, bidirectional Thread conversation queries, deterministic worker ownership/status/budget transitions, and bounded result messages.
- Added `runtime/worker.py` as a thin adapter that invokes the existing `ReActRuntime` on a WorkerThread target rather than implementing another agent loop.
- Composed immutable worker profiles, pinned prompts, per-Worker context/state/events, continued run ids, parent visibility ceilings, and hidden nested-worker tools.
- Persisted terminal `finish` messages in ContextLedger so resumed primary and Worker Threads retain their prior final responses.
- Verified parent-to-worker-to-parent execution, nested-worker denial, budget feedback, replay invariants, and cross-runtime Worker context continuation with mock providers.
- Final verification after Worker ReAct execution: `make test` passed with 356 tests.
- Worker ReAct execution commits:
  - `9098786` define worker execution contracts
  - `bf4819e` coordinate worker execution state
  - `5cf0cc5` execute worker react threads
- Added and accepted the declarative Hook runtime design and plan, keeping execution in governance and avoiding a generic plugin system.
- Added bounded `HookSpec`, canonical Hook-set hashing, deterministic ordered matching, and a compiler that rejects unknown tools, effects, fields, duplicates, invalid types, and oversized content.
- Injected HookChain through CLI and ReActRuntime, inherited it in Worker runtimes, and preserved built-in dangerous-command precedence.
- Added slim `PreHookEvaluated`/`PostHookEvaluated` events, namespaced post-observation annotations, stable policy event classifications, and safe malformed-config CLI errors.
- Added offline `hook_event_payload` and `hook_lifecycle_order` replay invariants without Hook execution.
- Verified configured deny, approval, post annotation, no-match behavior, Worker inheritance, safe errors, and real trace replay with mock providers.
- Final verification after declarative Hook runtime: `make test` passed with 393 tests.
- Declarative Hook runtime commits:
  - `35e3f2c` compile declarative governance hooks
  - `64b17cd` record governed hook execution
  - `de19597` configure workspace governance hooks
  - `b7d589c` validate hook replay events
- Added and accepted the scoped summary memory design and plan, separating append-only storage from Session/Thread authorization in a focused `MemoryService`.
- Upgraded MemoryRecord with deterministic ids, scope identity, hashes, timestamps, tags, source, metadata, schema version, latest-snapshot replay, corruption checks, and legacy loading.
- Implemented Thread-isolated scratchpads, latest Thread/Session summary upserts, Session sharing, exact-get authorization, bounded newest-first text/tag retrieval, and indistinguishable foreign/unknown ids.
- Added structured `write_memory`/`search_memory` schemas and `get_memory` through the existing Tool, governance, dispatcher, observation, and ContextLedger chain.
- Composed one MemoryService per primary/Worker runtime target and verified Worker scratchpad isolation with shared Session summaries.
- Verified cross-process summary updates, cross-Thread retrieval boundaries, bounded CLI search, memory-content-free events, and replay-safe traces.
- Fixed generic observation metadata merging so domain retrieval truncation and ToolResultProcessor content truncation are represented separately.
- Final verification after scoped summary memory: `make test` passed with 417 tests.
- Scoped summary memory commits:
  - `912c850` structure persistent memory records
  - `cf31291` enforce scoped summary memory
  - `759276c` expose scoped memory tools
  - `de44465` persist scoped memory across cli runs
- Added and accepted the versioned Skill context design and plan, retaining one Tool abstraction and one ReActRuntime.
- Added exact `<template-id>@<version>` prompt reference resolution and immutable deterministic SkillContext aggregation in existing Prompt/Skill registries.
- Packaged seven built-in Skill prompts and added safe CLI bootstrap failures for missing, malformed, and wrong-kind Skill references.
- Injected one aggregate pinned Skill block into primary and Worker ContextLedgers with developer-role projection and content-free hash diagnostics.
- Added append-only migration for old two-block Thread prefixes and fail-closed detection for changed existing Skill bundles.
- Changed ContextWindow projection to order every pinned block before ordinary history and retain all pinned instructions even when they exceed the ordinary-history token budget.
- Verified Worker Skill context remains subordinate to the parent visible-Tool ceiling and cannot restore nested Worker management.
- Final verification after versioned Skill context: `make test` passed with 432 tests.
- Versioned Skill context commits:
  - `7a92a3f` resolve versioned skill context
  - `9269454` package built-in skill context
  - `21f6b1c` inject pinned skill context
  - `680caba` inject worker skill context
  - `7649b3e` preserve pinned context over budget
- Added and accepted the evidence-driven Goal Governor design and plan, adding only `goal/evaluator.py` as a justified strategy boundary.
- Added deterministic Goal evidence values and evaluation over successful observation text plus exact Tool, classification, purpose, and changed-path facts.
- Replaced final-message substring acceptance with validated immutable GoalSpec, rich GoalDecision, bounded feedback, progress signatures, and a default three-attempt stagnation threshold.
- Persisted safe Tool identity on observation blocks and reconstructed Goal evidence/progress from the latest explicit Goal segment in ContextLedger.
- Verified new explicit Goal submissions reset evidence while cross-process `ask_user`/`answer` resume preserves prior evidence.
- Added GoalBlocked runtime-state projection and content-free Goal payload/lifecycle replay invariants, increasing the deterministic suite from 12 to 14 checks.
- Added safe CLI `goal_spec_invalid` bootstrap handling without traceback or provider/model execution.
- Final verification after evidence-driven Goal supervision: `make test` passed with 462 tests.
- Evidence-driven Goal Governor commits:
  - `4f470f3` evaluate deterministic goal evidence
  - `f4f4c58` govern goal evidence progress
  - `95559ad` supervise goals from ledger evidence
  - `2cfa647` validate goal supervision traces
  - `f5b0d6e` reject invalid goal specs safely
  - `9adad4b` remove goal objective event previews
- Added and accepted the provider retry design and plan, choosing one Model-domain Decorator/Strategy instead of Runtime, compression, or Worker retry loops.
- Extended ModelError with bounded adapter-owned retry classification and Decorator-owned safe summary metadata.
- Added deterministic retry policy, exact request reuse, injected sleeper tests, transient recovery, permanent-failure bypass, and bounded exhaustion.
- Classified OpenAI 408/409/429/5xx, timeout, network, ordinary 4xx, and invalid response paths with bounded numeric Retry-After handling.
- Added disabled-by-default `[model.retry]` settings and one ModelProviderFactory composition path for mock and real providers.
- Projected safe retry summaries through normal model observations/events/telemetry, context compression, and the existing Worker ReAct runtime.
- Added deterministic `model_error` Mock script injection for offline CLI failure/recovery demos.
- Added `model_retry_event_payload` plus nested compression-summary validation, increasing replay from 14 to 15 invariant classes.
- Final verification after provider retry: `make test` passed with 499 tests.
- Provider retry commits:
  - `81a7c1d` retry transient model failures
  - `e1ce0a3` configure provider retry policy
  - `9dfad72` observe provider retry outcomes
  - `f24ceda` validate provider retry traces
- Added the protected workspace-read design and TDD plan in the existing execution boundary rather than creating a new security module.
- Reproduced five failing tests proving direct, symlink-alias, ripgrep/fallback, and ReAct ContextLedger credential disclosure paths.
- Added canonical `SandboxPolicy` protected-read classification and applied it to `read_file`, `list_files`, and both `rg_search` implementations.
- Documented that credential storage is owner-restricted plaintext and that direct workspace path rules do not sandbox the host shell command runner.
- Final verification after protected workspace reads: `make test` passed with 504 tests; wheel and CLI ContextLedger disclosure smoke tests passed.
- Added the one-shot approval state-machine design and TDD plan in the existing governance approval module.
- Confirmed Store contract failure first, then confirmed three Runtime/CLI duplicate-execution failures after the Store became strict.
- Implemented typed one-way approval transitions and pre-dispatch consumption, preserving one recovery from an approved-but-not-consumed record.
- Added unit, Runtime, and cross-process CLI tests proving duplicate submissions create only one `ToolExecutionStarted` event and one side effect.
- Final verification after one-shot approvals: `make test` passed with 506 tests; duplicate CLI, replay, and wheel smoke tests passed.
- Added the command-risk Strategy design after auditing existing `run_command` fixtures and preserving automatic objective-feedback commands.
- Confirmed the standalone classifier was absent, then reproduced four policy/runtime failures where network, dynamic, and unknown commands bypassed approval.
- Implemented immutable content-free risk assessments, quote-aware shell composition detection, ordered command/subcommand rules, conservative unknown-command approval, and explicit read/feedback allowlists.
- Injected `CommandRiskStrategy` into `ExecutionPolicy` before Hooks and updated old dynamic-code fixtures to use safe `python -m pytest` feedback shapes.
- Final verification after command-risk classification: `make test` passed with 543 tests; risky/safe CLI, replay, and wheel smoke tests passed.
- Added the release-readiness design and reproduced four failing distribution-asset contracts plus an incomplete Quick Start contract.
- Added an installed console entry point, explicit package-only Docker copies, credential/runtime-state `.dockerignore`, application image entry point, and GitLab container build job.
- Added a complete offline Mock Quick Start, mounted-container invocation, and accurate bind-mount/process-isolation warnings.
- Updated Reflection to recognize the implemented minimal OpenAI adapter and distinguish application packaging from Docker sandboxing.
- Final release-readiness verification: `make test` passed with 548 tests; an isolated wheel/venv exposed the console command and completed the documented Mock Quick Start plus replay.
- Local Docker build parsed the hardened Dockerfile and safe context but could not fetch `python:3.11-slim` metadata because the Docker Hub connection was reset; GitLab `container-build` now provides the networked build gate.
- Independent cold-start review correctly found that the fixed two-response feedback demo proved sequencing but not causal action change.
- Replaced the fixed feedback demo with an ObservationAwareProvider that chooses `finish` only after seeing the classified failed Tool observation in its second request.
- Independent review also found that the real-provider first-run error was safe but not actionable.
- Added a secret-free installed-CLI setup command to missing OpenAI credential errors and documented set/update/status/clear plus the owner-only plaintext fallback risk.
- Context-free reviewer `019f504e-f26f-71f0-8a63-6ddd2bea8c36` returned initial `BLOCKED`: top-level PLAN was stale, feedback proof was predetermined, process timing conflicted, and first-run credentials were incomplete.
- Added authoritative Current Tasks C1-C14 with all required task fields, causal feedback proof, corrected process timing, and credential guidance; preserved historical plan sections as non-authoritative evidence.
- First re-review resolved all initial blockers but found C8 Worker execution depended circularly on the C9 core Runtime. Split C8 into Worker foundations and C9 into one Runtime plus Worker execution; removed C12's test filter.
- Final same-scope independent cold-start verdict: `PASS`; reviewer explicitly did not inspect implementation or tests.
- Preliminary course audit mapped every hard requirement to repository evidence; `make test` passed with 554 tests and the focused course set passed with 55 tests.
- Final wheel verification initially used malformed temporary TOML and exposed an untested raw `TOMLDecodeError` traceback in CLI bootstrap.
- Added typed `ConfigLoadError`, safe `configuration_invalid` CLI JSON, and unit/process tests proving malformed secret-like settings do not disclose source or parser details.
- Final verification after the discovered config-bootstrap fix: `make test` passed with 556 tests; isolated wheel credential remediation, malformed-config, Mock Quick Start, and replay smoke tests passed.
- Final implementation commits on `codex/implement-harness-mvp`:
  - `c3666a5` scaffold package and test entry point
  - `1534710` core contracts
  - `a8a8cd5` event store
  - `447109e` config and ingress
  - `a05e93d` session and thread stores
  - `f2eec11` tool registry
  - `c4a4d34` governance policy
  - `8b9b48c` execution and observations
  - `bd38c1c` context and prompt registry
  - `f47e703` mock model and decision parser
  - `05124cc` memory and goal governor
  - `ec6f5e1` sequential ReAct runtime
  - `5be5db2` deterministic mechanism demos
  - `75df522` CLI, replay, telemetry, and final docs
- Replaced the English operational README with a Chinese-first project guide covering the system boundary, architecture, domain model, module responsibilities, engineering patterns, implemented mechanisms, course-requirement mapping, installation, startup, configuration, credentials, security, distribution, and known limits.
- Updated the README distribution contracts first and confirmed both Chinese documentation assertions failed before rewriting the document.
- Verified the Chinese README with `tests/unit/test_distribution_assets.py` (6 passed), the complete deterministic suite (556 passed), and a source-tree Mock Quick Start followed by replay validation over all 15 invariant classes.
- Added and accepted the TUI design and Current Task C15 before implementation, preserving the single-Runtime and unified Tool boundaries.
- Confirmed the TDD baseline failed because `coding_agent_harness.tui` did not exist, then implemented a typed workspace backend, Textual application, and `tui` CLI command.
- Added Thread navigation/create/archive, persisted Context history, Run/Goal composer modes, approval/answer continuation, background Runtime execution, stable error notifications, and bounded display content.
- Textual pilot tests cover 120x36, 80x30, and 80x24 terminals, including narrow approval controls, short-layout visibility, busy-state responsiveness, Goal submission, modal Thread creation, and unexpected-exception suppression.
- Direct Rich SVG browser inspection found and resolved wrapped Thread buttons, hidden compact-screen approvals, and 24-line Composer crowding.
- Built and installed an isolated Wheel with Textual dependencies, verified installed `tui --help`, and started the installed application in a pseudo-terminal.
- Final TUI verification: 17 new deterministic tests, including read-only Worker inspection; `make test` passed with 573 tests.
- Reworked the functionally complete three-column TUI after user review because it resembled a dashboard rather than Codex CLI.
- Replaced persistent sidebars with one chronological transcript, compact Thread/Profile/Model status, bottom Composer, inline approval controls, a modal Thread picker, and local `/threads`, `/new`, `/archive`, `/mode`, and `/help` commands.
- Added the installed `little_code` console entry point; no arguments use `Path.cwd()` while `--workspace` and `--model-script` remain available.
- Built a fresh Wheel and launched `little_code` from an unrelated temporary directory, proving current-directory workspace discovery. Final suite: 576 passed.
- Added and accepted Current Task C16 plus the OpenAI-compatible relay design before implementation.
- Confirmed 13 missing-behavior failures for compatible protocol construction, Chat Completions normalization, configuration rejection, and CLI credential remediation.
- Extended the existing OpenAI adapter with `chat_completions` and `responses` strategies, custom base URL/model/timeout settings, provider-aware errors, and compatible credential lookup.
- Added strict relay URL/protocol/model/timeout validation, empty-tool-call compatibility, usage/cache normalization, and an offline local HTTP relay Runtime test.
- Final OpenAI-compatible verification: `make test` passed with 595 tests.
- Revised the TUI ownership model after review: user conversations now map to
  Sessions, `/new` creates a Session, `/resume` activates a prior Session, and
  Primary/Worker Thread lifecycle stays internal to Runtime and lifecycle services.
- Replaced visible Thread buttons, picker, archive controls, and Run/Goal select
  with a slash-command palette, `/agents`, `/skills`, `/resume`, `/compact`,
  `/new`, `/mode`, and `/help`; Enter sends and Shift+Enter inserts a newline.
- Added a real Runtime manual-compaction entry point reusing CompressionPolicy,
  ModelContextCompressor, events, telemetry, and append-only SummaryCheckpoint.
- Verified the final command palette visually at 120x36 and 80x24, corrected
  command clipping, and passed the complete deterministic suite with 603 tests.
- Added and accepted Current Task C17 for opt-in OpenAI SSE streaming before
  implementation, preserving the provider-neutral Runtime boundary.
- Added `StreamingModelProvider`, SSE transport parsing, Responses and Chat
  stream assemblers, strict `model.stream` configuration, and bounded stream
  diagnostics without persisting delta content.
- Wired ordered text deltas through Runtime and TUI while retaining final-only
  Decision parsing and Tool dispatch. Streaming retry stops after the first
  externally observed delta to prevent duplicate output.
- Verified both protocols with fake transports, a real local HTTP SSE relay,
  partial Tool JSON rejection, retry behavior, Runtime telemetry, and live TUI
  projection. Final `make test`: 612 passed.
- Added and accepted Current Task C18 for global user configuration. Settings
  now merge defaults < global < workspace < explicit overrides; project rules
  remain workspace-local.
- Added explicit `credentials --global` lifecycle and workspace-over-global
  credential fallback without copying secrets between scopes. Test runs force
  an isolated global directory through `LITTLE_CODE_CONFIG_HOME`.
- Verified a fresh workspace can construct its real Provider using only global
  settings and credentials. Final `make test`: 617 passed.
- Added an explicit global-settings plaintext API-key fallback. ConfigLoader
  strips `model.api_key` before snapshot/hash construction, workspace settings
  reject the field, and CredentialStore reads it only from the user-level file.
- Documented the plaintext threat model and manual clear behavior. Final
  `make test`: 619 passed.
- Diagnosed a real `njusehub.info` stream failure: later Chat Completions
  tool-call deltas sent an empty function name, which incorrectly overwrote
  the initial `workspace_summary` name. Empty name fragments are now ignored;
  a real relay request normalized successfully and the suite remains at 619
  passed.
- Added and accepted Current Tasks C19-C23 after repeated real-provider
  `dianping` runs exposed navigation, context, protocol-history, completion,
  and scoped-read defects that deterministic happy-path tests had missed.
- Removed the redundant `workspace_summary` Tool from Registry, dispatcher,
  handler, Skill projection, current docs, and tests. Strengthened `list_files`
  and `rg_search` noise filtering for IDE, Maven cache, build output, macOS
  metadata, stress-result bundles, logs, and binaries; prioritized manifests
  and README files without introducing another summary abstraction.
- Added bounded TUI `Thinking`, ToolCall, and Tool-result progress projection.
  Provider reasoning deltas are typed separately; Runtime previews are
  secret-redacted and explicitly truncated, while full results remain in the
  existing Observation/Artifact path.
- Reworked ContextWindow selection to preserve pinned instructions, the active
  user anchor, and the newest feedback suffix. Raised the default context budget
  to 200,000 estimated tokens and the product Turn limit to 50.
- Added a deterministic per-Run repeated ToolCall signature guard. Identical
  calls are blocked before dispatcher execution and produce model-visible
  `repeated_tool_call` feedback with slim replay events.
- Added append-only provider-neutral `model_tool_call` blocks correlated to
  Tool observations. Chat Completions now receives native
  `assistant.tool_calls -> role=tool` history and Responses receives native
  `function_call -> function_call_output` items.
- Corrected completion semantics: normal ReAct menus hide `finish` and ordinary
  model text becomes `final_message` without Tool dispatch. Explicit Goal mode
  alone exposes `finish` for GoalGovernor evaluation; old Mock finish envelopes
  remain a no-dispatch compatibility input.
- Implemented 1-based inclusive `read_file(start,end)` ranges and relative
  `rg_search(path)` scope. This fixed real loops caused by repeatedly returning
  the first 4,000 characters or searching the entire repository.
- Real relay verification used clean Sessions `workspace-session-0004` through
  `workspace-session-0007`. The final run on `workspace-thread-0007` reached
  natural `RunFinished` at Turn 50 with no finish Tool execution, no repeated
  calls, three scoped file listings, and 46 distinct file/range reads covering
  README, Maven modules, startup/configuration, controllers, services,
  listeners, Lua scripts, cache/login/reconciliation/reliable-message code,
  SQL, and risk paths. It produced a complete Chinese architecture and risk
  report.
- Final deterministic verification after the real-run fixes: `make test`
  passed with 632 tests.
- Added Current Task C24 after user review found that separate Thinking and
  progress buffers reordered later reasoning ahead of ToolCalls, persisted
  Tool observations bypassed live preview limits, and transcript redraws did
  not explicitly preserve the newest viewport.
- Replaced separate reasoning/text/progress buffers with one arrival-ordered
  live timeline. Adjacent same-kind stream deltas coalesce, while Tool
  boundaries create distinct entries, so sequences such as Thinking ->
  ToolCall -> Thinking -> ToolResult -> answer render faithfully.
- Projected persisted `model_tool_call` and Observation blocks as ordered
  ToolCall/ToolResult history entries. Applied 800-character call previews and
  1,200-character result previews with `[preview truncated]` markers to both
  live and refreshed history.
- Added explicit RichLog `scroll_end` after every transcript render and
  deterministic tests for interleaved ordering, persisted result truncation,
  and `scroll_y == max_scroll_y` on long histories.
- Final verification after chronological TUI work: focused TUI tests passed
  with 25 tests and `make test` passed with 634 tests.
- Added Current Task C25 after approval and `ask_user` testing exposed two
  parallel resume semantics: approval execution returned without re-entering
  ReAct, while user answers were appended as unrelated user context.
- Unified human resume around ToolCall/ToolResult correlation. Approved calls
  execute once, denied calls return `approval_denied`, and `ask_user` answers
  return `user_answer`; each path preserves optional Goal metadata and resumes
  the same ReAct loop in a new Run.
- Limited Rich Markdown rendering to persisted and streaming Agent answer text.
  Thinking, ToolCall arguments, and ToolResult previews remain literal and keep
  their existing ordering, truncation, and auto-scroll behavior.
- Final verification after tool-native human resume and Markdown rendering:
  focused runtime, CLI, and TUI tests passed with 143 tests; `make test` passed
  with 638 tests.
- Added Current Task C26 for a GitHub-native CI/CD path while preserving the
  assignment-required GitLab `unit-test` job.
- Added a Python 3.11/3.12 test matrix, wheel/sdist build with installed-command
  smoke checks, and Docker Buildx verification. Successful `main`/`v*` pushes
  publish to GHCR; `v*` tags also create a GitHub Release with Python artifacts.
  Pull requests receive read-only build verification and no publishing token.
- Local distribution verification parsed the workflow YAML, built wheel/sdist,
  and smoke-tested both installed commands in a clean virtual environment.
  The local Docker build reached base-image resolution but Docker Hub reset the
  connection; GitHub Actions remains the authoritative container build run.
- Final deterministic verification after GitHub CI/CD assets: distribution
  tests passed with 9 tests and `make test` passed with 639 tests.
- GitHub run `29158923564` passed both Python jobs, package build/smoke,
  container build, and GHCR publication; the tag-only Release job skipped as
  designed. Upgraded checkout/setup-python actions to their Node 24 releases
  after the run surfaced Node 20 deprecation annotations.
- A follow-up run showed the same annotation for artifact and Docker Actions;
  upgraded their remaining Node 20 major versions before final validation.
- C27 replaced the default plaintext credential file with an injectable OS
  Keyring store. Worker `Gauss` implemented the isolated core/tests; parent
  review added stable secret-free backend failures, workspace Hash namespaces,
  CLI secure defaults, and explicit-only plaintext compatibility.
- Added exact README delivery sections, module directory map, dependency
  license attribution, `.env` ignores, and honest process evidence for the
  still-unmet WebUI and student-authored reflection requirements.
- Final local verification before review: credential/provider/CLI integration
  passed with 168 focused tests and `make test` passed with 647 tests.
- Stage-one compliance reviewer `Jason` found that argparse's default `False`
  masked the environment plaintext opt-in and that process evidence claimed PR
  completion too early. Added an isolated Null-Keyring subprocess regression,
  fixed the parser precedence, and marked PR/CI evidence pending until real.
- Stage-two quality reviewer `Confucius` found ambiguous cross-backend clear
  semantics, an undocumented public API break, unsafe default workspace
  namespace, missing Factory error translation, and missing secure CLI
  integration coverage. Added backend-qualified references and `--keyring`,
  versioned/migrated the API as `0.2.0`, required workspace namespaces,
  translated failures to `ModelError`, and injected a Fake Keyring at the CLI
  construction boundary. Focused remediation verification passed 186 tests.
- Quality re-review found one remaining empty-namespace alias; a red test proved
  `""` collapsed to the global default. Workspace stores now reject both absent
  and empty namespaces before backend access.
- Stage-one compliance review and stage-two code/security review both reached
  final PASS after remediation. Final local verification passed `make test`
  with 654 tests, built wheel/sdist `0.2.0`, and smoke-tested both installed
  commands in an isolated virtual environment. Reachable-history high-confidence
  credential scanning found no non-test matches.
- Pushed `codex/final-delivery-compliance` and opened GitHub PR #1 with worker,
  reviewer, human-integration, verification, and known-unmet-item disclosure.
- Initial PR CI failed only in two missing-credential subprocess tests because
  clean GitHub runners have no Secret Service while the development host does.
  Forced those tests to the Null Keyring backend so they deterministically test
  missing credentials rather than host keyring availability; production still
  fails closed with `credential_store_unavailable` when no secure backend exists.
