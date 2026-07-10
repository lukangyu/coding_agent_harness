# Coding Agent Harness Terminal State Projection Design

Date: 2026-07-11

## Problem

The runtime can now return terminal statuses such as `budget_exceeded`, `model_error`, and `cancelled`. `RuntimeStateStore` already projects `RunCancelled` as `cancelled`, but it does not project `RunBudgetExceeded` or `ModelErrorReceived`. After those runs, `.coding-agent/runtime-state.json` may remain `running`, which weakens CLI inspection and resumability semantics.

## Design

Extend the existing `runtime/state.py` projection. Do not add a new module.

`RuntimeStateStore.project()` will treat these event types as terminal states:

- `RunFinished` -> `finished`
- `RunCancelled` -> `cancelled`
- `RunBudgetExceeded` -> `budget_exceeded`
- `ModelErrorReceived` -> `model_error`

Each terminal state clears pending approval and pending question ids. `RunFinished` still carries `final_message`; failure-like terminal states leave `final_message=None`.

## Boundaries

- `runtime/state.py` owns the projection logic.
- `runtime/react_runtime.py` already emits the required events and should not duplicate state logic.
- `events/` remains append-only and unchanged.

## Testing

Add tests first:

- unit projection test for `RunBudgetExceeded`
- unit projection test for `ModelErrorReceived`
- integration assertion that runtime writes `budget_exceeded` to `.coding-agent/runtime-state.json`
- integration assertion that runtime writes `model_error` to `.coding-agent/runtime-state.json`

Then run targeted tests, full `make test`, and `git diff --check`.
