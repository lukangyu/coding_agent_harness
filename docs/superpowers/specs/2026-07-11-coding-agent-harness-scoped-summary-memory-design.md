# Coding Agent Harness Scoped Summary Memory Design

Status: implemented

Date: 2026-07-11

## Goal

Complete the lightweight memory mechanism promised by the architecture: isolated Thread scratchpads, latest Thread/Session summaries, bounded deterministic retrieval, and on-demand context projection.

```text
write_memory ToolCall
  -> governance
  -> MemoryService scope policy
  -> append-only MemoryStore snapshot

search_memory / get_memory ToolCall
  -> current Session/Thread authorization
  -> bounded deterministic records
  -> Observation
  -> ContextLedger only on demand
```

This is inspectable file-backed memory, not vector/RAG or an automatic hidden prompt injection system.

## Current Gap

Current `MemoryRecord` has only `scope_id`, `kind`, and `content`. The implementation:

- has no memory id, version/hash, timestamps, tags, source, or metadata
- has no latest-summary semantics
- does not implement Session or Thread summary interfaces
- returns every substring match without a result limit
- lets Tool arguments select arbitrary `scope_id`, allowing cross-Thread reads/writes
- cannot retrieve an exact record by id
- does not fail closed on malformed persisted records

The existing `search_memory` observation does put selected content into ContextLedger on demand. That behavior is retained and made bounded.

## Module Decision

Extend the store and add one domain service:

```text
memory/store.py          append-only records, latest snapshots, ids, validation
memory/service.py        Session/Thread scope authorization and result shaping
tools/registry.py        structured memory Tool schemas plus get_memory
execution/handlers.py    thin Tool adapters over MemoryService
execution/dispatcher.py  route existing unified Tool calls
runtime/react_runtime.py compose one scoped service per runtime target
```

`memory/service.py` is justified because scope authorization spans Session and Thread identities and is not a persistence concern. Keeping it in handlers would duplicate policy between write/search/get and between primary/Worker runtimes.

Do not add a vector store, embedding provider, RAG pipeline, background summarizer, separate memory runtime, or database repository hierarchy.

## Memory Record

```text
MemoryRecord
  memory_id: deterministic id
  scope: scratchpad | thread_summary | session_summary
  session_id: required
  thread_id: required for scratchpad/thread_summary, null for session_summary
  content: non-empty bounded text
  tags: sorted unique tuple of bounded strings
  source: agent | system | user
  created_at: first snapshot timestamp
  updated_at: current snapshot timestamp
  content_hash: SHA-256 of normalized content
  metadata: bounded JSON object
  schema_version: "1"
```

The JSONL file stores append-only complete snapshots. Loading retains the latest snapshot per `memory_id` and preserves deterministic order. Updates never mutate previous lines.

Legacy `{scope_id, kind, content}` records remain loadable. They receive deterministic synthetic ids; `scope_id` is interpreted as the legacy Thread id for scratchpad/thread summary. Legacy records have no Session-level visibility and cannot become a Session summary.

Malformed JSON, invalid hashes, unknown scopes, invalid ids, or non-contiguous conflicting snapshots fail with stable `memory_store_invalid`.

## Scope Policy

Each runtime constructs `MemoryService(session_id, thread_id)`.

Rules:

- scratchpad writes/searches are restricted to current Thread
- thread summary writes/searches are restricted to current Thread
- session summary writes/searches are restricted to current Session and have no Thread id
- exact get must satisfy the same scope rules
- Tool calls cannot provide raw `session_id`, `thread_id`, or `scope_id`
- legacy explicit `scope_id` is accepted only when it equals current Thread id; any other value is rejected
- Worker runtimes use their own Thread scratchpad but share Session summaries

Authorization failures return failed Tool observations without revealing whether a foreign record exists.

## Write Semantics

`write_memory` arguments:

```text
kind: scratchpad | thread_summary | session_summary, default scratchpad
content: required
tags: optional string array
```

Scratchpad writes create a new record.

Thread and Session summaries are latest-wins projections:

- first write creates one summary memory id
- later writes append a replacement snapshot with the same id and `created_at`
- `updated_at` and content hash change
- list/search/get return only the latest snapshot

No model call is hidden inside memory write. The Agent supplies summary content through the normal governed ToolCall, making summary creation mock-testable and auditable.

## Read Semantics

`search_memory` arguments:

```text
query: required non-empty text
kind: optional scope filter
tags: optional all-tags filter
max_results: optional integer, default 5, range 1..20
```

Search is case-insensitive substring matching over content and tags. Results are deterministic newest-first by `updated_at`, then `memory_id`, and bounded. Metadata contains ids, kinds, count, and truncation; stdout contains bounded selected records only.

`get_memory(memory_id)` returns one authorized current record. Unknown and unauthorized ids both return `memory_not_found` without distinction.

## Context Projection

Memory is not automatically prefixed to every model request. Only `search_memory` or `get_memory` observations are appended to the current ContextLedger.

Observation metadata includes:

```text
memory_ids
memory_kinds
result_count
truncated
scope_identity (safe current ids only)
```

This preserves append-only cache behavior and keeps retrieval explicit. Context compression may later summarize memory observations like other old blocks; it does not modify the MemoryStore.

## Governance And Security

- Memory Tools remain normal Tools and pass visibility, Hook, event, telemetry, and governance stages.
- `write_memory` remains side-effecting with `can_change_memory` risk metadata.
- Session-summary writes may be changed to approval-required by declarative Hooks without special memory code.
- Raw foreign ids/content are not exposed on authorization failure.
- Content/tags/metadata and result sizes are bounded before persistence/projection.
- Event payloads continue to record only generic Tool lifecycle fields, never memory content.

## Persistence And Concurrency

Path remains:

```text
.coding-agent/memory.jsonl
```

The MVP assumes one writer per workspace, matching Session/Thread persistence. File locks, transactions, compaction, migrations beyond legacy loading, and concurrent updates are deferred.

## Test Strategy

- structured record write/reload/hash/id continuation
- latest-wins summary snapshots and scratchpad append behavior
- malformed/corrupt/legacy record loading
- Thread isolation and Session summary sharing across services
- Worker scratchpad isolation and shared Session summary
- bounded deterministic search with tags and truncation
- unauthorized/unknown exact get indistinguishability
- Tool schema, dispatcher, observation metadata, and ContextLedger projection
- CLI cross-process summary update and cross-Thread retrieval
- hidden memory tools remain denied outside profiles/configuration
- event logs contain no memory content

All tests use deterministic stores and mock providers without network access.

## Acceptance Criteria

- every new record has stable identity, scope, hash, timestamps, and schema version
- scratchpad is append-only and Thread-isolated
- Thread/Session summaries update latest-wins through append-only snapshots
- Session summaries are shared only within the owning Session
- search/get are authorized, bounded, deterministic, and model-visible only on demand
- legacy records remain loadable without granting Session-wide visibility
- Worker memory follows the same scope rules
- no new memory runtime or vector system is introduced
- `make test` passes without network access
