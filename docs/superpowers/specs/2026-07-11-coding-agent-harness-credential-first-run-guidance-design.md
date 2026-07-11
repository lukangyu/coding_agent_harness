# Coding Agent Harness Credential First-Run Guidance Design

Status: implemented

Date: 2026-07-11

## Problem

The OpenAI bootstrap path fails safely when credentials are missing, but its
JSON contains only `provider_credentials_missing`. A first-time user is not told
how to set the credential securely. The course requires first-run setup,
status, update, and clear guidance without revealing secret values.

## Decision

Keep the behavior in the existing CLI bootstrap-error boundary. For the stable
`provider_credentials_missing` error and known `openai` provider, include:

```json
{
  "error": {
    "code": "provider_credentials_missing",
    "provider_id": "openai",
    "setup_command": "coding-agent-harness credentials set --workspace WORKSPACE --provider openai --secret-stdin"
  }
}
```

The command contains a literal workspace placeholder and never includes a
secret, environment value, actual path, model script, provider payload, or raw
exception. Other bootstrap errors retain their current minimal schema.

README adds a `First-Run Credential Setup` flow covering set, status, update
(set again), and clear. It states that stdin avoids command-line secret values,
but the current workspace store remains a Git-ignored owner-only plaintext
fallback rather than an encrypted keychain.

## Tests

Offline CLI tests prove:

- missing OpenAI credentials return the exact safe setup command;
- stored secret values never appear in stdout/stderr;
- status remains value-free;
- set again updates and clear removes the secret;
- README includes the complete flow and plaintext fallback warning.

No provider network call is required.
