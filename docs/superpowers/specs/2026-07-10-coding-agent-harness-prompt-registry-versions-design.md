# Prompt Registry Versions Design

Status: planned

Date: 2026-07-10

## Goal

Make `PromptRegistry` support multiple versions of the same prompt template.

The project design treats prompts as versioned repository artifacts with hashes. The current registry reads Markdown files and records `template_id`, `version`, `kind`, and `content_hash`, but internally it indexes only by `template_id`. That means loading `coding@1` and `coding@2` overwrites one of them.

## Architecture Decision

Keep the change inside `prompts/registry.py`.

Do not add:

- prompt A/B testing
- remote prompt stores
- runtime prompt rendering
- config-driven prompt selection

The registry remains a deterministic local artifact registry.

## API

Existing:

```python
registry.get(template_id)
registry.list(kind=None)
```

New compatible behavior:

```python
registry.get(template_id, version=None)
```

Rules:

- `get(template_id, version="2")` returns the exact version.
- `get(template_id)` returns the highest loaded version for that template id.
- versions are compared numerically when possible, then lexically as fallback.
- loading two files with the same `(template_id, version)` raises `ValueError`.
- `list(kind=None)` returns all versions sorted by `(template_id, version)`.

## Hashing

`content_hash` remains the SHA-256 hash of the stripped body content, not frontmatter.

This keeps hash changes focused on model-visible prompt text. Metadata changes such as moving a file path do not change the content hash.

## Testing Plan

Add unit tests for:

1. Loading two versions with the same `template_id` and retrieving exact/latest versions.
2. Duplicate `(template_id, version)` files fail during load.
3. `list(kind=...)` includes all versions and preserves deterministic ordering.

## Deferred

- semantic version comparison
- prompt rendering variables
- runtime profile prompt selection
- prompt A/B experiments
- prompt event emission
