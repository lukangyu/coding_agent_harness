from coding_agent_harness.core.contracts import Observation
from coding_agent_harness.goal.governor import GoalGovernor, GoalSpec
import json

import pytest

from coding_agent_harness.ids import DeterministicIdProvider
from coding_agent_harness.memory.store import MemoryStore, MemoryStoreError


def test_memory_write_and_search(tmp_path):
    store = MemoryStore(tmp_path / "memory.jsonl")
    store.write(scope_id="s-1", kind="scratchpad", content="Use pytest for tests")

    results = store.search(scope_id="s-1", query="pytest")

    assert len(results) == 1
    assert results[0].content == "Use pytest for tests"


def test_memory_store_persists_structured_records_and_continues_ids(tmp_path):
    path = tmp_path / "memory.jsonl"
    first = MemoryStore(path, ids=DeterministicIdProvider(prefix="workspace"))

    record = first.write(
        scope_id="thread-1",
        kind="scratchpad",
        content="Use pytest for tests",
        session_id="session-1",
        thread_id="thread-1",
        tags=["tests", "python", "tests"],
        source="agent",
        metadata={"origin": "tool"},
    )

    assert record.memory_id == "workspace-memory-0001"
    assert record.scope == "scratchpad"
    assert record.scope_id == "thread-1"
    assert record.kind == "scratchpad"
    assert record.session_id == "session-1"
    assert record.thread_id == "thread-1"
    assert record.tags == ("python", "tests")
    assert len(record.content_hash) == 64
    assert record.created_at == record.updated_at
    assert record.schema_version == "1"

    reloaded = MemoryStore(path, ids=DeterministicIdProvider(prefix="workspace"))
    assert reloaded.get(record.memory_id) == record
    next_record = reloaded.write(
        scope_id="thread-1",
        kind="scratchpad",
        content="Run make test",
        session_id="session-1",
        thread_id="thread-1",
    )
    assert next_record.memory_id == "workspace-memory-0002"


def test_memory_store_update_appends_latest_snapshot_with_stable_identity(tmp_path):
    path = tmp_path / "memory.jsonl"
    store = MemoryStore(path)
    original = store.write(
        scope_id="thread-1",
        kind="thread_summary",
        content="Started",
        session_id="session-1",
        thread_id="thread-1",
    )

    updated = store.update(
        original.memory_id,
        content="Tests now pass",
        tags=["done"],
        metadata={"revision": 2},
    )

    assert updated.memory_id == original.memory_id
    assert updated.created_at == original.created_at
    assert updated.updated_at >= original.updated_at
    assert updated.content_hash != original.content_hash
    assert store.get(original.memory_id) == updated
    assert len(path.read_text(encoding="utf-8").splitlines()) == 2
    assert MemoryStore(path).get(original.memory_id) == updated


def test_memory_store_list_and_search_are_latest_snapshot_only(tmp_path):
    store = MemoryStore(tmp_path / "memory.jsonl")
    first = store.write(scope_id="thread-1", kind="scratchpad", content="pytest old")
    store.update(first.memory_id, content="pytest current")
    store.write(scope_id="thread-2", kind="scratchpad", content="pytest other")

    assert [item.content for item in store.list(scope_id="thread-1")] == ["pytest current"]
    assert [item.content for item in store.search(scope_id="thread-1", query="pytest")] == [
        "pytest current"
    ]


def test_memory_store_loads_legacy_records_without_session_visibility(tmp_path):
    path = tmp_path / "memory.jsonl"
    path.write_text(
        json.dumps(
            {
                "scope_id": "legacy-thread",
                "kind": "scratchpad",
                "content": "legacy note",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    store = MemoryStore(path)
    record = store.search(scope_id="legacy-thread", query="legacy")[0]

    assert record.memory_id == "legacy-memory-0001"
    assert record.session_id == ""
    assert record.thread_id == "legacy-thread"
    assert record.source == "legacy"


@pytest.mark.parametrize(
    "payload",
    [
        "{not-json",
        json.dumps({"memory_id": "bad"}),
        json.dumps(
            {
                "memory_id": "memory-0001",
                "scope": "scratchpad",
                "session_id": "session-1",
                "thread_id": "thread-1",
                "content": "note",
                "tags": [],
                "source": "agent",
                "created_at": "now",
                "updated_at": "now",
                "content_hash": "wrong",
                "metadata": {},
                "schema_version": "1",
            }
        ),
    ],
)
def test_memory_store_fails_closed_for_malformed_or_corrupt_records(tmp_path, payload):
    path = tmp_path / "memory.jsonl"
    path.write_text(payload + "\n", encoding="utf-8")

    with pytest.raises(MemoryStoreError) as exc:
        MemoryStore(path)

    assert exc.value.code == "memory_store_invalid"


def test_goal_governor_only_continues_when_enabled():
    governor = GoalGovernor()
    spec = GoalSpec(goal_id="g-1", objective="make tests pass", success_criteria=["tests pass"])

    assert governor.should_continue(goal_spec=None, last_observation="stopped") is False
    assert governor.should_continue(goal_spec=spec, last_observation="tests failed") is True


def test_goal_governor_evaluates_finish_attempt():
    governor = GoalGovernor()
    spec = GoalSpec(goal_id="g-1", objective="make tests pass", success_criteria=["tests pass"])

    not_done = governor.evaluate_finish(goal_spec=spec, final_message="not yet")
    self_reported = governor.evaluate_finish(goal_spec=spec, final_message="tests pass")
    done = governor.evaluate_finish(
        goal_spec=spec,
        final_message="done",
        observations=[
            Observation(tool_name="run_command", content="tests pass", ok=True)
        ],
    )

    assert not_done.status == "not_satisfied_continue"
    assert "tests pass" in not_done.feedback
    assert self_reported.status == "not_satisfied_continue"
    assert done.status == "satisfied"
