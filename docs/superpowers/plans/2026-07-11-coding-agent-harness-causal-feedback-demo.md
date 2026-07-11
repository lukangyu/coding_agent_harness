# Coding Agent Harness Causal Feedback Demo Implementation Plan

Design: `docs/superpowers/specs/2026-07-11-coding-agent-harness-causal-feedback-demo-design.md`

## Task 1: Observation-Aware Provider Demo

Goal: prove the failed observation causally selects the next ToolCall.

Files:

- Modify: `tests/integration/test_required_demos.py`
- Modify: `PLAN.md`
- Modify: `SPEC.md`
- Modify: `AGENT_LOG.md`

Failing test first:

- require a provider flag showing the second request contained classified Tool
  feedback; the fixed Mock script cannot provide this causal evidence.

Implementation notes:

- Use only the existing `ModelProvider`/`ModelResponse` contracts.
- Return `finish` only when the second request contains the expected failure.
- Keep the test network-free.

Dependencies: existing ReAct feedback loop and context projection.

Parallel: no; this updates the authoritative required demo.

- [ ] Confirm the stronger causal assertion is absent/fails first.
- [ ] Implement observation-aware test provider and assertions.
- [ ] Update top-level SPEC/PLAN description.
- [ ] Run focused/full tests and commit.
- [ ] Audit a clean worktree.
