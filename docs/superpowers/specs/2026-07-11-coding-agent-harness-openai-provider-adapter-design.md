# Coding Agent Harness OpenAI Provider Adapter Design

Status: implemented

## Goal

Add a minimal real OpenAI model provider adapter behind the existing provider-neutral `model/` port.

The runtime must continue to depend only on:

```text
ModelProvider.complete(ModelRequest dict) -> ModelResponse
```

The OpenAI-specific request shape, authentication header, Responses API endpoint, tool schema translation, and response normalization belong in `model/openai_provider.py`.

## Source Notes

OpenAI's current API reference exposes response creation through the Responses API. The response request accepts model input messages, and the `tools` field can include custom function tools. Function call outputs contain a `function_call` item with `name` and JSON `arguments`.

Design implication:

- use `/v1/responses`
- translate visible harness tools to OpenAI function tools
- translate one OpenAI `function_call` back into the harness decision shape
- disable parallel function calls for MVP because the runtime currently handles one tool call per turn

## Module Boundary

Use a new file:

```text
model/openai_provider.py
```

Reason:

- OpenAI payload details are provider protocol concerns, not runtime concerns.
- `runtime/` already emits provider-neutral `ModelRequest` dictionaries.
- `decision/` should still parse the normalized harness decision shape, not OpenAI response objects.
- `config/` remains secret-free.
- `ModelCredentialStore` remains the credential boundary for future host wiring.

## Provider Contract

`OpenAIModelProvider` accepts:

- `api_key`
- `model_id`
- optional `base_url`, defaulting to `https://api.openai.com/v1`
- optional `timeout_seconds`
- optional transport for deterministic tests

`complete(request)`:

1. builds a Responses API payload:
   - `model`
   - `input`
   - `tools`
   - `parallel_tool_calls: false`
2. sends `POST {base_url}/responses`
3. normalizes successful responses into `ModelResponse`
4. converts HTTP, invalid JSON, malformed function arguments, and malformed response shapes into `ModelError`

## Payload Mapping

Input messages:

```text
{role, content} -> {type: "message", role, content: [{type: "input_text", text}]}
```

Tool schemas:

```text
{name, description, input_schema} ->
{
  "type": "function",
  "name": name,
  "description": description,
  "parameters": input_schema
}
```

OpenAI function call response:

```text
{type: "function_call", name, arguments} ->
{"decision": {"tool_name": name, "args": parsed_arguments}}
```

OpenAI text response:

```text
output_text JSON -> parsed JSON decision
output_text plain text -> finish decision with message
```

The plain-text fallback is intentionally provider-local. Runtime still receives a normal decision and does not learn about OpenAI response types.

## Factory Wiring

Extend `ModelProviderFactory.create()` with an optional `credential_store` parameter.

- `provider="mock"` keeps current behavior.
- `provider="openai"` requires an explicit model id and a credential store containing an `openai` secret.
- missing credentials fail closed with `ModelError(code="provider_credentials_missing")`.
- missing model ids fail closed with `ModelError(code="provider_configuration_invalid")`.
- unsupported providers still fail with `provider_adapter_not_configured`.

This keeps `ConfigSnapshot` secret-free while allowing host code to opt into real providers explicitly.

## Test Plan

Unit tests should prove:

1. `OpenAIModelProvider` sends a Responses API payload with model, input messages, function tools, auth header, and `parallel_tool_calls: false`.
2. an OpenAI `function_call` output becomes a canonical harness decision.
3. JSON `output_text` becomes the parsed harness decision.
4. plain `output_text` becomes a `finish` decision.
5. malformed function-call arguments become `ModelError(code="provider_response_invalid")`.
6. the factory creates OpenAI provider only when the credential store contains a secret and a model id.
7. missing credentials or model configuration fail closed.

## Non-Goals

- streaming
- retries and rate-limit backoff
- OpenAI built-in tools
- multi-tool response handling
- vision/file/audio input
- environment variable credential discovery
- SDK dependency
