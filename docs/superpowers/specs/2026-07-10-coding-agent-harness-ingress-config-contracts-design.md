# Coding Agent Harness Ingress And Config Contracts Design

Date: 2026-07-10

Status: draft for user review

Related documents:

- `docs/superpowers/specs/2026-07-10-coding-agent-harness-ingress-config-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-session-thread-worker-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-context-prompt-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-event-payload-contracts-design.md`
- `docs/superpowers/specs/2026-07-10-coding-agent-harness-tool-policy-contracts-design.md`

## Purpose

This document specifies detailed contracts for `ingress/` and `config/`.

The intent is to make external input and settings deterministic before they reach the runtime:

```text
external request -> ingress normalization -> thread target + config snapshot -> runtime input
```

`ingress/` normalizes requests. `config/` loads settings and project rules. Neither module owns the ReAct loop.

## Core Decisions

1. All external input enters through `ingress/`.
2. Config is explicit input to runs, not hidden global state.
3. `RunRequested.goal_mode_enabled` must be explicit.
4. `GoalSubmitted` is the only shorthand for starting goal mode without a separate run flag.
5. Thread selection goes through the `ThreadTargeting` port.
6. Settings and project rules are loaded separately.
7. Settings precedence is deterministic and recorded.
8. Project rules are loaded by `config/` and projected by `context/`.
9. Config snapshots are immutable once attached to a run.
10. MVP does not require Web UI, auth, remote API, or secret manager.

## Ingress Request Envelope

Every ingress request should normalize into a common envelope before type-specific validation.

Recommended fields:

```text
request_id
request_type
source
user_id
session_id
thread_id
created_at
metadata
schema_version
```

MVP `source` values:

```text
cli
api
test
system
```

Rules:

- `request_id` is required after normalization
- `created_at` is required after normalization
- unknown request types are rejected
- request payloads must be JSON serializable
- ingress stores no session or thread state directly

## UserMessageSubmitted Contract

Recommended fields:

```text
request_id
user_id
session_id
thread_target
content
attachment_refs
profile_hint
created_at
metadata
schema_version
```

Validation:

- `content` must be non-empty after trimming
- `attachment_refs` must reference artifacts or bounded local metadata
- `profile_hint` is normalized to a known profile alias when present
- missing `thread_id` is handled through `ThreadTargeting`, not automatic scoring

Normalized output:

```text
IngressAccepted
ThreadTargeting
ContextBlock candidate for user content
UserMessageSubmitted event payload
```

## RunRequested Contract

Recommended fields:

```text
request_id
session_id
thread_target
profile_id
run_reason
goal_mode_enabled
goal_id
model_preferences
budget_overrides
config_overrides
created_at
metadata
schema_version
```

Validation:

- `goal_mode_enabled` must be present
- `goal_id` requires `goal_mode_enabled=true`
- `goal_mode_enabled=true` requires either `goal_id` or an adjacent `GoalSubmitted`
- `profile_id` must resolve through the profile registry
- `budget_overrides` cannot exceed configured maximums unless policy permits it
- ambiguous goal intent is rejected

`run_reason` values:

```text
user_message
manual_resume
approval_resume
goal_continue
worker_invocation
eval_replay
```

## GoalSubmitted Contract

Recommended fields:

```text
request_id
session_id
thread_target
objective
success_criteria
constraints
budget
profile_id
created_at
metadata
schema_version
```

Validation:

- `objective` must be non-empty
- `success_criteria` may be empty but must normalize to a list
- `budget` must stay within config limits
- goal submission is explicit opt-in to goal mode

Normalized output:

```text
GoalSpec
GoalSubmitted event payload
RunRequested with goal_mode_enabled=true when execution should start immediately
```

Ordinary user messages must not silently create goals.

## ApprovalSubmitted Contract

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
schema_version
```

Decision values:

```text
approved
denied
cancelled
```

Validation:

- `approval_id` is required
- `decision` must be one of the allowed values
- `thread_id` must be present or resolvable from the approval record

Ingress only validates request shape. `governance/` validates expiration, correlation, and whether approval resume is still valid.

## CancelRequested Contract

Recommended fields:

```text
request_id
session_id
thread_id
run_id
reason
created_at
metadata
schema_version
```

Rules:

- at least one of `thread_id` or `run_id` is required
- cancellation is a request, not direct state mutation
- runtime and thread lifecycle modules decide resulting transitions

## ThreadTargeting Contract

Ingress calls the session/thread boundary with a normalized target request.

Recommended fields:

```text
session_id
thread_id
profile_id
create_session_if_missing
create_thread_if_missing
reuse_policy
thread_kind
parent_thread_id
reason
metadata
```

MVP `reuse_policy`:

```text
explicit_only
```

Rules:

- explicit `thread_id` wins over active-thread fallback
- active-thread fallback is allowed only when request source permits it
- automatic thread reuse scoring is deferred
- worker threads use `thread_kind=worker` and `parent_thread_id`
- worker threads remain under the same session as their parent

## Ingress Rejection Contract

Recommended fields:

```text
request_id
request_type
error_type
message
field_path
recoverable
created_at
metadata
schema_version
```

MVP error types:

```text
unknown_request_type
missing_required_field
invalid_field
empty_message
ambiguous_goal_mode
invalid_thread_target
invalid_profile
invalid_budget_override
```

Rejected input should produce an `IngressRejected` event when a session/thread stream is available. If no stream exists yet, it should return a structured error to the caller and may write diagnostics to telemetry.

## Config Files

MVP file locations:

```text
.coding-agent/settings.toml
.coding-agent/project-rules.md
```

`settings.toml` contains typed settings. `project-rules.md` contains human-readable project guidance and constraints that may be projected into model context.

Missing files are allowed. Built-in defaults must be enough for deterministic tests.

## Settings Groups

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
execution
ingress
```

Each group should map to explicit module inputs. Modules should not read config files directly during a turn.

## Settings Precedence

Settings precedence from lowest to highest:

```text
built-in defaults
.coding-agent/settings.toml
environment overrides for non-secret toggles
explicit CLI/API/run overrides
```

Rules:

- project rules are not a settings override layer
- source precedence is deterministic
- applied overrides are recorded in diagnostics
- unsupported keys produce validation warnings or failures based on strictness
- secrets are not required for MVP tests

## Environment Overrides

MVP environment overrides should be limited and explicit.

Allowed examples:

```text
CODING_AGENT_MODEL_PROVIDER
CODING_AGENT_MODEL_NAME
CODING_AGENT_EVENT_LOG
CODING_AGENT_STRICT_CONFIG
```

Rules:

- no broad environment import
- secret-bearing environment variables are not logged
- unknown environment variables are ignored unless strict mode opts into warnings

## ProjectRules Contract

Recommended fields:

```text
project_rules_id
path
content
content_hash
loaded_at
diagnostics
schema_version
```

Rules:

- `config/` loads and hashes project rules
- `context/` decides where rules appear in `ContextWindow`
- project rules should become a stable prefix context block
- large rules may be artifact-backed with a bounded preview

## ConfigSnapshot Contract

Each run receives one immutable snapshot.

Recommended fields:

```text
config_snapshot_id
workspace_root
sources
normalized_settings
project_rules_ref
settings_hash
project_rules_hash
combined_hash
loaded_at
diagnostics
schema_version
```

Rules:

- snapshots are immutable after creation
- `combined_hash` changes when behavior-relevant settings or project rules change
- run records reference `config_snapshot_id`
- replay uses recorded snapshot references and does not reload current config

## ConfigDiagnostics Contract

Recommended fields:

```text
loaded_sources
missing_optional_sources
applied_overrides
ignored_environment_keys
validation_warnings
validation_errors
settings_hash
project_rules_hash
combined_hash
strict_mode
metadata
```

Diagnostics should be safe to log. They must not expose secret values.

## ConfigLoader Contract

Required behavior:

```text
load(workspace_root, overrides=None) -> ConfigSnapshot
validate(settings) -> ConfigValidationResult
default_settings() -> Settings
```

Rules:

- loading is deterministic for the same files, environment allowlist, and overrides
- paths are resolved relative to `workspace_root`
- config load failures do not start a run
- modules receive typed settings or a snapshot reference

## Config Validation

Validation must cover:

- unknown top-level groups
- invalid tool visibility defaults
- invalid profile ids
- invalid risk policy values
- negative budgets or timeouts
- paths outside workspace when not explicitly allowed
- malformed model preferences
- unsupported config version

Failure shape:

```text
ConfigValidationFailed
field_path
message
severity
source
```

## Events Required By This Contract

Ingress/config should coordinate these events:

```text
UserMessageSubmitted
RunRequested
GoalSubmitted
ApprovalSubmitted
CancelRequested
IngressRejected
ConfigLoaded
ConfigValidationFailed
ConfigSnapshotCreated
ProjectRulesLoaded
```

Event persistence remains owned by `events/`.

## Relationship To Runtime

`runtime/` receives normalized requests and `config_snapshot_id`.

Runtime must not load settings ad hoc in the middle of a turn. If settings change, a later run receives a new snapshot.

## Relationship To Context

`context/` receives project rules and settings as explicit inputs:

```text
project_rules_ref
context budget
compression thresholds
template paths
cache strategy
```

`config/` does not assemble model context.

## Relationship To Governance

`governance/` receives settings such as:

```text
approval defaults
restricted paths
hidden tool defaults
command timeout defaults
trusted workspace setting
```

Config is input. Governance remains the final authority for visibility and execution permission.

## MVP Requirements

The MVP must implement:

- ingress request envelope
- `UserMessageSubmitted`
- `RunRequested`
- `ApprovalSubmitted`
- `CancelRequested`
- optional but designed `GoalSubmitted`
- thread targeting request
- ingress rejection model
- `.coding-agent/settings.toml` loader
- `.coding-agent/project-rules.md` loader
- built-in defaults
- settings precedence
- config validation
- config snapshot hash
- config diagnostics

The MVP may defer:

- Web UI
- remote API server
- auth and multi-user identity
- secret manager
- hot reload inside a run
- organization-level policy config
- automatic thread reuse

## Testing Requirements

Tests should cover:

- empty user message is rejected
- valid user message produces a thread targeting request
- run request requires explicit `goal_mode_enabled`
- ambiguous goal request is rejected
- goal submission creates explicit goal-mode input
- approval submission requires `approval_id`
- cancel request requires `thread_id` or `run_id`
- settings defaults load deterministically
- settings file overrides defaults
- explicit overrides have highest precedence
- project rules hash changes when rules content changes
- settings hash changes when settings change
- invalid config fails before runtime starts

## Open Questions For Implementation Planning

- exact strictness level for unknown config keys in the course demo
- exact bounded preview size for rejected/accepted ingress content
- whether local CLI uses a fixed default `user_id` or requires one
- whether approval denial resumes the runtime with an observation or only records an event

## Acceptance Criteria

This contract is accepted when:

- every external input type has a normalized shape
- goal mode cannot start accidentally
- session/thread targeting is explicit and testable
- settings and project rules have separate contracts
- config precedence is deterministic
- each run can reference an immutable config snapshot
- config values are module inputs, not hidden globals
- MVP remains testable without Web UI, remote API, or real provider credentials
