# Coding Agent Harness Provider Retry Design

Status: implemented

Date: 2026-07-11

## Goal

Add bounded provider-neutral retry for transient model failures without duplicating loops in Runtime, compression, or Worker execution.

```text
Runtime / Compressor / Worker
  -> RetryingModelProvider Decorator
       -> ModelRetryPolicy
       -> underlying ModelProvider adapter
       -> same ModelRequest on each attempt
  -> ModelResponse or final ModelError with safe retry summary
```

This is provider-call resilience, not semantic decision repair, model routing, fallback selection, or a second agent loop.

## Current Gap

Every `ModelError` currently terminates a normal turn immediately or causes context compression to fall back immediately. The implementation has no distinction between transient and permanent failures:

- HTTP 429 and HTTP 401 both become `provider_request_failed`
- network timeout and malformed provider response have no retry classification
- config has no bounded retry policy
- ordinary turns, compression, and Workers would need duplicated retry loops
- telemetry/events cannot report retry count or exhaustion

The existing decision repair and invalid-decision feedback mechanisms are semantic agent behavior and remain separate.

## Module Decision

Add one module inside the existing Model domain:

```text
model/retry.py            retry policy, safe records, sleeper port, provider Decorator
model/provider.py         extend ModelError with adapter-owned retry metadata
model/openai_provider.py  classify protocol/transport failures
model/factory.py          optional Decorator composition from model.retry settings
runtime/react_runtime.py  project retry summaries into events/telemetry
context/compression.py    retain response retry summary
eval/replay.py            validate retry event payloads
```

`model/retry.py` is justified because retry is a reusable provider-level Decorator and Strategy. Putting the loop in Runtime would bypass compression and duplicate behavior in other provider consumers. Putting it in the OpenAI adapter would prevent reuse by future adapters and Mock/Fake providers.

Do not add a new top-level module, provider router, circuit breaker, distributed queue, async scheduler, or model fallback graph.

## ModelError Contract

Extend `ModelError` with safe optional fields:

```text
retryable: bool = false
retry_after_ms: int | null
status_code: int | null
retry_summary: ModelRetrySummary | null
```

The adapter owns `retryable`, `retry_after_ms`, and `status_code`. The retry Decorator owns `retry_summary`. Raw response bodies, headers, exception text, URLs, credentials, and request payloads are never included.

Invalid field types or bounds fail locally when constructing `ModelError`; retry delay is bounded to 60 seconds at the contract boundary.

## Retry Policy

`ModelRetryPolicy` is immutable:

```text
enabled: bool
max_attempts: 1..5, default 3
base_delay_ms: 0..5000, default 250
max_delay_ms: base..10000, default 2000
```

`max_attempts` includes the initial call. Disabled policy always performs exactly one attempt.

For failure at attempt `n`, the delay is:

```text
min(max_delay_ms, retry_after_ms or base_delay_ms * 2^(n-1))
```

There is no jitter in the deterministic Harness. A `Sleeper` Protocol receives delay milliseconds; production uses `time.sleep`, tests use a recording no-wait sleeper.

## Retrying Provider Decorator

`RetryingModelProvider` implements the existing `ModelProvider.complete(request)` port.

Rules:

- pass the same request object and request id on every attempt
- retry only `ModelError(retryable=true)` while attempts remain
- never retry arbitrary exceptions
- never retry a successful response normalization
- append one bounded safe `ModelRetryRecord` per failed attempt
- return the underlying `ModelResponse` with namespaced `metadata.provider_retry`
- on final failure, rethrow a `ModelError` preserving code/provider/message/classification and adding the summary

`ModelRetrySummary` contains:

```text
attempt_count
retry_count
error_codes
delays_ms
exhausted
```

At most five attempts are representable. Error codes are bounded stable identifiers. The successful no-retry path still has `attempt_count=1`, but hosts need only emit retry events when `retry_count > 0`.

## OpenAI Error Classification

`UrllibJSONTransport` maps failures as follows:

```text
408                         provider_timeout, retryable
409                         provider_conflict, retryable
429                         provider_rate_limited, retryable
500..599                    provider_unavailable, retryable
other HTTP 4xx              provider_request_rejected, permanent
TimeoutError                provider_timeout, retryable
other OSError               provider_request_failed, retryable
invalid JSON/response shape provider_response_invalid, permanent
```

Numeric `Retry-After` seconds are converted to bounded milliseconds. Date-form Retry-After is ignored rather than introducing wall-clock parsing into deterministic policy.

Authentication/configuration errors raised before transport remain permanent.

## Configuration And Composition

Workspace settings:

```toml
[model.retry]
enabled = false
max_attempts = 3
base_delay_ms = 250
max_delay_ms = 2000
```

Retry is disabled by default to preserve deterministic mock scripts and avoid surprising waits. `ModelProviderFactory` constructs the underlying provider first, validates retry settings, and wraps it only when enabled.

Because CLI creates one provider before context compressor and Runtime assembly, the same Decorator instance is injected into normal turns, compression, and Worker runtimes. Runtime contains no provider-specific retry branch.

Invalid retry settings fail before model execution as `provider_configuration_invalid`, using the existing safe CLI bootstrap path.

## Runtime And Compression Observability

For normal model calls:

- `ModelRetryCompleted` is emitted before `ModelResponseReceived` after successful retry
- `ModelRetryExhausted` is emitted before final `ModelErrorReceived`
- failed permanent first attempt emits neither retry event
- the aggregate `model.complete` span includes `provider_retry`
- final model observation metadata includes attempt/retry/exhaustion counts

For compression:

- `CompressionResult` retains `provider_retry`
- `ContextCompressionCompleted` and `model.compress` metadata include the summary after retry
- final retry exhaustion is attached to `ContextCompressionFailed` and its telemetry
- the existing identical-coverage suppression still applies only after the decorated provider exhausts its own attempts

Retry event payload:

```text
request_id
attempt_count
retry_count
error_codes
delays_ms
exhausted
```

No retry event contains model input, output, error messages, response bodies, or headers.

Replay adds one `model_retry_event_payload` invariant, increasing the suite from 14 to 15 classes. Existing request/response ordering remains unchanged because only final response/error consumes the prepared request.

## Cache And Idempotency

Every attempt uses the exact same provider-neutral request, including request id, message order, pinned context, tool schemas, and cache prefix hash. Retry does not append ContextLedger blocks between attempts and therefore does not perturb prompt-cache identity.

Model completion is assumed idempotent only at the request boundary. A timeout may occur after a provider accepted work; the Harness may receive duplicate billed generations. This limitation is documented. Tool side effects are unaffected because no model response is dispatched until one attempt returns successfully.

## Security And Limits

- API keys remain inside adapters and are never copied into retry metadata
- only stable error codes/status integers are retained
- Retry-After is bounded
- no arbitrary exception is retried
- no unbounded loop, jitter, or background retry task
- cancellation during synchronous sleep is deferred
- aggregate retry metadata is bounded and JSON serializable
- retry cannot change Tool visibility, governance, prompts, or model routing

## Test Strategy

- policy bounds and deterministic exponential/server delay
- same request identity across attempts
- transient success after one or more failures
- permanent failure without retry
- exhausted retry preserving safe final error classification
- arbitrary exception passthrough
- OpenAI HTTP/timeout/network/response classification and Retry-After parsing
- factory disabled/enabled/invalid config behavior
- CLI/runtime successful retry and exhausted retry observations/events/telemetry
- compression retry success and exhaustion
- Worker reuse of the decorated provider
- retry event payload replay invariant
- event/telemetry absence of raw provider messages and request content

All tests use fake providers/transports/sleepers without network access or real delay.

## Acceptance Criteria

- transient provider failures retry deterministically within configured bounds
- permanent failures are attempted once
- normal turns, compression, and Workers reuse one Decorator
- every attempt preserves exact request identity and does not alter ContextLedger
- OpenAI errors carry correct retry classification
- retry summaries are safe, bounded, evented, and telemetered
- invalid config fails before provider execution
- replay validates retry payloads without calling a provider
- fallback routing and semantic retries remain separate and deferred
- focused tests and `make test` pass without network access
