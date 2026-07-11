# Worker ReAct Execution Implementation Plan

**Goal:** Execute bounded WorkerThread trajectories through the existing ReActRuntime and return their results through the unified Tool chain.

**Architecture:** Add `run_worker_thread` to the existing Tool/skill/dispatcher chain, keep ownership and state transitions in existing thread handlers, and add one thin runtime coordinator that constructs the existing runtime for a worker target.

## Task 1: Tool And Conversation Contracts

- [ ] Add failing registry/skill/schema tests for `run_worker_thread`.
- [ ] Add failing ThreadStore conversation replay tests for inbound and outbound messages.
- [ ] Confirm red tests.
- [ ] Add the Tool and skill projection through existing registries.
- [ ] Add `list_conversation()` without changing inbox-compatible `list_messages()`.
- [ ] Run tool/thread tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: define worker execution contracts`.

## Task 2: Worker Handler State Machine

- [ ] Add failing tests for ownership, unknown/closed/running targets, empty task, and budget bounds.
- [ ] Add failing success/failure status and message-direction tests using a stub worker executor.
- [ ] Confirm red tests.
- [ ] Add a narrow worker execution port and route it through `ExecutionDispatcher`.
- [ ] Implement task message, running transition, result mapping, outbound message, and terminal status in `ThreadHandlers`.
- [ ] Make get/merge consume the conversation view.
- [ ] Run handler/dispatcher tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: coordinate worker execution state`.

## Task 3: Existing ReAct Runtime Adapter

- [ ] Add failing integration tests for worker profile/context/event identity and parent continuation.
- [ ] Add failing tests for hidden nested-worker tools and deterministic budget failure.
- [ ] Add failing cross-runtime persistence test for a second worker run.
- [ ] Confirm red tests.
- [ ] Add `runtime/worker.py` as a thin adapter over an injected existing-runtime factory.
- [ ] Compose worker profile, prompts, narrowed tools, ledger, state, stores, and budget in `ReActRuntime`.
- [ ] Ensure the same model provider can deterministically serve parent and worker calls.
- [ ] Run runtime/worker/replay tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: execute worker react threads`.

## Task 4: Documentation And Verification

- [ ] Mark the design implemented.
- [ ] Update SPEC/PLAN/README/AGENT_LOG with worker execution behavior and limits.
- [ ] Add the deterministic worker mechanism to the documented extension-depth evidence.
- [ ] Run focused tool/thread/handler/runtime/replay tests.
- [ ] Run `make test`, `git diff --check`, incomplete-marker scan, and wheel smoke test.
- [ ] Commit as `docs: record worker react execution`.
- [ ] Audit a clean worktree.

