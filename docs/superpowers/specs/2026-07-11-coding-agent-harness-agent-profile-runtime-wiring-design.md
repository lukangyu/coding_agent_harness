# Coding Agent Harness Agent Profile Runtime Wiring Design

Status: implemented

Date: 2026-07-11

## Goal

Make Coding, Plan, Review, and Research profiles change actual runtime behavior while preserving one core `ReActRuntime`.

A profile is a strategy bundle injected into the same runtime:

```text
ConfigSnapshot.agent.profile
  -> AgentProfileRegistry
  -> profile prompt + skill projection + config allowlist
  -> stable ContextLedger prefix + visible Tool menu
  -> ReActRuntime
```

This implements the previously agreed mode model: profiles inject context and tools; they do not select different agent loops.

## Current Gap

The repository defines four `AgentProfile` values and profile-driven skill projection, but production runtime assembly does not use either:

- `_runtime_from_workspace()` exposes all registered tools when `tools.visible="all"`
- `ReActRuntime` hardcodes its primary thread to profile `coding`
- model requests contain no system/profile context
- only the Coding profile prompt artifact exists
- Plan, Review, and Research therefore have no runnable behavioral difference

This makes profiles descriptive dead code rather than runtime strategies.

## Module Decision

Do not add a module.

- `agent/profile.py` owns profile records, built-ins, and registry lookup.
- `skills/manifest.py` already owns skill-to-tool projection.
- `prompts/` owns versioned system and profile prompt artifacts.
- `config/` owns the default profile setting.
- `cli.py` remains the composition root for resolving profile, prompts, and visible tools.
- `runtime/` receives the resolved profile and prompt templates; it does not resolve config or registries.
- `governance/` remains final authority after profile visibility projection.

A new `mode/`, runtime subclass, workflow engine, or capability system would duplicate existing responsibilities and is forbidden for this slice.

## AgentProfile Contract

Extend the existing record with exact profile prompt identity:

```python
AgentProfile(
    profile_id="plan",
    description="Planning profile",
    default_tool_kinds=(...),
    default_skill_ids=(...),
    profile_prompt_id="builtin.profile.plan",
    profile_prompt_version="1",
)
```

`default_tool_kinds` remains descriptive compatibility metadata. The executable default tool menu is projected from `default_skill_ids`, because skills already define exact unified `Tool` names and README/SPEC identify them as the profile menu mechanism.

Add `AgentProfileRegistry` in the same module with deterministic:

- `register`
- `get`
- `list_all`
- `built_in`

Duplicate ids and unknown lookups fail closed.

## Configuration

Add defaults:

```toml
[agent]
profile = "coding"
system_prompt_id = "builtin.system.base"
system_prompt_version = "1"
```

Profile prompt id/version come from the selected built-in `AgentProfile`; users cannot silently pair the `plan` profile with the `coding` prompt in this MVP.

Validation rules:

- `agent` must be a table
- profile, system prompt id, and system prompt version must be non-empty strings
- profile id must exist
- exact system and profile prompt versions must exist
- system prompt kind must be `system`
- profile prompt kind must be `profile`

Expected safe CLI codes:

- `agent_configuration_invalid`
- `agent_profile_not_found`
- `agent_system_prompt_not_found`
- `agent_system_prompt_invalid`
- `agent_profile_prompt_not_found`
- `agent_profile_prompt_invalid`

Errors use the existing `CliBootstrapError` JSON boundary and never echo configured values or prompt content.

## Context Injection

CLI resolves two templates and passes them with the `AgentProfile` to runtime. Runtime appends them once, in stable order, before user/tool context:

1. system prompt block
2. profile prompt block

Blocks are normal append-only `ContextBlock` values:

```text
source=system, block_type=system_prompt
source=agent,  block_type=profile_context
```

Metadata includes only prompt id, version, hash, and profile id. Prompt content stays in the context ledger and model request, not replay events or telemetry.

Model role projection is deterministic:

```text
system_prompt   -> system
profile_context -> developer
all other blocks -> context
```

The OpenAI adapter already preserves `system` and `developer` and maps harness-only `context` to `user`.

This ordering serves the cache-first requirement: profile context is a stable prefix. Changing workspace profile intentionally changes the prompt/schema prefix and therefore the cache key; turns within one configured profile keep it stable.

## Tool Menu Composition

The default visible tool names are:

```text
AgentProfile.default_skill_ids
  -> SkillRegistry.project_tool_names()
```

Then compose with config:

- `tools.visible="all"`: use the profile-projected menu
- `tools.visible=[...]`: intersect the profile menu with this explicit allowlist
- config cannot widen a profile menu
- unknown configured tool names fail with `tools_configuration_invalid`
- skill manifests referencing unregistered tools fail with `agent_profile_tools_invalid`

This keeps one unified `ToolRegistry`; profiles only control projection. `ExecutionPolicy` still enforces the resulting set and tool-specific guardrails.

Expected built-in behavior:

- Coding: workspace, edit, execution, control, artifact, worker tools
- Plan: workspace, control, artifact; no edit or command execution
- Review: workspace, control, artifact; no edit or command execution
- Research: workspace, control, artifact, scratchpad memory; no edit or command execution

## Runtime Identity

`ReActRuntime` receives `agent_profile` and uses its id for the primary `ThreadRecord` instead of hardcoding `coding`.

Provider-neutral `ModelRequest.metadata`, safe `ModelRequestPrepared` events, and `model.complete` telemetry include `profile_id` and prompt identity hashes. They do not include prompt content.

New runtime events always include a non-empty `profile_id`. Replay remains compatible with historical schema-v1 events that predate this field; when profile/template identity fields are present, replay validates their shape and rejects empty or malformed values.

## CLI Scope

`run`, `goal`, and `answer` inherit the workspace profile through their shared `_runtime_from_workspace()` composition path.

Do not add `--profile` yet. A run-level flag would be unsafe across the current process boundary because pending approval/input state does not persist the full thread profile/context strategy. Per-thread profile selection belongs with the upcoming persistent session/thread design.

`approve` and `cancel` currently do not call the model; this slice does not change their lightweight runtime construction.

## Testing

### Agent And Prompt Tests

- built-in registry contains exactly Coding, Plan, Review, Research
- each profile resolves an exact packaged profile prompt
- duplicate and unknown profile ids fail closed
- all profile prompt artifacts load independently of CWD and ship in the wheel

### Assembly Tests

- default config resolves Coding
- Plan and Research produce their expected exact tool menus
- `tools.visible` only narrows profile tools
- invalid profile, prompt, and tool settings return stable codes
- runtime receives selected profile and prompt templates

### Runtime Tests

- primary thread records the selected profile id
- first two context blocks are stable system/profile prefixes
- model roles are system/developer before user context
- Plan cannot call `apply_patch` or `run_command`
- Coding can see those tools
- model request events and telemetry carry safe profile identity

### CLI Process Tests

- a configured Plan run attempting `apply_patch` is deterministically blocked
- invalid profile setup exits `2` with safe JSON
- existing default Coding mock runs remain compatible

No test requires network access.

## Documentation

Update `SPEC.md`, `PLAN.md`, `README.md`, and `AGENT_LOG.md`. Correct any statement implying profiles already affect runtime before this wiring exists.

## Acceptance Criteria

- four built-in profiles have runnable prompt/tool differences
- one `ReActRuntime` serves every profile
- system/profile context is append-only and cache-prefix-stable
- profile tools flow through unified `ToolRegistry` and governance
- config allowlists can narrow but not widen profile capabilities
- runtime/events/telemetry identify the selected profile without prompt content
- setup failures are safe and deterministic
- default Coding behavior remains compatible
- all tests and wheel checks pass without network access

## Non-Goals

- per-run or per-thread CLI profile override
- automatic profile switching
- Plan-and-Execute as a second runtime
- custom project-defined profiles
- profile-specific model routing or decision schemas
- persistent session/thread/context storage
- worker-thread execution loops
- network research tools
