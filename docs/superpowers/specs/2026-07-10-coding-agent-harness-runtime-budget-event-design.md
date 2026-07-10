# Runtime Budget Event Design

Status: planned

Date: 2026-07-10

## Goal

Make supervisor budget exhaustion explicit in the event log.

`ReActRuntime` already enforces `max_turns` by returning `RunResult(status="budget_exceeded")` after the loop exhausts all allowed turns. The missing piece is an event fact that explains why the run stopped. Without that event, replay and eval can see the tool trace but cannot distinguish a deliberate supervisor stop from an unclassified runtime failure.

## Architecture Decision

Keep this in `runtime/react_runtime.py`.

Do not introduce a new `Supervisor` class for this slice:

- the runtime already owns the sequential loop
- `max_turns` is already a runtime constructor setting
- events are already emitted through `ReActRuntime._event`

This is a small completion of the existing runtime responsibility:

```text
TurnCoordinator loop -> supervisor limit check -> RunBudgetExceeded event -> RunResult
```

## Event Contract

When the loop exits because `max_turns` is exhausted, emit:

```text
RunBudgetExceeded
```

Payload:

```json
{
  "budget_type": "turns",
  "limit": 1,
  "turns_completed": 1,
  "reason": "max_turns reached"
}
```

The event is emitted before `_finish_result`, so the runtime state projection can include it as the last event sequence.

## Behavior

The runtime status remains:

```text
budget_exceeded
```

No model call is made after the budget is exhausted.

Goal mode uses the same event when repeated unsatisfied finish attempts consume the turn budget.

## Tests

Add integration tests in `tests/integration/test_react_runtime.py`:

1. A normal run with `max_turns=1` records `RunBudgetExceeded` with turn budget metadata.
2. Goal mode records the same event when the goal remains unsatisfied until the turn budget is exhausted.

Existing CLI `max_turns` behavior should continue to pass.

## Deferred

- token budget enforcement
- cost budget enforcement
- separate Supervisor class
- model retry budget accounting
- worker-thread budget aggregation
