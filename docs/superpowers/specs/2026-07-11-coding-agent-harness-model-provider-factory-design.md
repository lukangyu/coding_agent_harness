# Coding Agent Harness Model Provider Factory Design

Status: planned

## Goal

Add a small model provider factory that converts normalized model settings into a `ModelProvider` instance without changing the runtime loop.

The MVP should remain deterministic and offline by default:

```text
ConfigSnapshot.model -> ModelProviderFactory -> ModelProvider -> ReActRuntime
```

## Motivation

The harness already has provider-neutral request/response contracts, `MockModelProvider`, `ModelProviderRegistry`, and runtime model identity metadata. What is missing is the adapter boundary that a CLI or host application would use to instantiate a provider from settings.

Without that boundary, real providers can only be added by ad hoc wiring at call sites.

## Design

Create `model/factory.py` with:

- `ModelProviderFactory`
  - `create(settings, *, model_script=None)`
  - returns `MockModelProvider` when `settings["provider"] == "mock"`
  - fails closed with `ModelError(code="provider_adapter_not_configured")` for configured real providers that do not yet have adapters
- `create_model_provider(...)` convenience function

The factory must not:

- call network APIs
- read environment variables directly
- log or expose secrets
- mutate runtime state

Provider selection should be explicit and deterministic. The runtime continues to receive a ready `ModelProvider` plus configured provider/model ids.

## Boundary Decision

Use a new `model/factory.py` module.

Reason:

- `model/provider.py` owns protocol and DTO contracts.
- `model/mock_provider.py` owns deterministic scripted behavior.
- factory construction is an application adapter concern inside the model layer.

This keeps dependency direction simple:

```text
factory -> mock_provider
factory -> provider contracts
runtime -> provider protocol
```

## Error Behavior

Unsupported providers should raise:

```text
ModelError(
  code="provider_adapter_not_configured",
  provider_id=<configured provider>
)
```

The error message must mention the provider id but not include credentials, API keys, raw request messages, prompts, or provider payloads.

## Test Plan

Unit tests should prove:

1. mock settings create a `MockModelProvider` and preserve request ids
2. mock settings without an explicit script still create an exhausted deterministic mock provider
3. unsupported real provider settings fail closed with `provider_adapter_not_configured`
4. unsupported-provider error messages do not echo configured secret-like fields

## Non-Goals

- OpenAI API calls
- Anthropic API calls
- streaming responses
- credential setup commands
- provider retry/backoff
- model routing
