# Tool Result Redaction Design

Status: planned

Date: 2026-07-10

## Goal

Redact common secret-like values before tool results become observations or artifacts.

`ToolResultProcessor` already handles truncation, artifact-backed large output, command classification, and compact edit observations. The missing MVP safety layer is deterministic redaction. Tool outputs can include environment variables, bearer tokens, or API keys; those values must not enter model-visible context or persisted artifacts.

## Architecture Decision

Implement redaction in the existing `tool_result/processor.py`.

Do not add a new secret-scanning module for this slice:

- `execution/` produces raw output and should not decide what is model-safe.
- `tool_result/` owns model-safe observations.
- `artifact/` stores what `tool_result/` gives it.

Processing order:

```text
RawToolResult -> classify/summarize -> redact -> truncate -> artifact reference -> Observation
```

Redaction happens before truncation and before artifact creation, so both `Observation.content` and file-backed artifact content are redacted.

## MVP Redaction Rules

Use deterministic pattern rules:

- bearer tokens:

```text
Authorization: Bearer abc.def
Bearer abc.def
```

becomes:

```text
Authorization: Bearer [REDACTED:bearer_token]
Bearer [REDACTED:bearer_token]
```

- environment-style secrets:

```text
OPENAI_API_KEY=sk-secret
GITHUB_TOKEN=ghp_secret
DB_PASSWORD=password
```

becomes:

```text
OPENAI_API_KEY=[REDACTED:environment_secret]
GITHUB_TOKEN=[REDACTED:environment_secret]
DB_PASSWORD=[REDACTED:environment_secret]
```

- standalone OpenAI-style API keys:

```text
sk-secretvalue
```

becomes:

```text
[REDACTED:api_key]
```

## Observation Metadata

When redaction occurs, add:

```json
{
  "redaction_count": 2,
  "redaction_kinds": ["bearer_token", "environment_secret"]
}
```

If no redaction occurs, omit these fields.

## Testing Plan

Add unit tests in `tests/unit/test_execution_tool_result.py`:

1. `process_stdout` redacts bearer tokens, environment secrets, and standalone API keys.
2. Large redacted output is stored in artifacts only after redaction.
3. Existing truncation and classification tests continue to pass.

## Deferred

- configurable redaction rules
- entropy-based secret detection
- file path allow/deny policies
- governance-provided redaction rules
- reversible secure vault references
