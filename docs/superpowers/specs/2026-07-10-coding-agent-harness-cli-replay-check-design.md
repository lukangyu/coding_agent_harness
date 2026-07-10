# CLI Replay Check Design

Status: planned

Date: 2026-07-10

## Goal

Expose replay invariant evaluation through the existing CLI.

The harness now has `evaluate_replay_invariants(path)` in `eval/replay.py`, but users and evaluators need a command-line entry point that can run the checks against an event log without writing Python.

## Architecture Decision

Extend the existing `replay` subcommand with a `--check` flag.

Do not create a new CLI command or duplicate invariant logic:

- `eval/replay.py` owns invariant evaluation.
- `cli.py` owns argument parsing, exit codes, and JSON output.
- `events/` remains the only source of replay facts.

The flow is:

```text
coding-agent-harness replay --events events.jsonl --check
  -> evaluate_replay_invariants(events.jsonl)
  -> JSON report
```

Replay check must not import runtime, execution handlers, model providers, or tools.

## CLI Contract

Existing behavior stays:

```bash
python -m coding_agent_harness.cli replay --events events.jsonl
```

prints:

```text
1: ToolExecutionStarted
```

New behavior:

```bash
python -m coding_agent_harness.cli replay --events events.jsonl --check
```

prints JSON:

```json
{
  "ok": true,
  "checked_invariant_count": 2,
  "failed_invariant_count": 0,
  "failures": []
}
```

Exit codes:

- `0` when invariants pass
- `1` when invariants fail
- argparse errors remain `2`

Failure JSON:

```json
{
  "ok": false,
  "checked_invariant_count": 2,
  "failed_invariant_count": 1,
  "failures": [
    {
      "invariant_id": "tool_lifecycle_order",
      "event_sequence": 1,
      "message": "ToolExecutionStarted before policy approval in thread th-1"
    }
  ]
}
```

## Testing Plan

Add integration tests in `tests/integration/test_cli_replay.py`:

1. `replay --check` returns `0` and JSON `ok=true` for a valid trace.
2. `replay --check` returns `1` and JSON failure details for an invalid trace.
3. Existing plain `replay` behavior remains text event listing.

## Deferred

- `--format text`
- selecting individual invariants
- writing reports to files
- CI convenience command aliases
