# Invalid Decision Observation Design

Status: planned

Date: 2026-07-10

## Goal

Turn malformed model decisions into deterministic observations instead of uncaught runtime exceptions.

The decision parser already validates response shape and raises `InvalidDecision`. The runtime currently calls the parser directly inside the ReAct loop, so malformed model output can crash the run. The SPEC requires invalid decision observations, which means the harness should record the failure as a model-visible feedback signal and continue within the existing turn budget.

## Architecture Decision

Keep this in the existing `runtime/` and `decision/` boundary.

- `decision/` owns parsing and validation.
- `runtime/` owns loop control, event emission, ledger append, and deciding whether to continue.
- `tool_result/` is not involved because no tool executed.
- `model/` is not involved because provider adapters should not know decision schema policy.

No new repair module is added in this slice.

## Behavior

When `DecisionParser.parse()` raises `InvalidDecision`:

1. Runtime emits:

```text
InvalidDecisionReceived
```

with payload:

```json
{
  "response_id": "mock-response-0001",
  "reason": "decision.tool_name is required"
}
```

2. Runtime appends an `Observation`:

```text
tool_name = "decision"
ok = false
content = "invalid decision: decision.tool_name is required"
metadata = {
  "response_id": "...",
  "classification": "invalid_decision"
}
```

3. Runtime appends the observation content to the `ContextLedger`.
4. Runtime continues to the next turn if budget remains.
5. If the budget is exhausted, normal `RunBudgetExceeded` behavior applies.

## Why Observation Instead Of Exception

Invalid decisions are model behavior, not harness crashes. Treating them as observations makes the feedback loop explicit and replayable:

```text
bad model output -> invalid decision observation -> next model turn can recover
```

## Testing Plan

Add integration tests in `tests/integration/test_react_runtime.py`:

1. Runtime recovers from one invalid decision and finishes on the next valid decision.
2. Runtime records `InvalidDecisionReceived`, appends an observation, and includes ledger feedback.
3. If every turn is invalid, runtime returns `budget_exceeded` and emits `RunBudgetExceeded`.

## Deferred

- structured repair prompts
- multiple repair attempts within one turn
- provider-specific JSON repair
- model re-ask without consuming a turn
