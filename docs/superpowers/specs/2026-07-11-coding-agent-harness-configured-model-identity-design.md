# Coding Agent Harness Configured Model Identity Design

Status: approved for implementation

Date: 2026-07-11

## Problem

`ModelRequest` already has provider-neutral identity fields:

- `provider_id`
- `model_id`

The runtime currently hardcodes those fields as `runtime` and `runtime-default`. That weakens the model adapter boundary because configured model metadata from `.coding-agent/settings.toml` does not reach the provider request, even though `ConfigSnapshot` already preserves `model.provider` and `model.model`.

## Design

Keep this inside existing modules:

- `config/` continues to load model identity into `ConfigSnapshot`.
- `runtime/` accepts model identity explicitly during construction.
- `cli.py` extracts model identity from the snapshot and injects it into runtime construction.
- `model/` contracts stay unchanged because `ModelRequest` already has the required fields.

Add two optional runtime constructor arguments:

```text
model_provider_id: str = "runtime"
model_id: str = "runtime-default"
```

`ReActRuntime._build_model_request()` uses these fields when constructing `ModelRequest`.

`ReActRuntime.for_test()` accepts the same optional values and passes them through.

CLI run paths call small helpers:

```text
_model_provider_id(snapshot) -> str
_model_id(snapshot) -> str
```

Those helpers read:

- `snapshot.normalized_settings["model"]["provider"]`
- `snapshot.normalized_settings["model"]["model"]`

Defaults remain compatible with `ConfigLoader.default_settings()`:

- provider: `mock`
- model: `scripted`

## Error Handling

If the setting is missing or non-string-like, the CLI helper coerces it with `str()` after using the same default values as config. This keeps the MVP deterministic and avoids introducing a new validation subsystem.

Real provider credential validation remains out of scope for this slice.

## Testing

Add tests that prove:

1. A runtime constructed with explicit model identity sends those values in the captured `ModelRequest`.
2. CLI runtime construction reads model identity from `.coding-agent/settings.toml` and stores it on the runtime instance used by the mock-provider path.

These tests should fail before implementation because runtime construction does not accept identity arguments and CLI runtime construction does not inject identity.

## Non-Goals

- Do not add OpenAI or Anthropic adapters.
- Do not add credential setup.
- Do not change `ModelProvider` or `ModelRequest` contracts.
- Do not make runtime read config files directly.
