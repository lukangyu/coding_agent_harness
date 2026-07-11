# Coding Agent Harness Malformed Settings Safety Implementation Plan

Design: `docs/superpowers/specs/2026-07-11-coding-agent-harness-malformed-settings-safety-design.md`

## Task 1: Typed Config Parse Failure

Goal: fail closed without traceback when workspace settings cannot be decoded or
parsed.

Files:

- Modify: `src/coding_agent_harness/config/loader.py`
- Modify: `src/coding_agent_harness/config/__init__.py`
- Modify: `src/coding_agent_harness/cli.py`
- Modify: `tests/unit/test_config_ingress.py`
- Modify: `tests/integration/test_cli_replay.py`
- Modify: `SPEC.md`, `PLAN.md`, `README.md`, `AGENT_LOG.md`

Failing test first: malformed secret-like TOML currently raises raw
`TOMLDecodeError` and CLI traceback.

Implementation notes: normalize only expected file/decode/TOML failures; do not
store or print source/parser content.

Dependencies: existing ConfigLoader and CLI bootstrap error path.

Parallel: no; Loader exception and CLI mapping are one contract.

Verification: `pytest tests/unit/test_config_ingress.py tests/integration/test_cli_replay.py -q`.

- [ ] Confirm Loader and CLI tests fail first.
- [ ] Implement typed safe failure and docs.
- [ ] Run focused/full/wheel smoke and commit.
- [ ] Audit a clean worktree.
