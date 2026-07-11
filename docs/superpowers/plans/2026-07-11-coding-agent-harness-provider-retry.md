# Provider Retry Implementation Plan

**Goal:** Add deterministic bounded retry for transient provider failures across normal turns, compression, and Workers.

**Architecture:** Extend safe ModelError classification, add one Model-domain Retry Decorator/Strategy, compose it in ModelProviderFactory, and project bounded summaries through existing runtime/compression telemetry and events.

## Task 1: Retry Contracts And Decorator

- [ ] Add failing policy tests for bounds, disabled behavior, exponential delay, and Retry-After override.
- [ ] Add failing Decorator tests for same request identity, transient recovery, permanent failure, exhaustion, and arbitrary exceptions.
- [ ] Confirm red tests.
- [ ] Extend ModelError with validated retry fields and safe summary.
- [ ] Add `model/retry.py` with policy, records, sleeper port, and `RetryingModelProvider`.
- [ ] Preserve the existing ModelProvider protocol and response content contract.
- [ ] Run retry/model tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: retry transient model failures`.

## Task 2: OpenAI Classification And Factory Config

- [ ] Add failing transport tests for retryable HTTP statuses, permanent 4xx, timeout/network errors, invalid responses, and Retry-After.
- [ ] Add failing factory/config tests for disabled, enabled, malformed, and bounded retry settings.
- [ ] Confirm red tests.
- [ ] Classify OpenAI transport failures into safe ModelError retry metadata.
- [ ] Add default `[model.retry]` settings and optional factory Decorator composition.
- [ ] Keep credentials/configuration/response errors permanent.
- [ ] Run OpenAI/factory/config tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: configure provider retry policy`.

## Task 3: Runtime And Compression Observability

- [ ] Add failing runtime tests for retry success, exhaustion, safe observations, events, and aggregate telemetry.
- [ ] Add failing compression tests for retry success/exhaustion and identical-coverage suppression after exhaustion.
- [ ] Add failing Worker test proving the decorated provider is reused.
- [ ] Confirm red tests.
- [ ] Project provider_retry summaries from ModelResponse/ModelError without provider-specific branches.
- [ ] Retain retry summary in CompressionResult and compression events/telemetry.
- [ ] Preserve one ModelRequestPrepared and final response/error ordering.
- [ ] Run runtime/compression/Worker tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: observe provider retry outcomes`.

## Task 4: Replay And CLI Safety

- [ ] Add failing replay tests for valid/invalid retry event payloads.
- [ ] Add failing CLI tests for enabled retry recovery, invalid settings, and content-free traces.
- [ ] Confirm red tests.
- [ ] Add offline `model_retry_event_payload` invariant and increase invariant count to 15.
- [ ] Verify real retry traces pass replay without provider execution.
- [ ] Verify retry settings and failures never disclose request/error/credential content.
- [ ] Run replay/CLI tests, `make test`, and `git diff --check`.
- [ ] Commit as `feat: validate provider retry traces`.

## Task 5: Documentation And Verification

- [ ] Mark design implemented.
- [ ] Update SPEC/PLAN/README/AGENT_LOG with retry policy, classification, cache, observability, and limits.
- [ ] Run focused model/OpenAI/config/runtime/compression/Worker/replay/CLI tests.
- [ ] Run `make test`, `git diff --check`, incomplete-marker scan, and wheel smoke test.
- [ ] Commit as `docs: record provider retry`.
- [ ] Audit a clean worktree.
