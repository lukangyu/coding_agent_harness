# Coding Agent Harness Runtime Model Request Context Design

Date: 2026-07-11

## Problem

The project already has append-only context ledger, deterministic `ContextWindowProjection`, visible tool schemas, and provider-neutral `ModelRequest`. Runtime currently calls the model with only:

```python
{"request_id": request_id}
```

That leaves the model request disconnected from the cache-friendly context and visible tool menu that the architecture promises.

## Design

Use existing modules. Do not add a new module.

Runtime will build a `ContextWindow` before each model call:

1. collect visible tool schemas from the currently visible tool names
2. project the append-only ledger through `ContextWindowProjection`
3. create a provider-neutral `ModelRequest`
4. call `ModelProvider.complete(model_request.to_dict())`

The request metadata will include:

- `thread_id`
- `cache_prefix_hash`
- `estimated_tokens`
- projection diagnostics

The request messages will contain the selected context blocks in stable order:

```json
{
  "role": "context",
  "content": "...",
  "metadata": {
    "block_id": "...",
    "source": "user",
    "block_type": "message",
    "sequence": 1
  }
}
```

## Boundaries

- `context/` owns projection and cache diagnostics.
- `model/` owns `ModelRequest`.
- `runtime/` owns orchestration and visible tool menu selection.
- `tools/` owns tool schema views.

This does not introduce prompt templates or a provider adapter. It only connects existing contracts in the runtime loop.

## Testing

Add tests first:

- runtime passes user context blocks to the provider request
- runtime passes only visible tool schemas to the provider request
- request metadata includes `cache_prefix_hash` and projection diagnostics

Then run targeted tests, full `make test`, and `git diff --check`.
