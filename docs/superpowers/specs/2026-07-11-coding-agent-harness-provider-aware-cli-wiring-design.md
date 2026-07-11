# Coding Agent Harness Provider-Aware CLI Wiring Design

Status: draft for review

Date: 2026-07-11

## Goal

Make the existing `run`, `goal`, and `answer` CLI workflows capable of using either the deterministic mock provider or a configured real provider without adding duplicate commands or provider branches to `ReActRuntime`.

The provider is selected only from the immutable config snapshot:

```text
.coding-agent/settings.toml
  -> ConfigSnapshot.model.provider
  -> ModelProviderFactory
  -> ReActRuntime(ModelProvider)
```

CLI flags do not override provider identity.

## Architecture Decision

Keep host assembly in the existing `cli.py` module for this slice.

Reasons:

- `cli.py` already owns config loading, workspace-local stores, runtime construction, and process exit behavior.
- `model/factory.py` already owns settings-to-provider construction and must remain the only provider creation strategy.
- `runtime/` must remain provider-neutral and receive an already constructed `ModelProvider`.
- adding a top-level `application/`, `bootstrap/`, or second runtime factory for three CLI paths would add structure without an independent domain responsibility.

Refactor the current `_runtime_from_script()` helper into one provider-aware assembly helper instead of adding a parallel live-provider path.

## CLI Contract

The existing commands remain:

```text
run
goal
answer
```

No `run-live`, `goal-live`, `--live`, or `--provider` option is added.

`--model-script` becomes optional at the parser level and is validated against `ConfigSnapshot.model.provider`:

| Config provider | `--model-script` | Result |
|---|---:|---|
| `mock` | present | load deterministic script and run |
| `mock` | absent | fail with `model_script_required` |
| non-`mock` | absent | construct provider through `ModelProviderFactory` |
| non-`mock` | present | fail with `model_script_not_allowed` |

The config snapshot is the single source of provider/model identity. A CLI flag cannot silently change it.

## Runtime Assembly

Replace:

```python
_runtime_from_script(workspace, model_script_path)
```

with:

```python
_runtime_from_workspace(
    workspace: Path,
    model_script_path: Path | None,
    provider_factory: ModelProviderFactory | None = None,
) -> ReActRuntime
```

Assembly steps:

1. Load `ConfigSnapshot` once.
2. Read `model.provider` and `model.model` once from the snapshot.
3. Validate the script/provider combination before reading credentials or constructing a provider.
4. For `mock`, parse the script as a JSON array and call `ModelProviderFactory.create(settings, model_script=script)`.
5. For a real provider, call `ModelProviderFactory.create(settings, credential_store=_credential_store(workspace))`.
6. Construct `ReActRuntime` directly with the returned provider.
7. Inject the same visible tools, turn budget, model identity, approval store, and user-input store currently used by `_runtime_from_script()`.

The optional factory argument is a test seam for deterministic host-wiring tests. It is not a second provider registry or runtime strategy.

## Resume Workflows

`answer` resumes the ReAct loop and therefore uses the same provider-aware assembly helper as `run` and `goal`.

`approve` and `cancel` do not invoke the model in their current MVP behavior, so they continue constructing a deterministic runtime without real provider credentials. This slice does not expand approval resume into an additional model turn.

## Safe CLI Errors

Introduce a small CLI-local error contract:

```python
class CliBootstrapError(RuntimeError):
    code: str
    provider_id: str | None
```

Expected stable error codes:

- `model_script_required`
- `model_script_not_allowed`
- `model_script_invalid`
- `model_script_not_found`
- existing `ModelError.code` values such as `provider_credentials_missing`, `provider_configuration_invalid`, and `provider_adapter_not_configured`

`main()` catches only expected bootstrap/config/provider errors for `run`, `goal`, and `answer`. It writes one JSON object to stderr and returns exit code `2`:

```json
{
  "error": {
    "code": "provider_credentials_missing",
    "provider_id": "openai"
  }
}
```

The output must not include:

- raw exception messages
- credential values
- model script content
- provider response bodies
- context or prompt content

Unexpected programming errors are not converted into successful run results.

## OpenAI Role Normalization

Harness `ModelRequest.messages` currently use internal roles such as `context`. The OpenAI adapter must not forward unsupported internal role names directly.

`OpenAIModelProvider` maps roles at the protocol boundary:

```text
system     -> system
developer  -> developer
user       -> user
assistant  -> assistant
context    -> user
unknown    -> user
```

The original source/block identity remains available in provider-neutral message metadata and event diagnostics; it does not need to become an OpenAI role.

This mapping belongs in `model/openai_provider.py`, not in runtime or context projection.

## Credential Boundary

Real-provider construction receives the existing workspace-local `ModelCredentialStore`:

```text
.coding-agent/credentials.json
```

`ConfigSnapshot` remains secret-free. CLI errors, events, telemetry, and run output do not contain raw credentials.

The CLI does not add environment-variable discovery in this slice.

## Testing

### Unit Tests

Extend model-provider tests to prove:

1. internal `context` messages map to OpenAI `user` input messages
2. supported public roles remain unchanged
3. unknown internal roles fail safe by mapping to `user`

### Host-Wiring Tests

Extend CLI/config tests to prove without network access:

1. mock provider requires a script
2. mock script must be a JSON array
3. real provider rejects a script before credential/provider construction
4. configured OpenAI provider is constructed through `ModelProviderFactory` and the credential store
5. provider/model ids from `ConfigSnapshot` reach `ReActRuntime`
6. `run`, `goal`, and `answer` call the same assembly helper

A recording/fake provider factory is injected into `_runtime_from_workspace()` for construction tests. Existing OpenAI transport tests remain the proof of request normalization without network access.

### CLI Process Tests

Subprocess tests should prove:

1. mock `run` without `--model-script` exits `2` with `model_script_required`
2. OpenAI `run` with `--model-script` exits `2` with `model_script_not_allowed`
3. OpenAI `run` without stored credentials exits `2` with `provider_credentials_missing`
4. stderr JSON never includes secret-like settings or credential values
5. existing mock run/goal/answer commands remain backward compatible

No test performs a network request.

## Documentation

Update:

- `SPEC.md`: provider selection and host wiring
- `PLAN.md`: provider-aware CLI construction completion
- `README.md`: mock and OpenAI invocation examples, setup order, safe error behavior, known limits
- `AGENT_LOG.md`: design, red/green evidence, final test count

## Acceptance Criteria

The slice is complete when:

- `run`, `goal`, and `answer` accept optional `--model-script`
- config is the only provider/model source
- mock mode requires a script
- real-provider mode rejects scripts
- OpenAI mode uses workspace credentials through `ModelProviderFactory`
- runtime remains provider-neutral
- OpenAI adapter normalizes internal roles
- expected setup failures return safe JSON and exit code `2`
- existing deterministic CLI workflows remain compatible
- all tests pass without network access

## Non-Goals

- environment-variable credential discovery
- interactive first-run credential prompts
- provider selection flags
- multiple provider fallback or model routing
- provider retries, backoff, or streaming
- Anthropic or Gemini adapters
- automatic context-compression assembly in CLI
- changing approval/cancel semantics
