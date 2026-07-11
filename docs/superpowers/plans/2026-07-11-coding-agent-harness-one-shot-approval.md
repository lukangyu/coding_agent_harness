# Coding Agent Harness One-Shot Approval Implementation Plan

Design: `docs/superpowers/specs/2026-07-11-coding-agent-harness-one-shot-approval-design.md`

## Task 1: ApprovalStore State Machine

Goal: make approval transitions deterministic, persistent, and one-way.

Files:

- Modify: `src/coding_agent_harness/governance/approval.py`
- Modify: `tests/unit/test_approval_store.py`

Implementation notes:

- Add typed `ApprovalTransitionError`.
- Guard grant/deny transitions.
- Add `approved -> consumed` claim.
- Preserve legacy record loading.

Failing test first:

- repeated grant/deny and repeated consume must fail without state changes.

Verification:

```bash
pytest tests/unit/test_approval_store.py -q
```

Dependencies: existing file-backed ApprovalStore.

Parallel: no; Task 2 consumes the state contract.

- [ ] Confirm state-transition tests fail first.
- [ ] Implement minimal persistent state machine.

## Task 2: Runtime One-Shot Resume

Goal: reject terminal approval submissions and consume before Tool dispatch.

Files:

- Modify: `src/coding_agent_harness/runtime/react_runtime.py`
- Modify: `tests/unit/test_runtime_tool_chain.py`
- Modify: `tests/integration/test_react_runtime.py`
- Modify: `tests/integration/test_cli_replay.py`

Implementation notes:

- Validate terminal status before allocating a new Run.
- Permit one recovery from persisted `approved` state.
- Consume immediately before approved execution.
- Emit bounded rejection metadata.

Failing test first:

- duplicate Runtime and cross-process CLI approval must produce one side effect.

Verification:

```bash
pytest tests/unit/test_runtime_tool_chain.py tests/integration/test_react_runtime.py tests/integration/test_cli_replay.py -q
```

Dependencies: Task 1.

Parallel: no; Runtime and CLI exercise one persisted lifecycle.

- [ ] Confirm duplicate execution tests fail first.
- [ ] Implement minimal Runtime/coordinator enforcement.

## Task 3: Documentation And Verification

Goal: record the state machine, limits, and final evidence.

Files:

- Modify: `SPEC.md`
- Modify: `PLAN.md`
- Modify: `README.md`
- Modify: `AGENT_LOG.md`
- Modify: this plan and its design record

Verification:

```bash
make test
git diff --check
```

Dependencies: Tasks 1-2.

Parallel: no.

- [ ] Mark design implemented and update top-level docs.
- [ ] Run focused/full tests, CLI duplicate smoke, and wheel smoke.
- [ ] Commit implementation and documentation.
- [ ] Audit a clean worktree.
