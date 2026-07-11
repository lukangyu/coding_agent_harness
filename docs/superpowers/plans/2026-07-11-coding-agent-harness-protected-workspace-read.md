# Coding Agent Harness Protected Workspace Read Implementation Plan

Design: `docs/superpowers/specs/2026-07-11-coding-agent-harness-protected-workspace-read-design.md`

## Task 1: Sandbox Protected-Path Contract

Goal: deny canonical credential-file reads, including symlink aliases.

Files:

- Modify: `src/coding_agent_harness/execution/sandbox.py`
- Modify: `tests/unit/test_execution_tool_result.py`

Implementation notes:

- Add canonical protected-path classification to the existing `SandboxPolicy`.
- Add `resolve_read_path()` without weakening `resolve_workspace_path()`.
- Use stable `SandboxViolation.code == "protected_path"`.

Failing test first:

- direct credential path and symlink alias must fail before content is read.

Verification:

```bash
pytest tests/unit/test_execution_tool_result.py -q
```

Dependencies: none.

Parallel: no; Task 2 consumes this contract.

- [ ] Confirm the new tests fail for missing protected-read enforcement.
- [ ] Implement the minimal SandboxPolicy contract.

## Task 2: Workspace Query Enforcement

Goal: apply the protected-read contract consistently to Agent-facing workspace
tools.

Files:

- Modify: `src/coding_agent_harness/execution/handlers.py`
- Modify: `tests/unit/test_execution_tool_result.py`
- Modify: `tests/integration/test_react_runtime.py`

Implementation notes:

- Route `read_file` through `resolve_read_path()`.
- Omit protected paths from `list_files`.
- Exclude protected paths in both ripgrep and Python search implementations.
- Preserve normal search and read behavior.

Failing test first:

- handlers and one ReAct run must not expose an arbitrary credential value.

Verification:

```bash
pytest tests/unit/test_execution_tool_result.py tests/integration/test_react_runtime.py -q
```

Dependencies: Task 1.

Parallel: no; all changes share the workspace handler boundary.

- [ ] Confirm handler/runtime tests fail for credential disclosure.
- [ ] Implement minimal handler enforcement.

## Task 3: Documentation And Verification

Goal: align security claims and record the implemented boundary.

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

- [ ] Mark the design implemented and update top-level documentation.
- [ ] Run focused and full tests plus wheel smoke.
- [ ] Commit implementation and documentation.
- [ ] Audit a clean worktree.
