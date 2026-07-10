# Coding Agent Harness Ingress And Config Design

Date: 2026-07-10

Status: draft for user review

Related documents:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-architecture-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-session-thread-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-runtime-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-context-prompts-agent-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-governance-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-ingress-config-contracts-design.md`

## Purpose

This document specifies the first design pass for `ingress/` and `config/`.

These modules define how external input enters the harness and how project settings become stable runtime inputs.

```text
ingress/ accepts user/system input and normalizes it into requests
config/ loads project rules and settings for other modules
```

Neither module owns the ReAct loop.

## Core Decisions

1. `ingress/` is the only external input normalization boundary.
2. `config/` is the only settings and project-rule loading boundary.
3. User sessions are user-facing containers; ingress selects or creates session/thread targets through ports.
4. Goal mode starts only from explicit goal input or explicit goal-enabled run request.
5. Config loading must be deterministic and inspectable.
6. Config values are inputs to modules, not hidden global state.
7. MVP ingress can be local/API-oriented without a Web UI.

## ingress/ Responsibilities

`ingress/` owns:

- external request data shapes
- input normalization
- user message submission contract
- run request contract
- optional goal submission contract
- approval response contract
- session/thread target resolution request
- ingress validation errors
- initial event fact creation

`ingress/` does not own:

- session storage
- thread lifecycle implementation
- runtime turn coordination
- model calls
- tool execution
- config loading
- context projection
- policy evaluation

## config/ Responsibilities

`config/` owns:

- loading project rules
- loading base settings
- config source precedence
- config validation
- config normalization
- exposing typed settings to modules
- config hash and diagnostics
- default values

`config/` does not own:

- runtime state
- user session state
- tool execution
- event persistence
- profile implementation
- prompt template rendering
- policy decisions beyond providing settings

## Ingress Request Types

The MVP should support these input types:

```text
UserMessageSubmitted
RunRequested
GoalSubmitted
ApprovalSubmitted
CancelRequested
```

`GoalSubmitted` is optional in the earliest MVP but should be represented in the design because goal mode is a first-class opt-in capability.

## UserMessageSubmitted

Represents a user message entering a session/thread.

Recommended fields:

```text
request_id
user_id
session_id
thread_id
content
attachments
created_at
metadata
```

If `thread_id` is omitted, ingress asks `session/` to select or create a thread according to explicit rules.

MVP behavior should avoid complex automatic thread reuse.

## RunRequested

Represents a request to start or resume a run.

Recommended fields:

```text
request_id
session_id
thread_id
profile_id
run_reason
goal_mode_enabled
goal_id
model_preferences
budget_overrides
created_at
metadata
```

`goal_mode_enabled` must be explicit.

## GoalSubmitted

Represents explicit user intent to start goal mode.

Recommended fields:

```text
request_id
session_id
thread_id
objective
success_criteria
constraints
budget
created_at
metadata
```

Ingress validates that the goal is intentional, then passes it to `goal/` and `session/thread` coordination.

## ApprovalSubmitted

Represents a response to a pending approval request.

Recommended fields:

```text
request_id
approval_id
session_id
thread_id
decision
message
created_at
metadata
```

Suggested decisions:

```text
approved
denied
cancelled
```

Ingress does not decide whether the approval is still valid. `governance/` validates correlation and expiration.

## CancelRequested

Represents user cancellation.

Recommended fields:

```text
request_id
session_id
thread_id
run_id
reason
created_at
metadata
```

Runtime and session/thread modules decide the resulting lifecycle transitions.

## Ingress Normalization

Ingress should normalize:

- missing ids where allowed
- timestamps
- profile aliases
- attachment references
- goal-mode flags
- run budget overrides
- approval decisions

Ingress should reject:

- malformed request ids
- empty user messages
- approval submissions without approval id
- goal submissions without objective
- ambiguous goal-mode requests

## Ingress Events

Ingress should produce or coordinate facts such as:

```text
UserMessageSubmitted
RunRequested
GoalSubmitted
ApprovalSubmitted
CancelRequested
IngressRejected
```

These facts enter the `EventStore` through the event module.

## Session And Thread Targeting

Ingress should not implement session/thread storage.

It should call session/thread ports for:

- create session if required
- create thread if required
- resume explicit thread
- archive/cancel request routing

The MVP should prefer explicit thread targeting over automatic thread reuse.

## Config Sources

The MVP config loader should support:

```text
built-in defaults
.coding-agent/settings.toml
.coding-agent/project-rules.md
environment variables for non-secret toggles
explicit CLI/API overrides
```

Secrets and provider credentials may be represented later but are not required for deterministic MVP tests.

## Config Precedence

Recommended precedence from lowest to highest:

```text
built-in defaults
.coding-agent/settings.toml
environment overrides
explicit run/request overrides
```

Precedence should be deterministic and recorded in diagnostics.

Project rules are loaded and hashed by `config/`, but they are not a settings override layer.

## Project Rules

Project rules are loaded as configuration and may later become stable context blocks.

Examples:

- coding conventions
- test commands
- restricted paths
- preferred profile defaults
- approval defaults
- hidden file rules

`config/` loads and validates them. `context/` decides how rules appear in the model context.

## Settings Shape

Recommended top-level settings groups:

```text
workspace
profiles
tools
governance
context
model
memory
goal
eval
telemetry
artifacts
```

The exact file format is deferred, but the structure should map cleanly to module inputs.

## Config Snapshot

Each run should use a config snapshot.

Recommended fields:

```text
config_snapshot_id
sources
normalized_settings
project_rules_ref
hash
loaded_at
diagnostics
```

The snapshot hash helps explain why two runs behaved differently.

## Config Diagnostics

Config should expose:

```text
loaded_sources
missing_optional_sources
applied_overrides
validation_warnings
config_hash
project_rules_hash
```

Diagnostics are useful for eval, replay, and debugging.

## Relationship To runtime/

Runtime receives normalized ingress requests and config snapshots.

Runtime should not load config ad hoc during a turn.

If settings change, a new run should receive a new snapshot.

## Relationship To context/

Config may provide:

- context budget
- compression threshold
- project rules content or reference
- template paths
- cache strategy settings

`context/` owns projection and model-facing assembly.

## Relationship To governance/

Config may provide:

- approval defaults
- restricted paths
- hidden tool defaults
- command timeout defaults
- trusted workspace setting

`governance/` owns final policy decisions.

## Relationship To model/

Config may provide:

- default provider id
- default model name
- model preferences
- retry settings

`model/` owns provider adaptation and routing interface.

## Relationship To events/

Config and ingress should produce or coordinate:

```text
ConfigLoaded
ConfigValidationFailed
ConfigSnapshotCreated
ProjectRulesLoaded
IngressRejected
UserMessageSubmitted
RunRequested
GoalSubmitted
ApprovalSubmitted
CancelRequested
```

Event persistence remains in `events/`.

## MVP Requirements

The MVP must implement:

- `UserMessageSubmitted` input shape
- `RunRequested` input shape
- `ApprovalSubmitted` input shape
- optional `GoalSubmitted` input shape
- ingress validation error model
- session/thread target request interface
- config loader interface
- built-in defaults
- project config loading interface
- project rules loading interface
- config normalization
- config validation
- config snapshot hash
- config diagnostics

The MVP may defer:

- Web UI
- auth and multi-user identity
- remote API server
- secret manager
- complex thread auto-reuse
- config hot reload inside a run
- organization policy config
- provider credential flow

## Testing Requirements

Ingress and config behavior must be testable without real LLMs.

Tests should cover:

- user message request normalizes into expected shape
- empty user message is rejected
- run request requires explicit goal flag for goal mode
- goal submission without objective is rejected
- approval submission carries approval id
- ingress calls session/thread targeting port rather than storing directly
- config defaults load deterministically
- project config overrides defaults
- explicit run overrides have highest precedence
- config hash changes when settings change
- project rules hash changes when rules change
- invalid config produces validation failure

## Open Questions For Implementation Planning

These details require later module discussions:

- whether environment variables are allowed in course demo
- exact attachment representation
- exact user id model for local MVP
- whether approval denial should resume the run or only record an event

## Acceptance Criteria

This ingress/config design is accepted when:

- all external input enters through ingress shapes
- goal mode can only start explicitly
- ingress does not own session/thread storage
- config loading is deterministic and snapshot-based
- project rules are loaded by config but assembled into model context by context
- module settings are explicit inputs, not hidden global state
- MVP remains runnable without Web UI or real provider credentials
