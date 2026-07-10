# Coding Agent Harness Edit Observation Design

Date: 2026-07-10

Status: design draft for incremental implementation

Related documents:

- `SPEC.md`
- `PLAN.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-execution-tool-result-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-workspace-edit-artifact-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-command-result-classification-design.md`

## Purpose

This document specifies compact edit observations for write and patch tools.

The goal is to help the agent understand what changed after editing without adding another tool system, another runtime branch, or full diff parsing in the MVP.

## Problem

The harness can write files, apply patches, and roll back checkpoints. It also appends tool observations to context. However, edit observations are currently plain strings such as `patched app.py` or `wrote README.md`.

For coding-agent work, the model needs a stable, compact edit summary:

- which files changed
- whether the edit created a checkpoint
- whether rollback restored files
- whether the operation failed without changing files

Without this summary, the model must infer edit state from raw text or immediately call another workspace tool.

## Design Decision

Implement edit summaries in the existing `tool_result/` layer.

```text
execution/      -> applies write/patch/rollback and returns RawToolResult metadata
tool_result/    -> turns edit metadata into compact Observation content and metadata
runtime/        -> remains a coordinator
tools/          -> still exposes the same edit tools
```

No new top-level module is needed. This is a sibling of command result classification: both are RawToolResult-to-Observation normalization.

## Edit Tools Covered

MVP edit observation support covers:

```text
write_file
apply_patch
rollback_to_checkpoint
```

The same pattern can later cover delete/rename tools if those are added.

## Required Raw Metadata

`execution/` should include enough metadata to summarize edits deterministically:

```text
write_file:
  changed_paths

apply_patch:
  changed_paths
  checkpoint_id

rollback_to_checkpoint:
  restored_paths
  checkpoint_id
```

Failed edit results should use empty lists when no file changed.

## Observation Shape

For successful edit operations, prepend a compact header:

```text
edit_summary: changed 1 file
changed_paths:
- app.py
checkpoint_id: checkpoint-0001

patched app.py
```

For rollback:

```text
edit_summary: restored 1 file
restored_paths:
- app.py
checkpoint_id: checkpoint-0001

rolled back checkpoint-0001
```

Observation metadata should include the same structured fields when available:

```text
changed_paths
restored_paths
checkpoint_id
edit_summary
```

The processor should still apply existing truncation and artifact behavior to the final content.

## Error Handling

If an edit fails with no changed paths, the observation should remain failed and include metadata from `RawToolResult`.

Example:

```text
edit_summary: no files changed

patch conflict: old text not found in app.py
```

The MVP does not try to infer partial writes after failure. Handlers should avoid partial writes for patch operations as already designed.

## Testing Plan

Write tests before implementation:

1. Unit test: `apply_patch` RawToolResult with `changed_paths` and `checkpoint_id` becomes an observation with edit summary metadata and header.
2. Unit test: failed `apply_patch` with empty `changed_paths` becomes `edit_summary: no files changed`.
3. Unit test: `write_file` handler returns `changed_paths`.
4. Integration test: runtime apply_patch observation includes changed path and checkpoint metadata.

## Non-Goals

MVP does not implement:

- full unified diff rendering in every observation
- AST-level edit summaries
- semantic code-change explanation
- automatic post-edit git diff calls
- multi-file rollback planning

## Acceptance Criteria

- Edit summaries are implemented in `tool_result/`.
- `write_file`, `apply_patch`, and `rollback_to_checkpoint` use structured metadata.
- Runtime observations include compact model-visible edit headers.
- Existing artifact truncation behavior remains intact.
- `make test` passes without network access.
