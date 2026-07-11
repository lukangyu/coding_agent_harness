# Scoped Summary Memory Implementation Plan

**Goal:** Implement structured, scope-safe scratchpad and latest Thread/Session summary memory with bounded on-demand retrieval.

**Architecture:** Upgrade the existing JSONL `MemoryStore`, add one lightweight `MemoryService` for Session/Thread authorization and summary semantics, and keep all agent access in the unified Tool chain.

## Task 1: Structured Memory Store

- [ ] Add failing tests for structured write/get/list/search, hashes, timestamps, and id continuation.
- [ ] Add failing tests for latest-snapshot reload, corruption, malformed records, and legacy compatibility.
- [ ] Confirm red tests.
- [ ] Extend `MemoryRecord` and `MemoryStore` with append-only latest-snapshot persistence and deterministic validation.
- [ ] Preserve the old write/search call shape for low-level compatibility.
- [ ] Run memory tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: structure persistent memory records`.

## Task 2: Scoped Memory Service

- [ ] Add failing tests for Thread isolation, Session sharing, exact-get authorization, and legacy restrictions.
- [ ] Add failing tests for scratchpad append, summary latest-wins, tags, bounds, ordering, and truncation.
- [ ] Confirm red tests.
- [ ] Add `memory/service.py` with current Session/Thread identity and stable domain errors.
- [ ] Implement summary upsert and bounded search over existing store APIs.
- [ ] Run memory service tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: enforce scoped summary memory`.

## Task 3: Unified Tool And Runtime Wiring

- [ ] Add failing Tool schema/handler/dispatcher tests for write/search/get and forbidden scope overrides.
- [ ] Add failing runtime tests for bounded observations and on-demand ContextLedger projection.
- [ ] Add failing Worker memory isolation/Session sharing tests.
- [ ] Confirm red tests.
- [ ] Upgrade existing memory Tools and add `get_memory` through ToolRegistry/SkillRegistry.
- [ ] Compose MemoryService from runtime Session/Thread ids and inject it into handlers.
- [ ] Preserve generic Tool governance/events/telemetry without memory-specific runtime branches.
- [ ] Run tool/runtime/worker tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: expose scoped memory tools`.

## Task 4: CLI Persistence And Safety

- [ ] Add failing cross-process/cross-Thread CLI tests for summary update/retrieval and scratchpad isolation.
- [ ] Add failing tests for bounded search, unknown get, and memory-content-free events.
- [ ] Confirm red tests.
- [ ] Verify existing CLI composition automatically reuses structured workspace MemoryStore.
- [ ] Add only the minimum CLI/config wiring required by discovered tests.
- [ ] Run CLI/config/replay tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: persist scoped memory across cli runs`.

## Task 5: Documentation And Verification

- [ ] Mark design implemented.
- [ ] Update SPEC/PLAN/README/AGENT_LOG with record/scope/tool/context behavior and limits.
- [ ] Run focused memory/tool/runtime/CLI/replay tests.
- [ ] Run `make test`, `git diff --check`, incomplete-marker scan, and wheel smoke test.
- [ ] Commit as `docs: record scoped summary memory`.
- [ ] Audit a clean worktree.

