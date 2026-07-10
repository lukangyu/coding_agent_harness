# Agent Log

## 2026-07-10

- Created top-level `SPEC.md`, `PLAN.md`, and `SPEC_PROCESS.md`.
- Started implementation on branch `codex/implement-harness-mvp`.
- Used TDD for each implementation task.
- Implemented scaffold, core contracts, event store, config/ingress, session/thread, tool registry, governance, execution, context, mock model, memory/goal, runtime, deterministic demos, and CLI/replay scaffolding.
- Verification after Task 13: `make test` passed with 30 tests.
- Verification after Task 14: `make test` passed with 32 tests.
- Corrected the formal module boundary from `capabilities/` to `tools/`.
- Added an explicit runtime-coordinated tool execution responsibility chain.
- Verification after responsibility-chain work: `make test` passed with 34 tests.
- Added handler-ref dispatch, profile-based visible tool menu projection, tool argument validation, and model-safe tool resolution/validation failure observations.
- Verification after tool-chain validation work: `make test` passed with 38 tests.
- Added deterministic HookChain and single-call ApprovalStore correlation.
- Verification after governance approval/hook work: `make test` passed with 44 tests.
- Corrected `AGENTS.md` to make `tools/` the single top-level tool abstraction and reject a parallel `Action`/`capabilities/` architecture.
- Added coordinator-level approval resume with stored `ToolCall` snapshots and correlated `ApprovalGranted` events.
- Verification after approval resume work: `make test` passed with 45 tests.
- Added MVP workspace service tool handlers for `list_files`, `rg_search`, `git_status`, and `git_diff_summary`, with compatibility aliases for the earlier names.
- Verification after workspace service tool work: `make test` passed with 46 tests.
- Added MVP edit tool support for `apply_patch`, file-backed checkpoints, `rollback_to_checkpoint`, and patch conflict reporting.
- Verification after edit tool work: `make test` passed with 49 tests.
- Final implementation commits on `codex/implement-harness-mvp`:
  - `c3666a5` scaffold package and test entry point
  - `1534710` core contracts
  - `a8a8cd5` event store
  - `447109e` config and ingress
  - `a05e93d` session and thread stores
  - `f2eec11` tool registry
  - `c4a4d34` governance policy
  - `8b9b48c` execution and observations
  - `bd38c1c` context and prompt registry
  - `f47e703` mock model and decision parser
  - `05124cc` memory and goal governor
  - `ec6f5e1` sequential ReAct runtime
  - `5be5db2` deterministic mechanism demos
  - `75df522` CLI, replay, telemetry, and final docs
