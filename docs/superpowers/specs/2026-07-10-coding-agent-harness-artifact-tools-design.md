# Coding Agent Harness Artifact Tools Design

Date: 2026-07-10

Status: design draft for incremental implementation

Related documents:

- `SPEC.md`
- `PLAN.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tools-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-execution-artifact-contracts-design.md`

## Purpose

This document specifies model-callable artifact tools for the MVP.

The goal is to complete the large-output flow:

```text
large tool result -> ArtifactRef -> read_artifact/list_artifacts -> bounded Observation
```

## Problem

The harness can store large tool outputs as file-backed artifacts and attach `ArtifactRef` values to observations. However, the agent cannot currently call a tool to read those artifacts later.

That leaves the artifact mechanism one-way: useful for truncation safety, but incomplete for follow-up inspection.

## Design Decision

Add artifact access through the existing unified tool abstraction:

```text
read_artifact
list_artifacts
```

These tools are `ToolKind.ARTIFACT` and use the same lifecycle as every other capability:

```text
decision -> ToolRegistry -> governance -> ExecutionDispatcher -> ArtifactHandlers -> ToolResultProcessor -> Observation
```

No new top-level module is needed. The existing `artifact/` package owns storage, and `execution/` owns approved handler dispatch.

## Store Extension

Extend `FileArtifactStore` with:

```text
read_text(artifact_id, start=None, end=None) -> str
list_refs(kind=None) -> list[ArtifactRef]
exists(artifact_id) -> bool
```

`write_text` should continue writing:

```text
artifacts/<artifact_id>/content
```

It should also write:

```text
artifacts/<artifact_id>/metadata.json
```

The metadata file stores enough information to reconstruct `ArtifactRef`:

```text
artifact_id
kind
path
content_hash
metadata
```

For backward compatibility, missing metadata files should not break reading artifact content. Listing can skip entries without metadata in the MVP.

## Tool Contracts

### read_artifact

Input:

```json
{
  "artifact_id": "tool-output-0001",
  "start": 0,
  "end": 4000
}
```

Rules:

- `artifact_id` is required.
- `start` and `end` are optional integer character offsets.
- content is bounded by the normal `ToolResultProcessor` path.
- unknown artifact returns `ok=false`.

### list_artifacts

Input:

```json
{
  "kind": "tool_output"
}
```

Rules:

- `kind` is optional.
- output is a compact line-based summary:

```text
tool-output-0001 tool_output <hash>
```

## Handler Placement

Add `ArtifactHandlers` in `execution/handlers.py` and wire it through `ExecutionDispatcher`.

This keeps `artifact/` as the storage port and avoids giving runtime a direct special-case branch.

## Testing Plan

Write tests before implementation:

1. Unit test: `FileArtifactStore` can write, read, and list an artifact.
2. Unit test: dispatcher executes `read_artifact`.
3. Unit test: dispatcher executes `list_artifacts`.
4. Integration test: runtime creates a large output artifact, then reads it through `read_artifact`.

## Non-Goals

MVP does not implement:

- binary artifact reads
- remote artifact storage
- artifact deletion
- per-thread artifact ACLs
- nested directory artifact payloads
- streaming reads

## Acceptance Criteria

- `read_artifact` and `list_artifacts` are registered as unified tools.
- Artifact handlers use `FileArtifactStore`.
- Runtime can read an artifact produced by large tool-result storage.
- Unknown artifacts produce failed observations.
- `make test` passes without network access.
