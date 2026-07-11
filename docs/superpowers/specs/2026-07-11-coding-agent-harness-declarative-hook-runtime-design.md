# Coding Agent Harness Declarative Hook Runtime Design

Status: implemented

Date: 2026-07-11

## Goal

Turn the existing manually injected `HookChain` interface into a deterministic, configurable Harness mechanism without loading arbitrary trusted code.

```text
settings.toml HookSpec records
  -> config validation
  -> governance HookCompiler
  -> ordered HookChain
  -> before_tool_call / after_tool_call
  -> policy decision or observation annotation
  -> replay-safe events
```

Hooks remain part of the unified Tool responsibility chain. They do not create another tool, action, plugin, or workflow subsystem.

## Current Gap

The harness already has:

- `HookContext`, `HookResult`, and `HookChain`
- pre-tool policy effects for deny and approval
- post-tool observation annotations
- unit tests with hand-written Python callables

But runtime always constructs `ExecutionPolicy` with an empty chain. There is no config schema, CLI assembly, stable Hook identity, fail-closed validation, or explicit pre-hook event. Therefore users cannot actually enable a Hook without modifying Python objects after runtime construction.

## Module Decision

Use existing modules and add one focused compiler module:

```text
config/loader.py          default settings data only
governance/hooks.py       HookSpec validation, hashing, matching, compilation
governance/policy.py      HookChain execution and policy semantics
runtime/react_runtime.py  injected HookChain and replay-safe events
cli.py                    ConfigSnapshot -> HookChain composition
```

`governance/hooks.py` is justified because parsing declarative trust policy into executable governance rules is not config storage and should not enlarge `policy.py` into a mixed parser/compiler/runtime module.

Do not add dynamic Python imports, shell Hook commands, package discovery, remote Hooks, or a generic plugin manager in this slice.

## Configuration Contract

Workspace settings use an ordered array of tables:

```toml
[governance]
default_policy = "workspace_safe"

[[governance.hooks]]
id = "review-shell"
version = "1"
point = "before_tool_call"
tools = ["run_command"]
effect = "require_approval"
reason = "workspace policy requires shell review"

[[governance.hooks]]
id = "mark-reads"
version = "1"
point = "after_tool_call"
tools = ["read_file", "rg_search"]
effect = "annotate"
annotations = { reviewed_by = "workspace-policy" }
```

Defaults contain `hooks = []`.

`HookSpec` fields:

```text
hook_id: non-empty unique string
version: non-empty string, default "1"
hook_point: before_tool_call | after_tool_call
tool_names: non-empty tuple of registered Tool names
effect:
  before: allow | deny | require_approval | warn
  after: annotate | warn
reason: bounded string
warnings: bounded tuple of strings
annotations: bounded JSON-compatible object
schema_version: "1"
```

Config keys map from concise TOML names (`id`, `point`, `tools`) to the domain names above. Unknown keys, duplicate ids, unsupported points/effects, unknown tools, invalid field types, and oversized content fail before runtime construction with stable `hook_configuration_invalid`. Error output never echoes Hook reasons or annotations.

## Matching And Ordering

Hooks execute in declaration order. A Hook runs only when both its point and tool name match. Non-matching Hooks return no result and do not produce event entries.

The compiled set has a deterministic SHA-256 hash over canonical HookSpec records. Runtime keeps `hook_set_hash` and Hook ids as safe identity; it never writes full annotations, reasons from config, Tool arguments, or observations into generic model lifecycle events.

## Pre-Tool Semantics

After registry/schema/visibility checks and built-in dangerous-command checks, pre Hooks execute in order:

- `deny`: stop at the first deny and return denied
- `require_approval`: stop at the first approval requirement
- `allow`, `warn`: record and continue
- compiler/runtime error: fail closed for side-effecting, shell, high, or critical tools; record error and continue for read-only low-risk tools

Built-in dangerous-command rules run before configurable Hooks and cannot be weakened by an `allow` Hook.

`ToolExecutionCoordinator` emits one `PreHookEvaluated` event when matching Hook results exist. The payload contains only:

```text
tool_name
hook_ids
results
hook_set_hash
```

Policy reason handling remains stable and deterministic.

## Post-Tool Semantics

Post Hooks run only after approved execution and bounded `Observation` creation:

- `annotate`: merge static annotations into `observation.metadata["hook_annotations"]`, namespaced by Hook id
- `warn`: append bounded warnings to post-hook result metadata
- Hook errors are recorded but do not rewrite tool success/failure

Existing `post_hook_results` remains available for compatibility. `PostHookEvaluated` uses the same slim identity payload shape as pre Hooks rather than storing arbitrary annotations/reasons.

Hooks never receive `RawToolResult`; they receive only the resolved ToolCall plus the bounded Observation after redaction/truncation.

## Runtime And Worker Inheritance

`ReActRuntime` accepts an explicit `HookChain`. CLI compiles it from the immutable `ConfigSnapshot` before runtime construction. Runtime does not read config globally.

Worker runtimes inherit the same chain and hook-set hash. Their visible tool ceiling still applies first, so a Hook cannot make a hidden tool executable.

## Replay And Evaluation

Add replay invariants for `PreHookEvaluated` and `PostHookEvaluated`:

- required slim fields and equal-length id/result arrays
- allowed result values only
- no Tool args, commands, content, observations, annotations, warnings, reasons, stdout, or stderr
- Hook event occurs after `PolicyEvaluated` for pre Hooks and after `ObservationCreated` for post Hooks

Replay reads events only and never re-executes Hooks.

## Test Strategy

All tests are offline and deterministic:

- HookSpec parsing, canonical hash, ordering, matching, duplicate/unknown rejection
- configured deny prevents execution
- configured approval creates normal ApprovalRecord
- built-in dangerous rules cannot be overridden by allow
- post annotation appears in bounded observation metadata
- nonmatching Hooks produce no Hook event
- worker runtime inherits Hook chain
- malformed config exits with safe JSON and no sensitive Hook text
- replay invariants pass/fail on real and malformed Hook traces

## Security And Limits

- Only built-in declarative effects are executable.
- No arbitrary filesystem module, Python callable, subprocess, or network Hook is loaded from workspace config.
- Static annotations and reasons are bounded before compilation.
- Hook ids and set hash are safe observability identity; config content is not copied to event payloads.
- Programmatic callable injection remains available for unit/embedding use but is not a trusted workspace plugin mechanism.
- Hook trust sandboxing, signed plugins, external Hook processes, timeouts, and dynamic reload are deferred.

## Acceptance Criteria

- workspace config can deterministically enable pre/post Hooks
- malformed or unknown Hook declarations fail before model/tool execution
- Hooks run in declaration order and only on matching points/tools
- deny/approval effects use the existing governance/approval path
- post annotations affect only bounded observations
- Hook events are slim and replay-validated
- Worker runtime inherits the same configured Hooks without privilege expansion
- existing manual HookChain tests remain compatible
- `make test` passes without network access
