# OpenAI-Compatible Relay Provider Design

## Decision

Add one `openai_compatible` provider strategy to the existing Model port. It
uses the existing HTTP transport, credential store, retry decorator, telemetry,
and Runtime assembly. It is not a second model subsystem.

## Configuration

```toml
[model]
provider = "openai_compatible"
base_url = "https://relay.example.com/v1"
protocol = "chat_completions"
model = "deepseek-v3"
timeout_seconds = 60
```

- `base_url` is an absolute `http` or `https` URL with no embedded credentials,
  query, or fragment; trailing slashes are normalized.
- `protocol` is exactly `chat_completions` or `responses`.
- `model` is opaque and sent unchanged, allowing relay-specific model aliases.
- `timeout_seconds` is an integer in the bounded provider timeout range.
- `stream` is a strict boolean, defaults to `false`, and enables SSE when true.
- the API key is never a TOML setting. It is written through:

```bash
printf "%s" "$RELAY_API_KEY" | \
  coding-agent-harness credentials set \
  --workspace . --provider openai_compatible --secret-stdin
```

## Protocol Mapping

`responses` retains the existing `/responses` payload and parser.

`chat_completions` sends `/chat/completions` with:

- `model`
- standard `messages`
- `tools` as `{type: "function", function: ...}` when visible Tools exist
- `tool_choice: "auto"` and `parallel_tool_calls: false`

The adapter converts `choices[0].message.tool_calls[0]` into the existing
canonical decision shape. Text content is parsed as the normal decision JSON or
is converted to `finish`, matching the existing Responses behavior. Chat usage
fields (`prompt_tokens`, `completion_tokens`, `total_tokens`) are normalized to
the provider-neutral usage schema.

## Streaming

Both protocols support opt-in SSE. Responses events accumulate
`response.output_text.delta` and function-call argument deltas; Chat events
accumulate `choices[0].delta.content` and indexed `tool_calls` fragments. Text
deltas may be observed by Runtime/TUI, but function calls remain private to the
adapter until the stream completes and argument JSON validates. The adapter
then returns the same canonical `ModelResponse` used by non-streaming code.

Delta content is transient and is not written to EventStore, telemetry, or
ContextLedger. Final response metadata contains bounded stream diagnostics.
Retries are permitted only before any text delta reaches the observer.

## Security And Failure Handling

The Factory validates settings before it resolves credentials or calls the
transport. Missing compatible credentials return the stable code
`provider_credentials_missing` with an executable, secret-free setup command.
HTTP/network errors retain their existing retry classification. Event,
Observation, telemetry, and CLI errors record only stable codes and provider
identity, never relay URL, request body, headers, or key.

## Acceptance

1. A recorded Chat Completions request uses custom base URL and model unchanged.
2. A recorded tool call and text response normalize to canonical decisions.
3. `responses` remains available for compatible endpoints.
4. Invalid protocol, URL, model, timeout, and credential settings fail closed.
5. Runtime, compression, and Worker paths continue using one decorated Model
   provider.
