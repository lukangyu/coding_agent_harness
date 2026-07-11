# Coding Agent Harness One-Shot Approval Design

Status: implemented

Date: 2026-07-11

## Problem

`ApprovalStore.grant()` and `deny()` currently replace any existing status, and
Runtime accepts an already approved record again. Replaying the same
`ApprovalSubmitted` input therefore executes the stored ToolCall repeatedly.
This violates the stale-approval threat model and makes approval a reusable
capability rather than authorization for one invocation.

## Decision

Keep approval lifecycle ownership in the existing `governance/approval.py`
module. Add a deterministic one-way state machine:

```text
pending  -> approved -> consumed
pending  -> denied
```

- `grant()` accepts only `pending`.
- `deny()` accepts only `pending`.
- `consume()` accepts only `approved` and runs immediately before dispatch.
- every other transition fails with a typed `ApprovalTransitionError` carrying
  stable approval id, current status, and requested transition.

No new module or generic workflow engine is needed. Approval lifecycle is a
small domain state machine, while Runtime remains the ingress coordinator and
ToolExecutionCoordinator remains the dispatch boundary.

## Resume Semantics

An approved submission behaves as follows:

1. Runtime validates approval identity and target Session/Thread.
2. A `pending` record transitions to `approved`.
3. A previously `approved` record may resume once. This covers a process crash
   after persisting approval but before dispatch claim.
4. ToolExecutionCoordinator validates the stored ToolCall, transitions the
   record to `consumed`, emits `ApprovalGranted`, and dispatches.
5. `consumed` or `denied` records produce `ApprovalRejected` and no new Run,
   Tool execution, observation, or side effect.

Consumption occurs before side effects, providing at-most-once behavior under
the repository's existing one-writer-per-workspace assumption. A crash after
consumption may lose the result but must not retry an uncertain side effect.
Cross-process locking and transactional multi-file recovery remain deferred.

## Denial Semantics

A pending non-approved submission transitions to `denied`. Repeated denial,
later approval, or cancellation of the terminal record is rejected without
changing the stored decision.

## Events And Safety

- accepted ingress retains existing `ApprovalSubmitted`, `ThreadResumed`,
  `RunStarted`, and `ApprovalGranted` events;
- stale or terminal records emit bounded `ApprovalRejected` with approval id,
  current status, and stable reason code;
- rejection does not include Tool arguments, command text, provider content, or
  credential data;
- replay does not execute approval transitions or Tools.

## Deterministic Tests

Tests prove:

1. Store transitions are one-way and survive reload;
2. consumption is required before approved dispatch;
3. repeating the same Runtime/CLI approval executes the Tool exactly once;
4. approving a denied or consumed record is rejected;
5. cross-Thread target checks remain unchanged;
6. event payloads remain replay-safe.

## Deferred

- file locking for concurrent CLI writers;
- approval expiry and policy-version invalidation;
- transactional recovery after a consumed command crashes;
- bulk approvals or reusable capability grants.
