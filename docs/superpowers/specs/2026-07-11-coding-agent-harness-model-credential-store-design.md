# Coding Agent Harness Model Credential Store Design

Status: implemented

## Goal

Add a small provider credential store and CLI boundary for future real model adapters.

The MVP still does not call real provider APIs:

```text
CLI credentials command -> ModelCredentialStore -> future provider adapters
```

## Motivation

The harness has provider-neutral model contracts and a `ModelProviderFactory` that fails closed for unconfigured real providers. What is missing is a safe local place to set, inspect, and clear provider credentials before real adapters exist.

Credential handling should be explicit and separate from normal config snapshots:

- config stores provider/model ids
- credential store stores secret material
- status output never prints secret values
- runtime/replay/telemetry do not receive raw credentials

## Design

Create `model/credentials.py` with:

- `ProviderCredentialStatus`
  - `provider_id`
  - `configured`
  - `secret_ref`
- `ModelCredentialStore`
  - `set(provider_id, secret)`
  - `status(provider_id)`
  - `clear(provider_id)`

The default CLI path is:

```text
.coding-agent/credentials.json
```

The file is local workspace state, not a committed source file. The store should write with user-only file mode where the platform supports it.

## CLI

Add:

```text
credentials set --workspace . --provider openai --secret-stdin
credentials status --workspace . --provider openai
credentials clear --workspace . --provider openai
```

`set --secret-stdin` reads the secret from standard input. The CLI should not accept a raw secret command-line argument in this MVP.

JSON output should include:

- `provider_id`
- `configured`
- `secret_ref`

It must not include the secret.

## Storage Shape

The MVP stores a JSON object keyed by provider id:

```json
{
  "openai": {
    "secret": "...",
    "secret_ref": "workspace:openai"
  }
}
```

This is not encrypted storage. It is a deterministic local development store with restricted file permissions. Production adapters can replace it later with OS keychain or external secret managers behind the same interface.

## Module Boundary

Use `model/credentials.py`.

Reason:

- `config/` must remain safe to hash and replay without secrets.
- `model/` owns provider integration boundaries.
- `runtime/` should not know credential storage exists until real adapters require it.
- `eval/` and telemetry must never depend on raw credentials.

## Test Plan

Unit tests should prove:

1. setting a provider secret stores a configured status without exposing the secret in status
2. clearing a provider removes configured status
3. invalid provider ids are rejected to prevent path/key abuse
4. the credential file is created under the workspace-local store path

CLI tests should prove:

1. `credentials set --secret-stdin` stores a secret without printing it
2. `credentials status` reports configured state without printing it
3. `credentials clear` clears configured state

## Non-Goals

- real OpenAI/Anthropic API calls
- OS keychain integration
- encryption at rest
- environment variable discovery
- provider retry/backoff
- printing secret previews
