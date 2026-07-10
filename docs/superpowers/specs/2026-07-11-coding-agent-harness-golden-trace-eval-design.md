# Coding Agent Harness Golden Trace Eval Design

Status: planned

## Goal

Add a deterministic golden trace layer for saving and checking replayable event traces.

The feature should complete the basic eval loop:

```text
run -> JSONL events -> golden trace snapshot -> replay invariant check -> regression check
```

## Motivation

The harness already has JSONL events and replay invariants. What is missing is a first-class way to name a known-good event trace and compare future runs against it.

Golden traces are useful for:

- course grading demonstrations
- deterministic regression tests
- explaining that replay does not re-run tools or model calls
- tracking stable behavior as modules evolve

## Design

Create `eval/golden.py` with:

- `GoldenTrace`
  - `trace_id`
  - `event_types`
  - `event_count`
  - `event_type_hash`
- `GoldenTraceStore`
  - `create(trace_id, events_path)`
  - `load(trace_id)`
  - `check(trace_id, events_path)`

The store writes one JSON file per trace:

```text
tests/golden_traces/<trace_id>.json
```

The comparison intentionally starts small:

- compare event type sequence
- compare event count
- compare event type hash
- run existing replay invariants on the candidate events

This avoids storing raw payloads in golden trace files and keeps the artifact safe for committed examples.

## CLI

Extend the existing CLI with:

```text
golden create --trace-id <id> --events <events.jsonl> --store tests/golden_traces
golden check  --trace-id <id> --events <events.jsonl> --store tests/golden_traces
```

`golden check` exits non-zero if:

- the trace file is missing
- replay invariants fail
- event count differs
- event type hash differs
- event type sequence differs

## Module Boundary

Use `eval/golden.py`.

Reason:

- `events/` owns event persistence.
- `eval/replay.py` owns replay invariants over event facts.
- `eval/golden.py` owns named regression snapshots derived from events.
- `runtime/` must not know golden traces exist.

## Software Engineering Patterns

- Event sourcing: golden traces are projections over the event stream.
- Observer/projection: golden trace generation observes event facts without side effects.
- Single responsibility: runtime produces events; eval checks them.
- Strategy: future comparisons can add payload allowlists without changing runtime.

## Test Plan

Unit tests should prove:

1. a golden trace can be created from JSONL events
2. matching events pass `check`
3. changed event type sequence fails `check`
4. invariant failures cause `check` to fail

CLI tests should prove:

1. `golden create` writes a trace file
2. `golden check` exits 0 for matching events
3. `golden check` exits non-zero for mismatched events

## Non-Goals

- payload snapshot comparisons
- automatic golden update during normal tests
- re-running model calls or tools
- remote trace storage
- trace visualization
