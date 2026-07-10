# Coding Agent Harness Tool Observation Ledger Metadata Design

Date: 2026-07-11

## Problem

`Observation` carries structured metadata such as command classification, edit summaries, changed paths, timeout classification, and artifact references. Runtime currently appends normal tool observations into `ContextLedger` with content only:

```python
self.ledger.append(source="tool_result", block_type="observation", content=observation.content)
```

That loses useful model-facing and replay-facing structure in the append-only context ledger.

## Design

Keep this inside existing `runtime/` and `context/` boundaries. Do not add a new module.

Runtime will append tool observations through a small private helper that preserves:

- `observation.metadata`
- `ok`
- `truncated`
- artifact reference ids and kinds

The context block remains append-only and model-visible, but its metadata now retains structured observation facts for projection, diagnostics, and future compression.

## Boundaries

- `tool_result/` continues to produce model-safe `Observation` objects.
- `runtime/` is responsible for appending observations to the ledger.
- `context/` remains a generic append-only ledger and does not need special observation logic.

## Testing

Add tests first:

- classified `run_command` observations preserve classification in ledger metadata
- edit observations preserve edit summary and changed paths in ledger metadata

Then run targeted tests, full `make test`, and `git diff --check`.
