from __future__ import annotations

import json

import pytest

from coding_agent_harness.eval.golden import GoldenTraceStore


def _write_events(path, event_types: list[str]) -> None:
    lines = []
    for index, event_type in enumerate(event_types, start=1):
        lines.append(
            json.dumps(
                {
                    "event_id": f"event-{index}",
                    "event_type": event_type,
                    "thread_id": "thread-1",
                    "sequence": index,
                    "payload": {},
                },
                sort_keys=True,
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_golden_trace_store_creates_and_checks_matching_trace(tmp_path):
    events_path = tmp_path / "events.jsonl"
    _write_events(events_path, ["RunStarted", "RunFinished"])
    store = GoldenTraceStore(tmp_path / "golden")

    trace = store.create("basic-run", events_path)
    report = store.check("basic-run", events_path)

    assert trace.trace_id == "basic-run"
    assert trace.event_types == ("RunStarted", "RunFinished")
    assert report.ok is True
    assert report.event_count_match is True
    assert report.event_type_hash_match is True


def test_golden_trace_store_reports_event_type_mismatch(tmp_path):
    expected_events = tmp_path / "expected.jsonl"
    actual_events = tmp_path / "actual.jsonl"
    _write_events(expected_events, ["RunStarted", "RunFinished"])
    _write_events(actual_events, ["RunStarted", "RunBudgetExceeded"])
    store = GoldenTraceStore(tmp_path / "golden")
    store.create("basic-run", expected_events)

    report = store.check("basic-run", actual_events)

    assert report.ok is False
    assert report.event_count_match is True
    assert report.event_type_hash_match is False
    assert any(failure["kind"] == "event_type_sequence" for failure in report.failures)


def test_golden_trace_store_reports_replay_invariant_failure(tmp_path):
    events_path = tmp_path / "events.jsonl"
    _write_events(events_path, ["ToolExecutionStarted"])
    store = GoldenTraceStore(tmp_path / "golden")
    store.create("bad-trace", events_path)

    report = store.check("bad-trace", events_path)

    assert report.ok is False
    assert any(failure["kind"] == "replay_invariant" for failure in report.failures)


def test_golden_trace_store_rejects_path_like_trace_id(tmp_path):
    events_path = tmp_path / "events.jsonl"
    _write_events(events_path, ["RunStarted"])
    store = GoldenTraceStore(tmp_path / "golden")

    with pytest.raises(ValueError, match="invalid trace id"):
        store.create("../outside", events_path)
