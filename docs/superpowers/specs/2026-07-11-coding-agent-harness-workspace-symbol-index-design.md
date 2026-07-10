# Coding Agent Harness Workspace Symbol Index Design

Status: planned

## Goal

Add a lightweight workspace symbol index and expose it through the unified tool system as `list_symbols`.

This gives the coding agent a basic code-understanding primitive without introducing a full LSP server:

```text
ToolCall(list_symbols) -> execution/WorkspaceHandlers -> workspace/SymbolIndex -> RawToolResult
```

## Motivation

Mainstream coding agents need more than raw file reads and text search. They usually need to discover classes, functions, and methods before editing code. The harness already has workspace tools for files, text search, git state, and compact summaries. A symbol index fills the next obvious gap while staying deterministic and offline.

## Design

Create `workspace/symbols.py` with:

- `SymbolRecord`
  - `name`
  - `kind`
  - `path`
  - `line`
  - `parent`
- `SymbolIndex`
  - scans workspace files
  - skips `.git`, `.coding-agent`, virtual environments, and cache directories
  - parses Python files with `ast`
  - returns deterministic sorted records
  - supports optional `query`, `kind`, `path`, and `max_symbols`

Expose `list_symbols` through:

- `tools/registry.py`
- `WorkspaceHandlers.list_symbols`
- `ExecutionDispatcher`
- `workspace_navigation` skill manifest

## MVP Scope

MVP supports Python symbols only:

- module-level functions
- async functions
- classes
- methods

Unsupported languages are ignored. Syntax errors in one Python file should not break the whole scan; the file is skipped for this MVP.

## Output Shape

The tool output should be compact and model-readable:

```text
path:line kind name
```

Methods include a parent-qualified name:

```text
src/app.py:12 method Service.run
```

Metadata should include:

- `symbol_count`
- `paths`
- `kinds`

## Module Boundary

Use a new `workspace/` module.

Reason:

- `execution/handlers.py` should dispatch and shape tool results, not own code analysis.
- `workspace/` owns workspace inspection services behind tools.
- Future LSP or language-specific indexers can replace/extend `SymbolIndex` without changing runtime or governance.

## Software Engineering Patterns

- Strategy: future language indexers can implement the same indexing shape.
- Port-adapter: `WorkspaceHandlers` adapts the index service into the unified tool chain.
- Open/closed principle: adding languages should extend indexers rather than alter runtime.
- Single responsibility: execution dispatch remains separate from code analysis.

## Test Plan

Unit tests should prove:

1. Python functions, async functions, classes, and methods are indexed
2. symbol output is deterministic and compact
3. query/kind/path filters work
4. syntax-error files are skipped
5. `list_symbols` is available through `ToolRegistry` and `ExecutionDispatcher`

## Non-Goals

- full LSP integration
- cross-language indexing
- references/call graph
- incremental index cache
- semantic type analysis
