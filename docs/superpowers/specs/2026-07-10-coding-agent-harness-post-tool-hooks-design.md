# Post Tool Hooks Design

Status: planned

Date: 2026-07-10

## Goal

Add the first concrete post-tool hook path to the existing governance responsibility chain.

The MVP already has `HookChain` inside `governance/` and uses it during policy evaluation through `before_tool_call`. This slice extends the same hook abstraction to `after_tool_call` so local deterministic hooks can observe completed tool execution and annotate the resulting observation.

## Architecture Decision

Do not create a new hook subsystem.

Post-tool hooks belong in the existing modules:

- `governance/policy.py` owns `HookChain`, `HookContext`, and `HookResult`.
- `runtime/react_runtime.py` owns the tool execution coordination point where raw results become observations.
- `events/` records hook outcomes through the existing event store.
- `tool_result/` continues to own raw-result-to-observation processing.

The execution chain remains:

```text
decision -> tools -> governance before hook -> execution -> tool_result -> governance after hook -> events/context
```

This preserves the project rule that `Tool` is the single agent-callable abstraction and hooks are governance extensions, not another way to execute tools.

## MVP Behavior

`after_tool_call` hooks run only after an approved tool call has executed and an `Observation` has been created.

For this slice, post hooks may:

- observe the resolved tool call
- inspect the current observation through `HookContext.metadata`
- return warnings and annotations
- have their results recorded in `PostHookEvaluated`
- add serialized hook results to `Observation.metadata["post_hook_results"]`

For this slice, post hooks must not:

- execute tools
- change the raw tool result
- change `Observation.ok`
- deny a call that already executed
- require approval retroactively

If a post hook raises an exception, `HookChain` converts it to a `HookResult(result="error")`. Post-hook errors are recorded but do not fail the completed tool call in the MVP, because the side effect may already have happened. Fail-closed behavior remains enforced by the existing `before_tool_call` path for high-risk tools.

## Event Contract

When post hooks are configured, runtime emits one event after `ObservationCreated`:

```text
PostHookEvaluated
```

Payload:

```json
{
  "tool_name": "read_file",
  "hook_results": [
    {
      "hook_id": "audit",
      "result": "annotate",
      "reason": "recorded",
      "warnings": [],
      "annotations": {"checked": true}
    }
  ]
}
```

If no hooks are configured, no `PostHookEvaluated` event is emitted. This keeps traces compact and avoids noisy empty events.

## Testing Plan

Add tests in `tests/unit/test_runtime_tool_chain.py`:

1. `after_tool_call` hook runs after observation creation and receives the observation metadata.
2. A post-hook exception is captured as an error result without failing the tool call.

Run the targeted tests first, then `make test`, then `git diff --check`.
