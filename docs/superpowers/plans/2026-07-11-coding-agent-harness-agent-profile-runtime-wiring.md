# Agent Profile Runtime Wiring Implementation Plan

**Goal:** Turn built-in Coding, Plan, Review, and Research profiles into executable context/tool strategies on one ReAct runtime.

**Architecture:** Keep profile records/registry in `agent/`, tool projection in `skills/`, templates in `prompts/`, composition in `cli.py`, and execution in the existing runtime. No mode runtime or parallel capability system is added.

## Task 1: Profile Registry And Packaged Prompts

- [x] Add failing tests for `AgentProfileRegistry`, exact built-in profile prompt refs, and duplicate/unknown behavior.
- [x] Add failing CWD-independent prompt tests for Coding, Plan, Review, and Research templates.
- [x] Confirm red tests.
- [x] Extend `AgentProfile` and add `AgentProfileRegistry` in `agent/profile.py`.
- [x] Add packaged Plan, Review, and Research profile Markdown artifacts.
- [x] Run agent/prompt tests, `make test`, `git diff --check`, and inspect a built wheel.
- [x] Commit as `feat: define executable agent profiles`.

## Task 2: Profile Composition And Tool Projection

- [x] Add failing tests for default profile config and a CLI-local profile composition helper.
- [x] Test exact system/profile prompt resolution and safe errors.
- [x] Test Coding, Plan, Review, and Research skill-projected menus.
- [x] Test `tools.visible="all"` uses profile defaults and list form only narrows.
- [x] Test unknown configured/profile skill tool names fail closed.
- [x] Confirm red tests.
- [x] Add deterministic `[agent]` defaults in `ConfigLoader`.
- [x] Implement profile/prompt/tool composition in existing `cli.py` using built-in registries.
- [x] Run focused config/agent/governance tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: compose agent profile runtime strategy`.

## Task 3: Runtime Profile Context And Identity

- [x] Add failing runtime tests for primary thread profile id and stable prompt prefix blocks.
- [x] Add failing request tests for system/developer roles and prompt/profile metadata.
- [x] Add failing event/telemetry and replay invariant tests for profile identity.
- [x] Confirm red tests.
- [x] Extend `ReActRuntime` with optional resolved profile/templates while preserving low-level test construction.
- [x] Append system/profile templates once in stable order and project deterministic roles.
- [x] Add safe profile identity to request metadata, prepared events, and telemetry.
- [x] Update replay payload validation and fixtures.
- [x] Run runtime/model/replay tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: inject agent profile context`.

## Task 4: Shared CLI Wiring And Process Behavior

- [x] Add failing `_runtime_from_workspace()` tests for selected profile, prompts, and exact tools.
- [x] Add a subprocess Plan test proving edit/command tools are absent and governance blocks a fabricated call.
- [x] Add a subprocess invalid-profile safe error test.
- [x] Confirm red tests.
- [x] Wire the resolved strategy into the existing runtime constructor.
- [x] Keep `run`, `goal`, and `answer` on the same helper; do not add profile-specific commands.
- [x] Run CLI/config/runtime tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: enable configured agent profiles`.

## Task 5: Documentation And Final Verification

- [x] Mark design implemented after behavior verification.
- [x] Update `SPEC.md`, `PLAN.md`, `README.md`, and `AGENT_LOG.md`.
- [x] Document workspace profile configuration, exact built-in menus, stable context prefix, and no `--profile` limitation.
- [x] Mark completed plan items.
- [x] Run focused agent/prompt/config/runtime/replay/CLI tests.
- [x] Run `make test`, `git diff --check`, incomplete-marker scan, and wheel inspection/install smoke test.
- [x] Record exact final test count.
- [x] Commit as `docs: record agent profile runtime wiring`.
- [x] Audit clean worktree and focused commits.

## Verification Commands

```bash
pytest tests/unit/test_prompt_registry.py tests/unit/test_skill_manifests.py tests/unit/test_governance_policy.py \
  tests/unit/test_config_ingress.py tests/unit/test_model_decision.py tests/unit/test_eval_replay.py \
  tests/integration/test_react_runtime.py tests/integration/test_cli_replay.py -q
make test
git diff --check
python -m pip wheel . --no-deps --wheel-dir /tmp/coding-agent-profile-wheel
python -m zipfile -l /tmp/coding-agent-profile-wheel/*.whl
rg -n "T[B]D|T[O]DO|place[h]older|^- \[ \]" \
  docs/superpowers/specs/2026-07-11-coding-agent-harness-agent-profile-runtime-wiring-design.md \
  docs/superpowers/plans/2026-07-11-coding-agent-harness-agent-profile-runtime-wiring.md
```
