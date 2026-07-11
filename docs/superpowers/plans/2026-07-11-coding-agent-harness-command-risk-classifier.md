# Coding Agent Harness Command Risk Classifier Implementation Plan

Design: `docs/superpowers/specs/2026-07-11-coding-agent-harness-command-risk-classifier-design.md`

## Task 1: Classifier Contract And Rules

Goal: classify command shape deterministically without execution or raw-command
retention.

Files:

- Create: `src/coding_agent_harness/governance/command_risk.py`
- Create: `tests/unit/test_command_risk.py`

Implementation notes:

- Use an immutable assessment value.
- Respect quoting while detecting active shell composition.
- Apply high-risk rules before safe read/feedback shapes.
- Unknown and malformed commands fail closed to approval.

Failing test first:

- risk matrix and safe-shape table fail because the Strategy is absent.

Verification:

```bash
pytest tests/unit/test_command_risk.py -q
```

Dependencies: none.

Parallel: no; Task 2 consumes this exact contract.

- [ ] Confirm classifier tests fail first.
- [ ] Implement the minimal deterministic classifier.

## Task 2: ExecutionPolicy Integration

Goal: route every visible `run_command` through the classifier before Hooks and
execution.

Files:

- Modify: `src/coding_agent_harness/governance/policy.py`
- Modify: `tests/unit/test_governance_policy.py`
- Modify: `tests/unit/test_runtime_tool_chain.py`
- Modify: `tests/integration/test_react_runtime.py`
- Modify: `tests/integration/test_required_demos.py`

Implementation notes:

- Inject the Strategy with a secure default.
- Preserve hidden-tool precedence.
- Preserve existing Hook behavior after an allowed assessment.
- Use content-free reason codes.

Failing test first:

- network/publish/dynamic/unknown Runtime calls currently execute without
  approval.

Verification:

```bash
pytest tests/unit/test_governance_policy.py tests/unit/test_runtime_tool_chain.py tests/integration/test_react_runtime.py tests/integration/test_required_demos.py -q
```

Dependencies: Task 1.

Parallel: no; one policy chain owns the behavior.

- [ ] Confirm policy/runtime tests fail first.
- [ ] Implement minimal policy integration and update safe feedback fixtures.

## Task 3: Documentation And Verification

Goal: document the executable rule set, usability boundary, and final evidence.

Files:

- Modify: `SPEC.md`
- Modify: `PLAN.md`
- Modify: `README.md`
- Modify: `AGENT_LOG.md`
- Modify: this plan and design record

Verification:

```bash
make test
git diff --check
```

Dependencies: Tasks 1-2.

Parallel: no.

- [ ] Mark design implemented and update top-level docs without changing pinned prompts.
- [ ] Run focused/full tests, CLI risk smoke, marker scan, and wheel smoke.
- [ ] Commit implementation and documentation.
- [ ] Audit a clean worktree.
