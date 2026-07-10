# Coding Agent Harness Skill Manifest Tool Menu Design

Status: planned

## Goal

Add a small MVP skill layer that lets agent profiles explicitly enable groups of existing tools without creating a second capability system.

This preserves the project decision that `Tool` is the highest-level callable abstraction:

```text
AgentProfile -> enabled skill ids -> SkillManifest -> tool names -> visible Tool menu
```

## Motivation

Mainstream coding agents usually have skills, modes, or plugins that change what the agent can do. The harness already has:

- `AgentProfile`
- `Tool`
- `ToolRegistry`
- governance and replay for tool calls

What is missing is a declarative bridge from profile intent to a visible tool menu. Without this, profile modes only filter by coarse `ToolKind`, and the system cannot explain which skill caused a tool to be exposed.

## Design

Create a new `skills/manifest.py` module with:

- `SkillManifest`
  - `skill_id`
  - `description`
  - `tool_names`
  - `prompt_ref`
  - `metadata`
- `SkillRegistry`
  - register/get/list
  - project tool names for a set of skill ids
- `built_in_skill_manifests`
  - deterministic built-ins for MVP profiles

Extend `AgentProfile` with:

- `default_skill_ids`
- `visible_tool_names(skill_registry)`

The visible tool projection should be deterministic, deduplicated, and still compatible with existing `default_tool_kinds`.

## Built-In Skills

MVP built-ins:

- `workspace_navigation`
  - `read_file`
  - `list_files`
  - `rg_search`
  - `git_status`
  - `git_diff_summary`
  - `workspace_summary`
- `code_editing`
  - `write_file`
  - `apply_patch`
  - `rollback_to_checkpoint`
- `command_execution`
  - `run_command`
- `conversation_control`
  - `ask_user`
  - `update_plan`
  - `finish`
- `scratchpad_memory`
  - `write_memory`
  - `search_memory`
- `worker_threads`
  - `spawn_worker_thread`
  - `send_worker_message`
  - `list_worker_threads`
  - `get_worker_messages`
  - `merge_worker_result`
  - `close_worker_thread`
- `artifact_access`
  - `read_artifact`
  - `list_artifacts`

## Module Boundary

`skills/` owns skill declarations and skill-to-tool projection only.

It does not:

- execute tools
- bypass `ToolRegistry`
- bypass governance
- parse model decisions
- manage prompts beyond optional `prompt_ref`
- implement plugin loading

`runtime/` can continue to depend on a visible tool name list. It does not need to understand skill internals in this slice.

## Software Engineering Patterns

- Strategy: profiles choose skill sets.
- Responsibility chain: skill projection feeds the existing tool visibility/governance chain.
- Port-adapter: future plugin manifests can adapt into the same `SkillManifest` shape.
- Open/closed principle: adding a skill adds a manifest, not a new runtime branch.

## Test Plan

Unit tests should prove:

1. built-in skill manifests expose deterministic tool sets
2. duplicate skill tool names are deduplicated and sorted
3. built-in profiles expose expected tools through skill projection
4. unknown skill ids fail closed with a clear error

## Non-Goals

- dynamic plugin loading
- remote MCP skill discovery
- skill sandboxing
- skill prompt rendering
- runtime event changes
- automatic skill selection by model
