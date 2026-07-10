# Context Summary Checkpoint Design

Status: planned

Date: 2026-07-10

## Goal

Add append-only summary checkpoints to the context module.

The project design emphasizes prompt-cache friendliness and append-only context. The current `ContextLedger` appends blocks and `ContextWindowProjection` selects visible blocks until a token limit is reached, but there is no first-class way to represent a compressed summary of earlier blocks. This slice adds that interface without adding a real summarizer.

## Architecture Decision

Keep this inside the existing `context/` module.

- `ContextLedger` owns append-only block creation.
- `ContextWindowProjection` owns deterministic model-window selection.
- No new memory module, vector index, or prompt platform is added.

The summary checkpoint is just another `ContextBlock`:

```text
block_type = "summary_checkpoint"
source = "context"
visibility = "model_visible"
metadata = {
  "covers_through_sequence": 12,
  "covered_block_ids": [...]
}
```

This preserves the append-only rule:

```text
old blocks remain in ledger
summary checkpoint is appended
projection may choose summary instead of old blocks
```

## API

Add to `ContextLedger`:

```python
append_summary_checkpoint(content, covers_through_sequence, covered_block_ids=None)
```

Validation:

- `covers_through_sequence` must be `>= 1`
- `covers_through_sequence` must be no greater than the latest current sequence
- `content` must be non-empty after trimming

## Projection Behavior

When a visible `summary_checkpoint` exists, projection uses the latest one as a compact prefix:

1. Include visible blocks up to and including the latest summary checkpoint.
2. Drop earlier model-visible blocks covered by the checkpoint from the projected window.
3. Include visible blocks after the checkpoint normally, until `max_tokens`.

This means the projected window can contain:

```text
summary_checkpoint
recent user/tool blocks
```

instead of:

```text
all old user/tool blocks
```

The ledger remains append-only; only the projection changes.

## Diagnostics

Projection diagnostics should include:

```json
{
  "selected_blocks": 3,
  "summary_checkpoint_id": "th-1-ctx-0004",
  "covered_through_sequence": 3
}
```

If no summary checkpoint is used, these fields can be omitted.

## Testing Plan

Add unit tests in `tests/unit/test_context_projection.py`:

1. `append_summary_checkpoint` appends a normal context block with summary metadata.
2. Projection uses the latest summary checkpoint and drops covered visible blocks.
3. Projection keeps blocks after the checkpoint.
4. Invalid checkpoint ranges fail before appending.

## Deferred

- LLM-generated summary content
- compression prompt registry integration
- token-aware summarization
- vector/RAG memory
- persistent context ledger storage
