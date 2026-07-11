# Persistent Thread Runtime Implementation Plan

**Goal:** Persist Session, Thread, ThreadMessage, and ContextLedger state so CLI runs and resumes operate on the same user-manageable trajectory across processes.

**Architecture:** Extend existing stores with optional JSONL persistence, add one `ThreadLifecycleService` for cross-store rules, inject resolved targets into the existing ReAct runtime, and keep CLI as composition root.

## Task 1: Persistent Session And Thread Stores

- [x] Add failing store reconstruction tests for sessions, threads, statuses, active pointers, and messages.
- [x] Add failing deterministic id continuation and malformed-record tests.
- [x] Confirm red tests.
- [x] Add `reserve()` to `DeterministicIdProvider`.
- [x] Add optional append-only JSONL paths and load/persist logic to existing stores.
- [x] Add list/clear-active APIs without breaking in-memory construction.
- [x] Run session/thread tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: persist session and thread stores`.

## Task 2: Persistent Context Ledger

- [x] Add failing reload/append/hash/thread/sequence validation tests.
- [x] Add failing pinned-prefix reuse and incompatible-prefix tests.
- [x] Confirm red tests.
- [x] Add optional JSONL persistence and deterministic validation to `ContextLedger`.
- [x] Add a focused prefix compatibility API in `context/ledger.py` rather than CLI string inspection.
- [x] Run context/projection/compression tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: persist thread context ledgers`.

## Task 3: Thread Lifecycle Service

- [x] Add failing tests for workspace session bootstrap and active-thread resolution.
- [x] Add create/use/archive/list and worker-selection rejection tests.
- [x] Confirm reconstruction preserves target and immutable profile.
- [x] Confirm red tests.
- [x] Add `thread/service.py` with stable domain errors and cross-store invariants.
- [x] Export the service through `thread/__init__.py`.
- [x] Run lifecycle/store tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: add persistent thread lifecycle service`.

## Task 4: Runtime Target And Run Identity

- [x] Add failing tests for injected session/thread/store/ledger/state dependencies.
- [x] Add failing two-runtime run/request id continuation and thread-scoped event tests.
- [x] Add failing ToolCall correlation tests.
- [x] Confirm red tests.
- [x] Load existing ThreadRecord and ContextLedger without duplicating profile prefixes.
- [x] Emit initial `RunStarted`, derive run/request counters from thread events, and enrich ToolCall correlation.
- [x] Include session/run/turn identity in new event envelopes.
- [x] Filter every `RunResult.events` to the active thread.
- [x] Run runtime/event/replay tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: resume persistent thread runtime`.

## Task 5: Pending-Control Thread Correlation

- [x] Add failing approval/input persistence tests for session/thread/run fields and old-record compatibility.
- [x] Add failing cross-runtime approval/input resume tests on original context.
- [x] Confirm red tests.
- [x] Extend records and coordinator request methods with target identity.
- [x] Ensure runtime validates record/submission target before mutation.
- [x] Run governance/input/runtime tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: correlate pending controls to threads`.

## Task 6: CLI Target Assembly And Lifecycle Commands

- [x] Add failing assembly tests for default, explicit, archived, and profile-stable target resolution.
- [x] Add failing parser/process tests for session status and thread list/create/use/archive.
- [x] Add failing two-process run reuse, answer resume, and approval resume tests.
- [x] Confirm red tests.
- [x] Add workspace store/service helpers and per-thread context/state paths in CLI.
- [x] Add optional `--thread-id` to run/goal and target-aware approve/answer/cancel.
- [x] Include session/thread ids in run output.
- [x] Keep one provider/profile/context/runtime assembly path.
- [x] Run CLI/config/runtime tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: manage persistent CLI threads`.

## Task 7: Documentation And Final Verification

- [x] Mark design implemented after behavior passes.
- [x] Update SPEC/PLAN/README/AGENT_LOG and correct old resume claims.
- [x] Document persistence layout, lifecycle commands, profile immutability, and concurrency limits.
- [x] Mark completed plan steps.
- [x] Run focused store/context/lifecycle/runtime/control/CLI/replay tests.
- [x] Run `make test`, `git diff --check`, incomplete-marker scan, and wheel smoke test.
- [x] Record exact test count and commit sequence.
- [x] Commit as `docs: record persistent thread runtime`.
- [x] Audit clean worktree.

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
