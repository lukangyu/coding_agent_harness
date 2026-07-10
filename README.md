# Coding Agent Harness

This repository contains a self-coded deterministic Coding Agent Harness for the AI4SE final project.

The harness implements its own ReAct runtime, context projection, mock model provider, decision parser, unified tool registry, governance policy, execution handlers, feedback observations, memory, goal supervision interface, event replay, and telemetry scaffolding.

## Install

```bash
pip install -e ".[dev]"
```

## Test

```bash
make test
```

The tests use `MockModelProvider` and do not require network access or real model credentials.

## CLI

```bash
python -m coding_agent_harness.cli config-check --workspace .
python -m coding_agent_harness.cli replay --events .coding-agent/events.jsonl
```

## Credentials

The MVP uses only the mock provider. No API keys are required.

Future real provider support must keep credentials outside committed files, avoid printing secret values, provide setup/update/clear/status flows, and redact secrets from events, observations, telemetry, and artifacts.

## Security Boundaries

Governance runs before execution. Hidden tools are denied. Dangerous shell commands such as destructive recursive deletion are intercepted before execution. Workspace handlers reject path traversal outside the workspace.

## Known Limits

- Real OpenAI/Anthropic providers are deferred.
- Docker sandboxing is not implemented.
- Vector/RAG memory is deferred.
- Web UI and remote MCP are deferred.
- The MVP runtime is sequential and supports one tool call per turn.

## Distribution

The repository includes a Dockerfile as the initial distribution asset.
