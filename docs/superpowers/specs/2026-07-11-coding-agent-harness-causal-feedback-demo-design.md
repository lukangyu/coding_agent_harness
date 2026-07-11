# Coding Agent Harness Causal Feedback Demo Design

Status: implemented

Date: 2026-07-11

## Problem

The required feedback demo currently uses a fixed two-response Mock script:

```text
run failing command -> finish
```

The runtime does feed the failed observation into the next model request, but
the predetermined second response would be `finish` even if feedback were
missing. The demo therefore proves sequencing, not that feedback changes the
next ToolCall as required by the course.

## Decision

Strengthen only the deterministic integration demo. Add a test-local
`ObservationAwareProvider` implementing the existing `ModelProvider` port:

1. first request returns a failing test ToolCall;
2. second request inspects model-visible messages for the classified failed Tool
   observation;
3. it returns `finish` only when that evidence is present;
4. without evidence it returns a distinct non-finish sentinel ToolCall.

The test asserts that the provider observed feedback, the second selected action
is `finish`, and the final message matches. Removing the runtime's observation
append/projection behavior must make the demo fail.

No production module or second runtime loop is needed. The Provider is a test
double for causal verification.

## Evidence Contract

The provider checks structured and bounded request evidence:

- message metadata source is `tool_result`;
- metadata classification is `test_failed`;
- message content includes the failed test target.

It does not inspect event logs or runtime internals, because the behavior being
proved is model-visible feedback affecting the next decision.

## Verification

```bash
pytest tests/integration/test_required_demos.py -q
```

All required demos remain offline and credential-free.
