# Evidence-Driven Goal Governor Implementation Plan

**Goal:** Require deterministic successful Tool evidence for Goal completion and stop repeated no-progress finish attempts safely.

**Architecture:** Add one Goal-domain evaluator strategy, keep continuation policy in GoalGovernor, reconstruct evidence/progress from the append-only ContextLedger, and retain the single ReAct runtime.

## Task 1: Evidence Evaluator

- [x] Add failing tests for successful/failed observation filtering, plain criteria, and exact typed facts.
- [x] Add failing tests for deterministic evidence hashes, bounded inputs, classifications, purposes, and changed paths.
- [x] Confirm red tests.
- [x] Add `goal/evaluator.py` with immutable evidence values, Protocol, and deterministic evaluator.
- [x] Keep evaluation side-effect-free and independent of runtime/context modules.
- [x] Run Goal evaluator tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: evaluate deterministic goal evidence`.

## Task 2: Goal Decision And Stagnation Policy

- [x] Add failing GoalSpec validation and rich GoalDecision tests.
- [x] Add failing tests proving final-message claims are insufficient, partial progress is reported, and no-progress blocks at threshold.
- [x] Add failing tests proving criterion progress resets repeat count.
- [x] Confirm red tests.
- [x] Extend existing `GoalGovernor` with evaluator injection, bounded feedback, progress signatures, and repeat policy.
- [x] Preserve explicit opt-in behavior and compatible string criteria.
- [x] Run Governor tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: govern goal evidence progress`.

## Task 3: Append-Only Runtime Integration

- [x] Add failing runtime tests for observation-backed success, rejected self-report, partial progress, and blocked threshold.
- [x] Add failing tests for active Goal segment reconstruction and `ask_user` resume evidence retention.
- [x] Confirm red tests.
- [x] Persist safe Tool identity on observation blocks and reconstruct Goal evidence/progress from ContextLedger.
- [x] Emit bounded feedback blocks and return blocked without `RunFinished` when threshold is reached.
- [x] Preserve normal-run finish behavior unchanged.
- [x] Run runtime/CLI Goal tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: supervise goals from ledger evidence`.

## Task 4: State And Replay Safety

- [ ] Add failing state-projection test for GoalBlocked.
- [ ] Add failing replay tests for Goal event payload shape and lifecycle order.
- [ ] Confirm red tests.
- [ ] Project GoalBlocked to blocked runtime state.
- [ ] Add content-free Goal events and offline replay invariants without rerunning evaluation.
- [ ] Verify real Goal traces pass replay and raw criteria/final/feedback content is absent from events.
- [ ] Run state/replay/integration tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: validate goal supervision traces`.

## Task 5: Documentation And Verification

- [ ] Mark design implemented.
- [ ] Update SPEC/PLAN/README/AGENT_LOG with evidence, progress, blocking, replay, and limits.
- [ ] Run focused Goal/evaluator/runtime/CLI/state/replay tests.
- [ ] Run `make test`, `git diff --check`, incomplete-marker scan, and wheel smoke test.
- [ ] Commit as `docs: record evidence goal governor`.
- [ ] Audit a clean worktree.
