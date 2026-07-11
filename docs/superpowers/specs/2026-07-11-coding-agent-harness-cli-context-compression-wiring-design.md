# Coding Agent Harness CLI Context Compression Wiring Design

Status: implemented

Date: 2026-07-11

## Goal

Make the implemented automatic context compression mechanism available through the normal CLI composition root when explicitly enabled in `.coding-agent/settings.toml`.

The runtime path remains:

```text
ConfigSnapshot
  -> CLI composition root
  -> CompressionPolicy + versioned PromptTemplate + ModelContextCompressor
  -> ReActRuntime
```

Compression remains disabled by default and does not create another runtime, model adapter, or context store.

## Current Gap

The repository already implements and tests:

- `CompressionPolicy` in `context/`
- `ModelContextCompressor` over the provider-neutral `ModelProvider` port
- append-only summary checkpoints and projection
- runtime orchestration, safe failure fallback, events, telemetry, and replay invariants
- normalized `context.compression` defaults
- a versioned compression prompt artifact

However, `_runtime_from_workspace()` currently ignores `context.max_tokens` and `context.compression`. It always uses the runtime constructor's `4000` token default and never supplies compression dependencies. The mechanism therefore cannot be enabled through `run`, `goal`, or `answer`.

## Module Decision

Do not add a module.

- `config/` continues to produce an immutable normalized snapshot; it does not construct runtime services.
- `context/` continues to own compression policy and protocol behavior.
- `prompts/` continues to own prompt artifacts, lookup, versions, and hashes.
- `model/` continues to construct the selected provider once.
- `cli.py` is already the composition root and should translate snapshot settings into existing runtime dependencies.
- `runtime/` remains configuration-source-neutral and receives explicit values and collaborators.

This is dependency assembly, not a new domain responsibility.

## Built-In Prompt Packaging

The current top-level `prompts/` directory is not included by normal setuptools package discovery. CLI wiring must not depend on the current working directory or an editable source checkout.

Move built-in prompt artifacts under the existing package:

```text
src/coding_agent_harness/prompts/templates/
  system/base.md
  profiles/coding.md
  compression/context-summary.md
```

Add `PromptRegistry.load_builtin()` that loads this package-owned directory through a path relative to `prompts/registry.py`. Add setuptools package-data configuration for `*.md` files. Existing `load_directory()` remains available for external/project prompt directories.

There is one canonical copy of each built-in prompt. Do not duplicate prompt text in Python or keep a second top-level artifact tree.

## Assembly Contract

`_runtime_from_workspace()` continues to construct the selected model exactly once. It then resolves context settings and supplies:

```python
ReActRuntime(
    context_max_tokens=context_max_tokens,
    compression_policy=compression_policy,
    context_compressor=context_compressor,
)
```

Rules:

1. `context.max_tokens` is always validated and passed to runtime, even when compression is disabled, because projection owns the same window limit.
2. When `context.compression.enabled` is `false`, both compression collaborators are `None` and no compression prompt is loaded.
3. When enabled, construct `CompressionPolicy` from `max_tokens`, `trigger_ratio`, `target_ratio`, and `min_blocks`.
4. Resolve the exact configured `(prompt_id, prompt_version)` from `PromptRegistry`.
5. Require the selected prompt's `kind` to be `compression`.
6. Construct `ModelContextCompressor` with the same `ModelProvider` used for normal ReAct turns.
7. `run`, `goal`, and `answer` inherit the behavior through their existing shared assembly helper.

Using the same provider is the MVP strategy. Separate compression model routing remains deferred.

## Validation And Safe Errors

Invalid settings must fail before the runtime begins and before any model call.

Validation includes:

- `context` and `context.compression` are tables
- `max_tokens` is an integer, not a boolean, and at least `1`
- `enabled` is a boolean
- ratios are numeric, not booleans, and satisfy `0 < target < trigger <= 1`
- `min_blocks` is an integer, not a boolean, and at least `1`
- prompt id and version are non-empty strings
- exact prompt id/version exists
- selected prompt kind is `compression`

Expected CLI-local codes:

- `context_configuration_invalid`
- `context_compression_configuration_invalid`
- `context_compression_prompt_not_found`
- `context_compression_prompt_invalid`

Errors use the existing `CliBootstrapError` and safe stderr JSON contract. They contain the configured provider id but never prompt content, model script content, context, credentials, or raw exception messages.

## Mock Script Semantics

When compression triggers under `provider="mock"`, the same scripted provider is called twice in that turn:

1. compression response: `{"summary": "..."}`
2. normal response: `{"decision": {...}}`

When compression does not trigger, scripts retain their existing decision-only behavior. Disabled defaults therefore preserve every current deterministic CLI test.

## Testing

### Prompt Packaging Tests

Prove that:

- `PromptRegistry.load_builtin()` finds all existing built-in prompts
- exact compression prompt version `1` is available with kind and hash
- package-data configuration includes Markdown templates

### Assembly Tests

Using a recording provider factory and optional prompt registry test seam, prove that:

- configured `context.max_tokens` reaches runtime while compression is disabled
- disabled compression leaves both collaborators absent
- enabled settings construct the exact policy and compressor over the selected model
- exact configured prompt version is used
- invalid ratios/types fail with stable codes before runtime execution
- missing or wrong-kind prompts fail safely

### Integration Tests

Build a runtime through `_runtime_from_workspace()`, seed old ledger blocks, and prove that an enabled mock script consumes a summary before the normal decision, appends a checkpoint, and emits safe compression events. No test performs a network request.

## Documentation

Update:

- `SPEC.md`: config-driven assembly and validation
- `PLAN.md`: completion checklist
- `README.md`: enablement example, mock response ordering, and packaged prompts
- `AGENT_LOG.md`: red/green evidence and final test count
- the original automatic compression design: host-wiring status

## Acceptance Criteria

- CLI assembly always honors `context.max_tokens`
- compression stays disabled by default
- enabling compression constructs existing context and prompt components without runtime provider branches
- the configured exact prompt id/version is used
- built-in prompts work from an installed package, independent of CWD
- invalid configuration fails before model execution with safe JSON
- mock scripts deterministically demonstrate configured compression
- all tests pass without network access

## Non-Goals

- separate compression provider/model settings
- asynchronous or streaming compression
- hierarchical checkpoints
- project prompt override precedence
- prompt A/B testing
- changing compression policy or runtime event semantics
- persistent context ledger work
