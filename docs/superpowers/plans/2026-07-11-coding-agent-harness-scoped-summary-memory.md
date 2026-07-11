# Scoped Summary Memory Implementation Plan

**Goal:** Implement structured, scope-safe scratchpad and latest Thread/Session summary memory with bounded on-demand retrieval.

**Architecture:** Upgrade the existing JSONL `MemoryStore`, add one lightweight `MemoryService` for Session/Thread authorization and summary semantics, and keep all agent access in the unified Tool chain.

## Task 1: Structured Memory Store

- [x] Add failing tests for structured write/get/list/search, hashes, timestamps, and id continuation.
- [x] Add failing tests for latest-snapshot reload, corruption, malformed records, and legacy compatibility.
- [x] Confirm red tests.
- [x] Extend `MemoryRecord` and `MemoryStore` with append-only latest-snapshot persistence and deterministic validation.
- [x] Preserve the old write/search call shape for low-level compatibility.
- [x] Run memory tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: structure persistent memory records`.

## Task 2: Scoped Memory Service

- [x] Add failing tests for Thread isolation, Session sharing, exact-get authorization, and legacy restrictions.
- [x] Add failing tests for scratchpad append, summary latest-wins, tags, bounds, ordering, and truncation.
- [x] Confirm red tests.
- [x] Add `memory/service.py` with current Session/Thread identity and stable domain errors.
- [x] Implement summary upsert and bounded search over existing store APIs.
- [x] Run memory service tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: enforce scoped summary memory`.

## Task 3: Unified Tool And Runtime Wiring

- [x] Add failing Tool schema/handler/dispatcher tests for write/search/get and forbidden scope overrides.
- [x] Add failing runtime tests for bounded observations and on-demand ContextLedger projection.
- [x] Add failing Worker memory isolation/Session sharing tests.
- [x] Confirm red tests.
- [x] Upgrade existing memory Tools and add `get_memory` through ToolRegistry/SkillRegistry.
- [x] Compose MemoryService from runtime Session/Thread ids and inject it into handlers.
- [x] Preserve generic Tool governance/events/telemetry without memory-specific runtime branches.
- [x] Run tool/runtime/worker tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: expose scoped memory tools`.

## Task 4: CLI Persistence And Safety

- [x] Add failing cross-process/cross-Thread CLI tests for summary update/retrieval and scratchpad isolation.
- [x] Add failing tests for bounded search, unknown get, and memory-content-free events.
- [x] Confirm red tests.
- [x] Verify existing CLI composition automatically reuses structured workspace MemoryStore.
- [x] Add only the minimum CLI/config wiring required by discovered tests.
- [x] Run CLI/config/replay tests, `make test`, and `git diff --check`.
- [x] Commit as `feat: persist scoped memory across cli runs`.

## Task 5: Documentation And Verification

- [x] Mark design implemented.
- [x] Update SPEC/PLAN/README/AGENT_LOG with record/scope/tool/context behavior and limits.
- [x] Run focused memory/tool/runtime/CLI/replay tests.
- [x] Run `make test`, `git diff --check`, incomplete-marker scan, and wheel smoke test.
- [x] Commit as `docs: record scoped summary memory`.
- [x] Audit a clean worktree.
