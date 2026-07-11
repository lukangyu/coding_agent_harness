import json

from coding_agent_harness.events.store import JsonlEventStore
from coding_agent_harness.runtime.state import RuntimeStateStore


def test_runtime_state_projection_tracks_pending_input_and_finish(tmp_path):
    events = JsonlEventStore(tmp_path / "events.jsonl")
    events.append(event_type="UserMessageSubmitted", thread_id="thread-1", payload={"content_preview": "hello"})
    events.append(event_type="UserInputRequired", thread_id="thread-1", payload={"question_id": "question-0001"})

    store = RuntimeStateStore(tmp_path / "runtime-state.json")
    input_snapshot = store.project(thread_id="thread-1", events=events.replay(thread_id="thread-1"))

    assert input_snapshot.status == "input_required"
    assert input_snapshot.pending_question_id == "question-0001"
    assert input_snapshot.last_sequence == 2

    events.append(event_type="ThreadResumed", thread_id="thread-1", payload={"resume_reason": "user_input_submitted"})
    events.append(event_type="RunFinished", thread_id="thread-1", payload={"message": "done"})
    finished_snapshot = store.project(thread_id="thread-1", events=events.replay(thread_id="thread-1"))
    store.write(finished_snapshot)

    assert finished_snapshot.status == "finished"
    assert finished_snapshot.final_message == "done"
    payload = json.loads((tmp_path / "runtime-state.json").read_text(encoding="utf-8"))
    assert payload["status"] == "finished"
    assert payload["last_sequence"] == 4


def test_runtime_state_projection_tracks_cancelled_run(tmp_path):
    events = JsonlEventStore(tmp_path / "events.jsonl")
    events.append(event_type="UserMessageSubmitted", thread_id="thread-1", payload={"content_preview": "hello"})
    events.append(event_type="ApprovalRequired", thread_id="thread-1", payload={"approval_id": "approval-0001"})
    events.append(event_type="RunCancelled", thread_id="thread-1", payload={"request_id": "req-cancel"})

    store = RuntimeStateStore(tmp_path / "runtime-state.json")
    snapshot = store.project(thread_id="thread-1", events=events.replay(thread_id="thread-1"))

    assert snapshot.status == "cancelled"
    assert snapshot.pending_approval_id is None
    assert snapshot.pending_question_id is None
    assert snapshot.final_message is None


def test_runtime_state_projection_tracks_budget_exceeded(tmp_path):
    events = JsonlEventStore(tmp_path / "events.jsonl")
    events.append(event_type="UserMessageSubmitted", thread_id="thread-1", payload={"content_preview": "hello"})
    events.append(event_type="ModelResponseReceived", thread_id="thread-1", payload={"response_id": "response-1"})
    events.append(
        event_type="RunBudgetExceeded",
        thread_id="thread-1",
        payload={"budget_type": "turns", "limit": 1, "turns_completed": 1, "reason": "max_turns reached"},
    )

    snapshot = RuntimeStateStore(tmp_path / "runtime-state.json").project(thread_id="thread-1", events=events.replay(thread_id="thread-1"))

    assert snapshot.status == "budget_exceeded"
    assert snapshot.pending_approval_id is None
    assert snapshot.pending_question_id is None
    assert snapshot.final_message is None


def test_runtime_state_projection_tracks_model_error(tmp_path):
    events = JsonlEventStore(tmp_path / "events.jsonl")
    events.append(event_type="UserMessageSubmitted", thread_id="thread-1", payload={"content_preview": "hello"})
    events.append(event_type="ModelErrorReceived", thread_id="thread-1", payload={"request_id": "model-request-0001", "code": "rate_limited"})

    snapshot = RuntimeStateStore(tmp_path / "runtime-state.json").project(thread_id="thread-1", events=events.replay(thread_id="thread-1"))

    assert snapshot.status == "model_error"
    assert snapshot.pending_approval_id is None
    assert snapshot.pending_question_id is None
    assert snapshot.final_message is None


def test_runtime_state_projection_tracks_goal_blocked(tmp_path):
    events = JsonlEventStore(tmp_path / "events.jsonl")
    events.append(event_type="RunStarted", thread_id="thread-1", payload={"run_id": "run-1"})
    events.append(
        event_type="GoalBlocked",
        thread_id="thread-1",
        payload={
            "goal_id": "goal-1",
            "attempt": 3,
            "progress_signature": "a" * 64,
            "repeat_count": 3,
            "blocked_threshold": 3,
        },
    )

    snapshot = RuntimeStateStore(tmp_path / "runtime-state.json").project(
        thread_id="thread-1",
        events=events.replay(thread_id="thread-1"),
    )

    assert snapshot.status == "blocked"
    assert snapshot.pending_approval_id is None
    assert snapshot.pending_question_id is None
    assert snapshot.final_message is None
