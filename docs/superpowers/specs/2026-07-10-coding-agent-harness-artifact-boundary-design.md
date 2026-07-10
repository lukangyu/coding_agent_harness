# Coding Agent Harness Artifact Boundary Design

Date: 2026-07-10

Status: design draft for incremental implementation

Related documents:

- `SPEC.md`
- `PLAN.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-artifact-tools-design.md`

## Purpose

This document specifies boundary hardening for artifact tools.

The goal is to make artifact access safe, deterministic, and inspectable through the same unified tool chain.

## Problem

`read_artifact` and `list_artifacts` now exist, but the file-backed store still trusts `artifact_id` when constructing paths. An id containing `../` could escape the artifact root.

Also, `list_artifacts` currently returns a useful line summary but only stores `artifact_count` in metadata. Tests and future projections need a structured summary of listed artifact ids and kinds.

## Design Decision

Keep the feature inside existing modules:

```text
artifact/store.py      -> validate artifact ids and resolve paths safely
execution/handlers.py  -> convert store errors into RawToolResult
tool_result/           -> unchanged
runtime/               -> unchanged
```

No new module is required.

## Artifact Id Rules

MVP artifact ids should be simple directory names:

```text
[A-Za-z0-9._-]+
```

Invalid ids should be rejected before path access.

`FileArtifactStore` should raise `ValueError` for invalid ids. `ArtifactHandlers.read_artifact` should convert that into:

```text
RawToolResult(tool_name="read_artifact", ok=False, stderr="invalid artifact id: ...")
```

Unknown artifacts remain:

```text
RawToolResult(tool_name="read_artifact", ok=False, stderr="unknown artifact: ...")
```

## Structured List Metadata

`list_artifacts` should include:

```text
artifact_count
artifact_ids
artifact_kinds
```

The stdout remains compact and line-based.

## Testing Plan

Write tests before implementation:

1. Unit test: `FileArtifactStore.read_text("../secret")` raises `ValueError`.
2. Unit test: dispatcher `read_artifact` with `../secret` returns failed raw result.
3. Unit test: dispatcher `read_artifact` for missing artifact returns failed raw result.
4. Unit test: `list_artifacts` metadata includes ids and kinds.
5. Integration test: runtime unknown artifact produces failed observation.

## Non-Goals

MVP does not implement:

- per-thread artifact ACLs
- deletion
- signed artifact ids
- binary artifact validation
- cross-workspace artifact sharing

## Acceptance Criteria

- Artifact ids cannot escape the artifact root.
- Invalid artifact ids and missing artifacts become failed observations.
- `list_artifacts` returns structured metadata.
- Existing artifact read/list behavior remains intact.
- `make test` passes without network access.
