from coding_agent_harness.events.store import JsonlEventStore


def test_event_store_assigns_thread_sequence(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    first = store.append(event_type="ThreadCreated", thread_id="th-1", payload={"title": "A"})
    second = store.append(event_type="RunRequested", thread_id="th-1", payload={"run_id": "run-1"})

    assert first.sequence == 1
    assert second.sequence == 2
    assert [e.event_type for e in store.replay(thread_id="th-1")] == ["ThreadCreated", "RunRequested"]


def test_replay_does_not_execute_handlers(tmp_path):
    store = JsonlEventStore(tmp_path / "events.jsonl")
    store.append(event_type="ToolExecutionStarted", thread_id="th-1", payload={"tool_name": "run_command"})

    events = list(store.replay(thread_id="th-1"))
    assert events[0].event_type == "ToolExecutionStarted"
