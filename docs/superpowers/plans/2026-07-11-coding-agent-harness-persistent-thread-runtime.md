# Persistent Thread Runtime Implementation Plan

**Goal:** Persist Session, Thread, ThreadMessage, and ContextLedger state so CLI runs and resumes operate on the same user-manageable trajectory across processes.

**Architecture:** Extend existing stores with optional JSONL persistence, add one `ThreadLifecycleService` for cross-store rules, inject resolved targets into the existing ReAct runtime, and keep CLI as composition root.

## Task 1: Persistent Session And Thread Stores

- [ ] Add failing store reconstruction tests for sessions, threads, statuses, active pointers, and messages.
- [ ] Add failing deterministic id continuation and malformed-record tests.
- [ ] Confirm red tests.
- [ ] Add `reserve()` to `DeterministicIdProvider`.
- [ ] Add optional append-only JSONL paths and load/persist logic to existing stores.
- [ ] Add list/clear-active APIs without breaking in-memory construction.
- [ ] Run session/thread tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: persist session and thread stores`.

## Task 2: Persistent Context Ledger

- [ ] Add failing reload/append/hash/thread/sequence validation tests.
- [ ] Add failing pinned-prefix reuse and incompatible-prefix tests.
- [ ] Confirm red tests.
- [ ] Add optional JSONL persistence and deterministic validation to `ContextLedger`.
- [ ] Add a focused prefix compatibility API in `context/ledger.py` rather than CLI string inspection.
- [ ] Run context/projection/compression tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: persist thread context ledgers`.

## Task 3: Thread Lifecycle Service

- [ ] Add failing tests for workspace session bootstrap and active-thread resolution.
- [ ] Add create/use/archive/list and worker-selection rejection tests.
- [ ] Confirm reconstruction preserves target and immutable profile.
- [ ] Confirm red tests.
- [ ] Add `thread/service.py` with stable domain errors and cross-store invariants.
- [ ] Export the service through `thread/__init__.py`.
- [ ] Run lifecycle/store tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: add persistent thread lifecycle service`.

## Task 4: Runtime Target And Run Identity

- [ ] Add failing tests for injected session/thread/store/ledger/state dependencies.
- [ ] Add failing two-runtime run/request id continuation and thread-scoped event tests.
- [ ] Add failing ToolCall correlation tests.
- [ ] Confirm red tests.
- [ ] Load existing ThreadRecord and ContextLedger without duplicating profile prefixes.
- [ ] Emit initial `RunStarted`, derive run/request counters from thread events, and enrich ToolCall correlation.
- [ ] Include session/run/turn identity in new event envelopes.
- [ ] Filter every `RunResult.events` to the active thread.
- [ ] Run runtime/event/replay tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: resume persistent thread runtime`.

## Task 5: Pending-Control Thread Correlation

- [ ] Add failing approval/input persistence tests for session/thread/run fields and old-record compatibility.
- [ ] Add failing cross-runtime approval/input resume tests on original context.
- [ ] Confirm red tests.
- [ ] Extend records and coordinator request methods with target identity.
- [ ] Ensure runtime validates record/submission target before mutation.
- [ ] Run governance/input/runtime tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: correlate pending controls to threads`.

## Task 6: CLI Target Assembly And Lifecycle Commands

- [ ] Add failing assembly tests for default, explicit, archived, and profile-stable target resolution.
- [ ] Add failing parser/process tests for session status and thread list/create/use/archive.
- [ ] Add failing two-process run reuse, answer resume, and approval resume tests.
- [ ] Confirm red tests.
- [ ] Add workspace store/service helpers and per-thread context/state paths in CLI.
- [ ] Add optional `--thread-id` to run/goal and target-aware approve/answer/cancel.
- [ ] Include session/thread ids in run output.
- [ ] Keep one provider/profile/context/runtime assembly path.
- [ ] Run CLI/config/runtime tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: manage persistent CLI threads`.

## Task 7: Documentation And Final Verification

- [ ] Mark design implemented after behavior passes.
- [ ] Update SPEC/PLAN/README/AGENT_LOG and correct old resume claims.
- [ ] Document persistence layout, lifecycle commands, profile immutability, and concurrency limits.
- [ ] Mark completed plan steps.
- [ ] Run focused store/context/lifecycle/runtime/control/CLI/replay tests.
- [ ] Run `make test`, `git diff --check`, incomplete-marker scan, and wheel smoke test.
- [ ] Record exact test count and commit sequence.
- [ ] Commit as `docs: record persistent thread runtime`.
- [ ] Audit clean worktree.

## Verification Commands

```bash
pytest tests/unit/test_session_thread.py tests/unit/test_context_projection.py tests/unit/test_config_ingress.py \
  tests/unit/test_governance_policy.py tests/unit/test_eval_replay.py \
  tests/integration/test_react_runtime.py tests/integration/test_cli_replay.py -q
make test
git diff --check
python -m pip wheel . --no-deps --wheel-dir /tmp/coding-agent-thread-wheel
rg -n "T[B]D|T[O]DO|place[h]older|^- \[ \]" \
  docs/superpowers/specs/2026-07-11-coding-agent-harness-persistent-thread-runtime-design.md \
  docs/superpowers/plans/2026-07-11-coding-agent-harness-persistent-thread-runtime.md
```
