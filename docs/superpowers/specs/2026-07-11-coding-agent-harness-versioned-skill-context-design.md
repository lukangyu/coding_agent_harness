# Coding Agent Harness Versioned Skill Context Design

Status: implemented

Date: 2026-07-11

## Goal

Complete the Skill mechanism already implied by `SkillManifest.prompt_ref`: active profile skills must contribute deterministic, versioned instructions as well as Tool names.

```text
AgentProfile.default_skill_ids
  -> SkillRegistry
  -> Tool names -> ToolRegistry / governance
  -> prompt refs -> PromptRegistry
  -> one immutable SkillContext bundle
  -> pinned ContextLedger block
  -> ContextWindow / model request
```

This remains one ReAct runtime and one Tool system. A Skill is declarative context plus a projection over existing Tools, not a callable runner, plugin runtime, or hidden host-agent feature.

## Current Gap

The current implementation resolves profile Skill ids only into Tool names. Every built-in `SkillManifest` declares a `prompt_ref`, but:

- no Skill prompt templates are packaged
- `PromptRegistry` cannot resolve an exact prompt reference
- runtime assembly ignores `prompt_ref`
- ContextLedger contains only system/profile pinned instructions
- Worker runtimes do not receive Skill instructions
- request telemetry cannot identify the exact Skill context versions/hashes

Consequently, changing a profile's Skill list changes its Tool menu but provides no capability-specific operating guidance. The current Skill mechanism is therefore only a Tool grouping mechanism.

## Module Decision

Use the existing modules:

```text
skills/manifest.py       validate/project Skill manifests and build SkillContext
prompts/registry.py      resolve exact <template-id>@<version> references
prompts/templates/skills package-owned built-in Skill instructions
context/ledger.py        preserve or append immutable pinned Skill context
context/projection.py    project every pinned block as a stable prefix
runtime/react_runtime.py consume a preassembled SkillContext
cli.py                   compose Profile + SkillRegistry + PromptRegistry
```

No new top-level module is justified. Do not add a Skill executor, dynamic plugin loader, Skill-specific Tool dispatcher, mutable prompt store, or second context ledger.

## Prompt References

`SkillManifest.prompt_ref` remains the manifest contract and uses:

```text
<template-id>@<version>
```

The split is performed from the final `@`, so template ids may contain punctuation such as `builtin:skills/workspace_navigation`. Both id and version must be non-empty. Resolution is exact; Skill assembly never selects the latest version implicitly.

`PromptRegistry.resolve_ref()` owns parsing and exact lookup. Missing, malformed, or wrong-kind templates fail before runtime construction with a stable safe bootstrap error. Optional `prompt_ref=None` remains valid for a deliberately Tool-only external manifest, but every built-in Skill must have one resolvable `kind=skill` template.

## Skill Context Value

Add an immutable `SkillContext` value in `skills/manifest.py`:

```text
SkillContext
  skill_ids: ordered active Skill ids
  content: deterministic aggregate instructions
  prompt_refs: ordered exact references
  prompt_hashes: Skill id -> SHA-256 content hash
  content_hash: SHA-256 aggregate hash
```

`SkillRegistry.build_context(skill_ids, prompt_registry)`:

- resolves Skills in profile declaration order
- rejects unknown Skill ids through the existing fail-closed behavior
- skips only manifests with `prompt_ref=None`
- resolves exact prompt versions and requires `kind=skill`
- emits one section per Skill with stable headings and separators
- returns `None` only when no selected Skill has prompt content

The aggregate is one context block rather than one block per Skill. This keeps the pinned request prefix compact while retaining per-Skill version/hash metadata.

## Built-In Skill Instructions

Package one concise version-1 prompt for each built-in Skill:

- artifact access
- code editing
- command execution
- conversation control
- scratchpad memory
- worker threads
- workspace navigation

Instructions describe operating constraints and correct use of the capability. They do not redefine Tool schemas, grant permissions, bypass governance, or claim unavailable Tools. Tool schemas remain the authoritative callable menu.

## Context And Cache Behavior

For a new Thread, pinned model context is:

```text
system_prompt
profile_context
skill_context
```

`skill_context` uses source `skills`, block type `skill_context`, and safe metadata containing ordered Skill ids, exact refs, individual hashes, aggregate hash, and `pinned=true`. It maps to the provider-neutral `developer` role like profile context.

`context_template_hashes` adds namespaced keys `skill:<skill_id>` beside `system` and `profile`. Model-request events and telemetry continue to record hashes only, never Skill prompt content.

The profile Skill set and exact prompt refs are immutable for a Thread. Reusing the same Thread reproduces the same pinned block and cache prefix. A changed existing bundle fails with `thread_context_incompatible` instead of silently changing prior instructions.

## Append-Only Upgrade Behavior

Existing persisted Threads may contain the old two-block system/profile prefix followed by normal history. Rewriting or inserting a record would violate ContextLedger append-only semantics.

`ensure_pinned_prefix` is extended narrowly:

- verify every already-present expected pinned block byte-for-byte
- append a missing trailing expected pinned block
- reject missing middle blocks, reordered blocks, duplicates, or conflicting content/metadata
- return expected pinned blocks in seed order

`ContextWindowProjection` always emits pinned visible blocks first in ledger sequence order, followed by ordinary context. Thus an upgraded `skill_context` appended after old history becomes part of the stable model prefix without rewriting the ledger. Compression already excludes all pinned blocks.

This migration changes the cache prefix once for an old Thread, then remains stable.

## Runtime And Worker Composition

CLI host assembly resolves the primary Profile's SkillContext together with its visible Tool menu and versioned system/profile prompts. Runtime receives the immutable result and performs no file or registry lookup for the primary Thread.

Worker creation continues to use the same ReActRuntime. It resolves the Worker's immutable built-in Profile and corresponding built-in SkillContext, then intersects visible Tools with the parent permission ceiling. Nested Worker management remains denied. Skill instructions never expand the effective Tool set or governance permissions.

Test construction may omit all prompt context as today. If system/profile prompts are provided, SkillContext may be absent only for a profile whose selected manifests intentionally have no prompt content.

## Failure And Security Behavior

- malformed prompt ref: `agent_skill_prompt_invalid`
- missing exact Skill prompt: `agent_skill_prompt_not_found`
- resolved non-Skill template: `agent_skill_prompt_invalid`
- unknown Skill or unregistered Tool: existing `agent_profile_tools_invalid`
- changed persisted Skill context: `thread_context_incompatible`

Errors exposed by CLI contain only stable codes and provider identity. Skill prompt content is not copied into events or telemetry. Prompt templates are trusted package/configuration artifacts, but they cannot bypass Tool visibility, policy, approvals, Hooks, sandboxing, or execution dispatch.

## Test Strategy

- exact prompt-ref parsing, including malformed refs and ids containing punctuation
- packaged built-in Skill template ids, kinds, versions, and hashes
- deterministic SkillContext order/content/hash and Tool-only manifests
- CLI assembly failure for missing, malformed, and wrong-kind Skill prompts
- pinned primary Skill context and developer-role model projection
- cache/template hash metadata without raw prompt content in events/telemetry
- append-only upgrade of a persisted two-block Thread
- changed bundle rejection on Thread resume
- compression exclusion and prefix preservation
- Worker profile Skill context with parent Tool ceiling unchanged
- wheel contains all built-in Skill prompt artifacts

All tests use local registries and mock providers without network access.

## Acceptance Criteria

- built-in Skills contribute exact versioned instructions and existing Tool names
- Skill context is one deterministic immutable pinned bundle
- Tool schemas, governance, and ToolRegistry remain authoritative
- primary and Worker runtimes receive profile-appropriate Skill context
- old two-block Threads upgrade append-only and then keep a stable prefix
- changed persisted Skill instructions fail closed
- events and telemetry expose hashes/identity but no prompt content
- no new top-level module or Skill runtime is introduced
- focused tests and `make test` pass without network access
