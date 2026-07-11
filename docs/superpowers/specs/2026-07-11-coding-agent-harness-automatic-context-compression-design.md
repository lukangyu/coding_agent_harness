# Coding Agent Harness Automatic Context Compression Design

Status: implemented

Date: 2026-07-11

## Goal

Add an automatic, model-generated context compression loop while preserving the project's append-only and prompt-cache-first architecture.

The runtime should compress an old, stable context prefix before a normal ReAct model call when active model-visible context approaches the configured window limit:

```text
inspect active context
  -> choose stable old prefix
  -> call model with versioned compression prompt
  -> append SummaryCheckpoint
  -> re-project ContextWindow
  -> continue normal ReAct turn
```

Compression must never rewrite or delete `ContextBlock` history.

## Module Decision

Add one focused module:

```text
context/compression.py
```

This module is necessary because compression has policy and protocol responsibilities that do not belong in either existing context file:

- `context/ledger.py` owns append-only block creation.
- `context/projection.py` owns deterministic model-window projection.
- `context/compression.py` owns compression eligibility, stable-prefix selection, compression request construction, and summary validation.
- `runtime/react_runtime.py` coordinates the operation and records events; it does not implement compression policy.
- `prompts/` owns the versioned compression prompt artifact.
- `model/` remains provider-neutral and does not gain compression-specific branches.

Do not add a new memory system, model router, compression runtime, or mutable context store.

## Components

### CompressionPolicy

`CompressionPolicy` is deterministic configuration with:

```python
CompressionPolicy(
    max_tokens=4000,
    trigger_ratio=0.80,
    target_ratio=0.50,
    min_blocks=2,
)
```

It evaluates the active model-visible blocks after accounting for the latest summary checkpoint.

It returns a `CompressionDecision` containing:

- `should_compress`
- `reason`
- `estimated_tokens`
- `trigger_tokens`
- `target_tokens`
- `blocks_to_compress`
- `covers_through_sequence`

The decision is deterministic for identical blocks and policy settings.

### Stable Prefix Selection

Only an old contiguous prefix may be compressed. This protects cache stability and makes checkpoint coverage unambiguous.

Selection rules:

1. Begin after the coverage boundary of the latest visible summary checkpoint, if one exists.
2. Never select an existing `summary_checkpoint` as source material for a new summary. Its content is included separately in the compression request so summaries remain cumulative.
3. Never select the newest model-visible block.
4. Protect the newest user-originated block, including `message` and `user_input`.
5. Protect unresolved control-state blocks whose metadata includes `pending=true`.
6. Never summarize blocks whose metadata includes `pinned=true`; system/profile prompt blocks use this marker and remain before every checkpoint.
7. Select a contiguous old prefix containing at least `min_blocks` after any pinned prefix.
8. Reserve summary capacity as `max(64, min(512, target_tokens // 4))` estimated tokens.
9. Select enough old content that `active_tokens - selected_tokens + summary_reserve_tokens <= target_tokens`.
10. If all eligible blocks still cannot reach that target, select the full eligible prefix when it contains at least `min_blocks`; projection remains the final hard window bound.
11. If no valid contiguous prefix exists, return `should_compress=false` with a stable reason code.

The first implementation estimates tokens as `ceil(len(content) / 4)`, matching `ContextWindowProjection`.

### ModelContextCompressor

`ModelContextCompressor` depends only on the existing `ModelProvider` protocol and a `PromptTemplate` supplied from `PromptRegistry`.

It creates a provider-neutral `ModelRequest` with:

- a distinct compression request id
- the active provider/model identity
- the versioned compression instruction
- the previous summary, when present
- the selected blocks in sequence order with block type and source
- no tool schemas
- metadata containing prompt id, version, hash, and coverage diagnostics

The model response contract is:

```json
{
  "summary": "A compact factual summary of constraints, decisions, edits, failures, and unresolved work."
}
```

The compressor accepts only a non-empty string `summary`. Missing, non-string, or blank summaries raise `ContextCompressionError(code="invalid_summary")`.

Before returning a valid summary, the compressor applies the deterministic secret-like redaction rules owned by `tool_result/`. The redacted summary and its hash are used for the checkpoint; obvious bearer tokens, environment secrets, and API-key patterns must not be persisted merely because the model repeated them. Redaction counts and kinds may be recorded as safe metadata, but raw matched values must not enter events or telemetry.

The compression prompt must instruct the model to preserve:

- user requirements and project rules
- important decisions and rejected alternatives
- files changed and relevant code state
- tool failures and diagnostic evidence
- approvals, unresolved questions, and pending work
- goal state when goal mode is active

It must exclude secrets and avoid inventing facts.

## Prompt Artifact

Add:

```text
prompts/compression/context-summary.md
```

with front matter:

```yaml
template_id: builtin.compression.context-summary
version: 1
kind: compression
```

Runtime wiring loads this prompt through the existing `PromptRegistry`. The prompt id, version, and hash enter compression request metadata and safe completion events, not the summary content itself.

## Runtime Integration

`ReActRuntime` receives optional compression dependencies:

- `compression_policy`
- `context_compressor`
- `context_max_tokens`, defaulting to the current `4000`

Compression is disabled when either policy or compressor is absent. This preserves current tests and deterministic mock scripts unless a test or host explicitly enables compression.

At the beginning of each ReAct turn, before `_build_model_request()`:

1. Evaluate compression policy against `ContextLedger.list()`.
2. If compression is unnecessary, continue normally.
3. Emit `ContextCompressionRequested` with safe counts, token estimates, coverage, prompt identity, provider id, and model id.
4. Call `ModelContextCompressor` using the same `ModelProvider` as the normal turn.
5. Validate the summary.
6. Append it with the existing `ContextLedger.append_summary_checkpoint()` API.
7. Emit `ContextCompressionCompleted` with checkpoint id, coverage, summary hash, summary character count, and prompt identity.
8. Rebuild the normal `ContextWindow` from the updated ledger.

The compression request does not count as a ReAct turn and cannot produce a `ToolCall`.

## Failure Handling

Compression is an optimization and must not make the run unavailable.

The runtime catches `ModelError` and `ContextCompressionError`, emits `ContextCompressionFailed`, and continues with the existing projection behavior.

The failure event contains only:

- compression request id
- stable error code
- provider id
- coverage candidate
- prompt id/version/hash

It must not contain provider messages, selected block content, model output, or secrets.

No checkpoint is appended after a failed compression attempt.

To avoid retrying the same failing prefix on every turn in one run, runtime records the last failed `covers_through_sequence` in ephemeral coordinator state and skips an identical retry until new eligible blocks extend the candidate prefix.

## Cache Behavior

Cache-prefix stability is the primary constraint:

- ledger history remains append-only
- compression always covers a stable old prefix
- the newest user and recent interaction blocks remain byte-identical
- a generated checkpoint is reused across later turns
- an existing checkpoint is not regenerated unless additional old blocks become eligible
- prompt version/hash makes compression behavior traceable
- normal `ModelRequestPrepared.cache_prefix_hash` is computed after compression

The first normal request after a new checkpoint necessarily has a new prefix hash. Later turns reuse that checkpoint, so the compressed prefix remains stable.

## Events And Telemetry

Add safe events:

```text
ContextCompressionRequested
ContextCompressionCompleted
ContextCompressionFailed
```

Compression model calls use a `model.compress` telemetry span distinct from normal `model.complete` spans. It records provider/model identity, `latency_ms` using the runtime's current deterministic value of `0`, usage/cache metrics, prompt identity, coverage, and stable error metadata. It never records source content or summary content.

Replay remains side-effect free. Replay invariants should reject content-bearing fields in compression lifecycle event payloads.

## Configuration

Extend normalized settings under `context`:

```toml
[context.compression]
enabled = false
trigger_ratio = 0.80
target_ratio = 0.50
min_blocks = 2
prompt_id = "builtin.compression.context-summary"
prompt_version = "1"
```

The default remains disabled. CLI host wiring now constructs the policy and compressor when `enabled=true`; tests may enable it with a mock provider.

Validation rules:

- `0 < target_ratio < trigger_ratio <= 1`
- `min_blocks >= 1`
- `max_tokens >= 1`
- prompt id and version are non-empty

Invalid compression settings fail during host/config wiring, not midway through a run.

## Test Plan

### Unit Tests

Add `tests/unit/test_context_compression.py` proving:

1. policy does not trigger below 80 percent
2. policy chooses a contiguous old prefix above threshold
3. policy protects the newest block and newest user block
4. policy starts after existing checkpoint coverage and does not summarize the checkpoint as an ordinary block
5. compressor request contains prompt identity, ordered source blocks, previous summary, and no tools
6. compressor accepts a non-empty `summary`
7. compressor rejects missing or blank summaries

### Runtime Integration Tests

Extend `tests/integration/test_react_runtime.py` proving:

1. enabled compression consumes a mock summary response before the normal decision response
2. runtime appends one summary checkpoint and then sends a projected normal request containing the checkpoint and recent blocks
3. successful compression emits requested/completed events without source or summary content
4. compression `ModelError` emits a safe failed event and the normal ReAct turn continues
5. the same failed coverage is not retried until the candidate prefix advances

### Replay Tests

Extend replay invariant tests so compression events reject payload keys such as `content`, `messages`, `summary`, `source_blocks`, `prompt`, and raw provider errors.

## Acceptance Criteria

The feature is complete when:

- automatic compression can be explicitly enabled
- old context is summarized by the configured model before normal projection
- history remains append-only
- recent and protected context remains present
- the generated checkpoint is reused instead of regenerated each turn
- compression failure does not terminate the run
- events and telemetry remain replay-safe and secret-safe
- all behavior is deterministic under `MockModelProvider`
- targeted tests and `make test` pass without network access

## Non-Goals

- separate compression model routing
- streaming compression
- hierarchical or recursive summary trees
- semantic/vector retrieval
- persistent context ledger storage
- summary quality scoring by a second model
- asynchronous background compression
- compression prompt A/B testing
