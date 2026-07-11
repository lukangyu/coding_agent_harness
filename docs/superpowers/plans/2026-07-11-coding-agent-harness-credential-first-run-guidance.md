# Coding Agent Harness Credential First-Run Guidance Implementation Plan

Design: `docs/superpowers/specs/2026-07-11-coding-agent-harness-credential-first-run-guidance-design.md`

## Task 1: Safe Bootstrap Remediation

Goal: make a missing-credential first run actionable without exposing secrets.

Files:

- Modify: `src/coding_agent_harness/cli.py`
- Modify: `tests/integration/test_cli_replay.py`
- Modify: `tests/unit/test_distribution_assets.py`
- Modify: `README.md`
- Modify: `SPEC.md`
- Modify: `PLAN.md`
- Modify: `AGENT_LOG.md`

Failing test first: expected missing-credential JSON includes the safe installed
CLI setup command and README flow markers; current output/docs do not.

Implementation notes: specialize only the known missing-OpenAI-credential error;
preserve JSON-only stderr and all existing secret suppression.

Dependencies: existing credential store and installed console entry point.

Parallel: no; CLI schema and docs must match exactly.

Verification: `pytest tests/unit/test_model_credentials.py tests/unit/test_distribution_assets.py tests/integration/test_cli_replay.py -q`.

- [x] Confirm guidance tests fail first.
- [x] Implement safe remediation and complete setup/update/status/clear docs.
- [ ] Run focused/full tests and commit.
- [ ] Audit a clean worktree.
