# Replay Invariants Design

Status: planned

Date: 2026-07-10

## Goal

Add deterministic replay invariant checks to the existing `eval/` module.

The harness already stores JSONL events and `eval.replay_events()` can read them without executing tools. The missing piece is a small evaluator that turns replay into an auditable result: which invariants were checked, which failed, and where.

## Architecture Decision

Extend the existing `eval/replay.py` file. Do not add a new eval framework.

Responsibilities:

- `events/` stores and replays event facts.
- `eval/` reads those facts and checks deterministic invariants.
- `runtime/`, `execution/`, and `governance/` are not imported by invariant checks.

This preserves replay safety:

```text
JSONL events -> eval/replay.py -> ReplayInvariantReport
```

No tool handlers, model providers, or runtime loops are invoked.

## MVP API

Add:

```python
evaluate_replay_invariants(path) -> ReplayInvariantReport
```

Report fields:

```python
ok: bool
checked_invariant_count: int
failed_invariant_count: int
failures: list[ReplayInvariantFailure]
```

Failure fields:

```python
invariant_id: str
event_sequence: int | None
message: str
```

## Invariants

### tool_lifecycle_order

For each thread, `ToolExecutionStarted` must not occur before a successful policy approval fact in the same thread.

Allowed approval facts:

- `PolicyEvaluated` with `decision == "approved"`
- `ApprovalGranted`

This catches malformed traces where execution appears before governance.

### budget_exceeded_payload

Every `RunBudgetExceeded` event must include:

- `budget_type == "turns"`
- integer `limit >= 0`
- integer `turns_completed >= 0`
- `turns_completed <= limit`

This catches malformed budget events that cannot support replay/eval reasoning.

## Testing Plan

Add unit tests for:

1. A valid trace passes invariants.
2. A trace with `ToolExecutionStarted` before policy approval fails `tool_lifecycle_order`.
3. A malformed `RunBudgetExceeded` payload fails `budget_exceeded_payload`.

## Deferred

- golden trace comparison
- CLI `replay --check`
- cross-thread worker lifecycle invariants
- goal-mode-only goal evaluation invariant
- context projection replay
