# Versioned Skill Context Implementation Plan

**Goal:** Make profile Skills inject deterministic, versioned, cache-stable context while retaining the unified Tool and ReAct runtime architecture.

**Architecture:** Extend existing Skill and Prompt registries, package built-in Skill templates, project one immutable pinned SkillContext through ContextLedger, and compose it at the existing CLI/Worker runtime boundaries.

## Task 1: Prompt References And Skill Context

- [x] Add failing tests for exact prompt-ref parsing, malformed references, and exact-version lookup.
- [x] Add failing tests for deterministic SkillContext content/order/hashes and Tool-only manifests.
- [x] Confirm red tests.
- [x] Add `PromptRegistry.resolve_ref` and `SkillContext`/`SkillRegistry.build_context` in existing modules.
- [x] Preserve existing Tool-name projection and fail-closed unknown Skill behavior.
- [x] Run prompt/Skill tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: resolve versioned skill context`.

## Task 2: Built-In Skill Templates And Host Assembly

- [x] Add failing tests for all packaged built-in Skill templates and manifest references.
- [x] Add failing CLI assembly tests for SkillContext and missing/malformed/wrong-kind prompts.
- [x] Confirm red tests.
- [x] Add concise package-owned version-1 Skill templates.
- [x] Resolve SkillContext in `_agent_runtime_options` with stable bootstrap errors.
- [x] Verify package-data/wheel discovery uses the existing recursive prompt artifact rule.
- [x] Run prompt/config tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: package built-in skill context`.

## Task 3: Append-Only Runtime Projection

- [x] Add failing runtime tests for pinned Skill context, developer role, template hashes, and content-free events/telemetry.
- [x] Add failing ContextLedger/projection tests for append-only two-block Thread upgrade and changed-bundle rejection.
- [x] Add failing compression tests proving Skill context is never summarized.
- [x] Confirm red tests.
- [x] Accept immutable SkillContext in ReActRuntime and append one pinned block.
- [x] Extend pinned-context verification for trailing append-only upgrades.
- [x] Project all pinned blocks first and preserve stable sequence order.
- [x] Run context/runtime/replay tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: inject pinned skill context`.

## Task 4: Worker Skill Context

- [x] Add failing Worker tests for profile-appropriate Skill context and parent Tool ceiling preservation.
- [x] Confirm red tests.
- [x] Resolve built-in Worker SkillContext through the same registries and pass it to the existing ReActRuntime.
- [x] Verify Skill instructions cannot restore hidden or Thread-management Tools.
- [x] Run Worker/runtime tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: inject worker skill context`.

## Task 5: Documentation And Verification

- [ ] Mark design implemented.
- [ ] Update SPEC/PLAN/README/AGENT_LOG with Skill content, cache, migration, Worker, and limit behavior.
- [ ] Run focused prompt/Skill/config/context/runtime/Worker/replay tests.
- [ ] Run `make test`, `git diff --check`, incomplete-marker scan, and wheel content smoke test.
- [ ] Commit as `docs: record versioned skill context`.
- [ ] Audit a clean worktree.
