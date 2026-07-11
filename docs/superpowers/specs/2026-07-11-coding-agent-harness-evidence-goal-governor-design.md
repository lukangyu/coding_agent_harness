# Coding Agent Harness Evidence-Driven Goal Governor Design

Status: implemented

Date: 2026-07-11

## Goal

Replace self-reported substring completion with deterministic evidence-driven Goal evaluation and bounded stagnation handling.

```text
finish ToolCall in explicit Goal mode
  -> reconstruct successful Tool evidence from ContextLedger
  -> GoalEvidenceEvaluator evaluates criteria
  -> GoalGovernor applies progress / blocked-threshold policy
  -> satisfied: finish
  -> missing: append bounded goal_feedback and continue
  -> repeated no-progress: append feedback and stop blocked
```

Ordinary runs remain unchanged. Goal supervision is still explicit opt-in and does not create a second runtime.

## Current Gap

Current `GoalGovernor.evaluate_finish` marks a criterion satisfied when its text appears in the Agent's final message. This allows a finish message such as `tests pass` to satisfy the Goal without running tests or producing any external evidence.

The current mechanism also lacks:

- a separate evidence-evaluation strategy
- satisfied/missing criterion results
- evidence identity and attempt metadata
- a bounded repeated-no-progress threshold
- Goal-blocked runtime state
- cross-pause evidence reconstruction
- replay validation for Goal evaluation payloads
- bounded, content-free Goal events

The existing runtime currently writes raw final messages and feedback into Goal event payloads. Goal feedback belongs in ContextLedger, not in replay events.

## Module Decision

Add one focused module inside the existing Goal domain:

```text
goal/evaluator.py        evidence values, evaluator protocol, deterministic evaluator
goal/governor.py         GoalSpec validation, progress policy, decisions, feedback
runtime/react_runtime.py evidence reconstruction and loop orchestration
runtime/state.py         GoalBlocked -> blocked projection
eval/replay.py           Goal event payload/lifecycle invariants
```

`goal/evaluator.py` is justified because evidence extraction/matching is a replaceable strategy, while `GoalGovernor` owns continuation and stagnation policy. Keeping both in `governor.py` would mix criterion interpretation with lifecycle policy; putting either in runtime would make Goal semantics orchestration-specific.

Do not add a Goal runtime, model-based judge, arbitrary verification command executor, plugin system, or hidden workspace mutation.

## GoalSpec

Retain the compatible fields:

```text
goal_id
objective
success_criteria: list[str]
```

Add:

```text
blocked_threshold: int = 3
schema_version: "1"
```

Validation is deterministic:

- non-empty bounded Goal id and objective
- 1..20 non-empty unique criteria
- each criterion is bounded
- blocked threshold is 1..10

The CLI continues accepting repeated `--criteria` values and uses the default threshold. Programmatic callers may set a lower threshold for deterministic tests.

## Evidence Model

`GoalEvidenceEvaluator` is a Protocol:

```text
evaluate(criteria, observations) -> GoalEvidenceEvaluation
```

The deterministic implementation consumes only `Observation` values reconstructed from the active Goal segment of ContextLedger. Failed observations never satisfy criteria.

Each successful observation contributes:

- normalized bounded observation text
- SHA-256 content hash
- `tool:<tool_name>:succeeded`
- `classification:<classification>` when present
- `purpose:<purpose>:passed` when classification proves a passed test/lint/typecheck/build
- `path_changed:<path>` for bounded changed paths

The aggregate evidence hash is computed from Tool identity, content hashes, and sorted derived facts. Raw evidence is not placed in events.

## Criterion Syntax

Two deterministic criterion forms are supported:

```text
plain text
fact:<exact-derived-fact>
```

Plain text is satisfied by case-insensitive normalized substring matching against successful observation content. It is retained for the existing CLI contract but is intentionally weaker than a typed fact.

Examples:

```text
tests pass
fact:classification:test_passed
fact:tool:apply_patch:succeeded
fact:path_changed:src/app.py
```

`fact:` criteria require an exact normalized fact. Final-message text is never evidence. Tool schemas and governance remain authoritative; the evaluator never executes a command or reads the workspace directly.

## Goal Decision

`GoalDecision` becomes a complete immutable value:

```text
goal_id
status: satisfied | not_satisfied_continue | blocked
reason
feedback
satisfied_criteria
missing_criteria
evidence_hash
evidence_count
attempt
progress_signature
repeat_count
continue_allowed
schema_version
```

`progress_signature` hashes the satisfied and missing criterion sets, not all evidence. Unrelated additional Tool calls therefore do not reset stagnation. Actual criterion progress changes the signature and resets `repeat_count` to 1.

## Feedback And Blocking

For missing criteria, feedback is deterministic, bounded, and model-visible through one append-only `goal_feedback` block. It includes:

- Goal id and attempt
- satisfied and missing criteria
- safe derived evidence facts
- instruction to gather evidence for the next missing criterion

Feedback metadata stores only safe state:

```text
goal_id
decision
attempt
progress_signature
repeat_count
evidence_hash
evidence_count
missing_criteria_count
satisfied_criteria_count
```

When the same progress signature reaches `blocked_threshold`, Governor returns `blocked`. Runtime emits `GoalBlocked`, returns Run status `blocked`, and state projection becomes blocked. It does not append `RunFinished` or accept the unverified final message.

Runtime reconstructs the previous attempt/signature/repeat count from the latest Goal feedback block for the same active Goal segment. This survives persisted Thread reload and `ask_user` pause/resume without a separate Goal store.

## Active Goal Segment

Each `run_goal_message` appends a `goal_spec` block. Evaluation considers Tool observation blocks after the latest `goal_spec` block matching the Goal id.

Tool observations persist `tool_name` alongside existing safe result metadata. Legacy observation blocks without it remain usable for plain-text evidence under Tool name `unknown`; typed Tool facts cannot be fabricated from missing metadata.

Starting the same Goal id through a new explicit Goal submission creates a new segment and resets evidence/progress. Resuming a pending user question does not append a new GoalSpec and therefore retains the segment.

## Runtime Events

Goal events are slim and content-free:

```text
GoalEvaluationRequested:
  goal_id, attempt, evidence_count, evidence_hash

GoalNotSatisfied:
  goal_id, attempt, missing_criteria_count,
  satisfied_criteria_count, progress_signature, repeat_count

GoalSatisfied:
  goal_id, attempt, evidence_count, evidence_hash

GoalBlocked:
  goal_id, attempt, progress_signature, repeat_count, blocked_threshold
```

No Goal event contains objective text, criteria text, final-message text, feedback, observation content, or Tool arguments.

Replay adds a `goal_event_payload` invariant and Goal lifecycle checks:

- evaluation must precede satisfied/not-satisfied/blocked
- payload fields have stable types and allowed keys only
- terminal evaluation consumes its pending request

Replay never reruns the evaluator.

## Cache And Context Behavior

GoalSpec and feedback remain append-only model-visible context blocks. Rejected finish claims are not appended as final messages. Repeated feedback creates new suffix blocks and does not mutate the stable pinned prefix.

Context compression may summarize old Goal evidence and feedback as ordinary history. Goal evaluation uses persisted observation blocks from the active segment, not the projected ContextWindow, so compression does not erase authoritative evidence from the ledger.

## Security And Limits

- only post-governance Tool observations are evidence
- failed Tool calls never satisfy criteria
- final-message claims never satisfy criteria
- evaluator performs no side effects
- criteria, observation text considered, facts, feedback, and counts are bounded
- events expose hashes/counts only
- no credentials or raw outputs are copied to Goal events
- a hash is identity/audit metadata, not proof by itself

## Test Strategy

- GoalSpec bounds, duplicate criteria, and threshold validation
- successful versus failed observation matching
- exact typed facts for Tool, classification, purpose, and changed path
- final-message claims cannot satisfy criteria
- deterministic evidence/progress hashes
- partial progress and bounded feedback
- repeat count reset on criterion progress
- third repeated no-progress finish becomes blocked
- normal runs still finish without Goal evaluation
- ContextLedger reconstruction across user-input resume and persisted runtime reload
- slim Goal event payloads and lifecycle replay invariants
- GoalBlocked runtime-state projection
- CLI Goal requires real successful observation evidence

All tests use deterministic observations and mock model providers without network access.

## Acceptance Criteria

- Goal success requires successful Tool evidence, not Agent self-report
- plain and typed-fact criteria evaluate deterministically
- Goal decisions expose satisfied/missing criteria and bounded feedback
- three repeated no-progress finish attempts block by default
- progress resets the repeated-no-progress count
- evidence and progress survive append-only Thread pause/resume
- Goal events contain hashes/counts only and pass offline replay
- ordinary runs remain unaffected
- no second runtime, arbitrary verifier execution, or hidden model judge is introduced
- focused tests and `make test` pass without network access
