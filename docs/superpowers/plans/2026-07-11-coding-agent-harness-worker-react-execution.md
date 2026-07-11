# Worker ReAct Execution Implementation Plan

**Goal:** Execute bounded WorkerThread trajectories through the existing ReActRuntime and return their results through the unified Tool chain.

**Architecture:** Add `run_worker_thread` to the existing Tool/skill/dispatcher chain, keep ownership and state transitions in existing thread handlers, and add one thin runtime coordinator that constructs the existing runtime for a worker target.

## Task 1: Tool And Conversation Contracts

- [x] Add failing registry/skill/schema tests for `run_worker_thread`.
- [x] Add failing ThreadStore conversation replay tests for inbound and outbound messages.
- [x] Confirm red tests.
- [x] Add the Tool and skill projection through existing registries.
- [x] Add `list_conversation()` without changing inbox-compatible `list_messages()`.
- [x] Run tool/thread tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: define worker execution contracts`.

## Task 2: Worker Handler State Machine

- [x] Add failing tests for ownership, unknown/closed/running targets, empty task, and budget bounds.
- [x] Add failing success/failure status and message-direction tests using a stub worker executor.
- [x] Confirm red tests.
- [x] Add a narrow worker execution port and route it through `ExecutionDispatcher`.
- [x] Implement task message, running transition, result mapping, outbound message, and terminal status in `ThreadHandlers`.
- [x] Make get/merge consume the conversation view.
- [x] Run handler/dispatcher tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: coordinate worker execution state`.

## Task 3: Existing ReAct Runtime Adapter

- [x] Add failing integration tests for worker profile/context/event identity and parent continuation.
- [x] Add failing tests for hidden nested-worker tools and deterministic budget failure.
- [x] Add failing cross-runtime persistence test for a second worker run.
- [x] Confirm red tests.
- [x] Add `runtime/worker.py` as a thin adapter over an injected existing-runtime factory.
- [x] Compose worker profile, prompts, narrowed tools, ledger, state, stores, and budget in `ReActRuntime`.
- [x] Ensure the same model provider can deterministically serve parent and worker calls.
- [x] Run runtime/worker/replay tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: execute worker react threads`.

## Task 4: Documentation And Verification

- [x] Mark the design implemented.
- [x] Update SPEC/PLAN/README/AGENT_LOG with worker execution behavior and limits.
- [x] Add the deterministic worker mechanism to the documented extension-depth evidence.
- [x] Run focused tool/thread/handler/runtime/replay tests.
- [x] Run `make test`, `git diff --check`, incomplete-marker scan, and wheel smoke test.
- [x] Commit as `docs: record worker react execution`.
- [x] Audit a clean worktree.

