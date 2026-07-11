import json

import pytest

from coding_agent_harness.memory.service import (
    MemoryService,
    MemoryServiceError,
)
from coding_agent_harness.memory.store import MemoryStore


def test_memory_service_isolates_thread_memory_and_shares_session_summary(tmp_path):
    store = MemoryStore(tmp_path / "memory.jsonl")
    first = MemoryService(store=store, session_id="session-1", thread_id="thread-1")
    sibling = MemoryService(store=store, session_id="session-1", thread_id="thread-2")
    foreign = MemoryService(store=store, session_id="session-2", thread_id="thread-3")

    scratch = first.write(kind="scratchpad", content="thread one note")
    thread_summary = first.write(kind="thread_summary", content="thread one progress")
    session_summary = first.write(kind="session_summary", content="shared project decision")

    assert first.get(scratch.memory_id) == scratch
    assert first.get(thread_summary.memory_id) == thread_summary
    assert sibling.get(session_summary.memory_id) == session_summary
    assert [item.memory_id for item in sibling.search(query="shared").records] == [
        session_summary.memory_id
    ]
    assert foreign.search(query="shared").records == ()

    for service, memory_id in [
        (sibling, scratch.memory_id),
        (sibling, thread_summary.memory_id),
        (foreign, session_summary.memory_id),
    ]:
        with pytest.raises(MemoryServiceError) as exc:
            service.get(memory_id)
        assert exc.value.code == "memory_not_found"


def test_memory_service_appends_scratchpad_and_updates_summary_latest_snapshot(tmp_path):
    path = tmp_path / "memory.jsonl"
    service = MemoryService(
        store=MemoryStore(path),
        session_id="session-1",
        thread_id="thread-1",
    )

    first_note = service.write(kind="scratchpad", content="first note")
    second_note = service.write(kind="scratchpad", content="second note")
    first_summary = service.write(kind="thread_summary", content="started")
    updated_summary = service.write(
        kind="thread_summary",
        content="tests pass",
        tags=["done"],
    )
    session_summary = service.write(kind="session_summary", content="architecture selected")
    updated_session_summary = service.write(
        kind="session_summary",
        content="architecture implemented",
    )

    assert first_note.memory_id != second_note.memory_id
    assert updated_summary.memory_id == first_summary.memory_id
    assert updated_summary.created_at == first_summary.created_at
    assert updated_summary.content == "tests pass"
    assert updated_session_summary.memory_id == session_summary.memory_id
    assert [item.content for item in service.list_current(kind="thread_summary")] == [
        "tests pass"
    ]
    assert len(path.read_text(encoding="utf-8").splitlines()) == 6


def test_memory_service_search_is_bounded_newest_first_and_tag_filtered(tmp_path):
    service = MemoryService(
        store=MemoryStore(tmp_path / "memory.jsonl"),
        session_id="session-1",
        thread_id="thread-1",
    )
    first = service.write(kind="scratchpad", content="pytest first", tags=["python"])
    second = service.write(kind="scratchpad", content="pytest second", tags=["python", "fast"])
    third = service.write(kind="scratchpad", content="pytest third", tags=["python", "fast"])

    result = service.search(
        query="pytest",
        kind="scratchpad",
        tags=["fast"],
        max_results=1,
    )

    assert [item.memory_id for item in result.records] == [third.memory_id]
    assert result.total_matches == 2
    assert result.truncated is True
    assert first.memory_id not in [item.memory_id for item in result.records]
    assert second.memory_id not in [item.memory_id for item in result.records]


def test_memory_service_allows_current_thread_legacy_record_only(tmp_path):
    path = tmp_path / "memory.jsonl"
    path.write_text(
        json.dumps(
            {"scope_id": "thread-1", "kind": "scratchpad", "content": "legacy note"}
        )
        + "\n",
        encoding="utf-8",
    )
    store = MemoryStore(path)

    current = MemoryService(store=store, session_id="session-1", thread_id="thread-1")
    sibling = MemoryService(store=store, session_id="session-1", thread_id="thread-2")

    assert [item.content for item in current.search(query="legacy").records] == [
        "legacy note"
    ]
    assert sibling.search(query="legacy").records == ()


@pytest.mark.parametrize(
    "operation, expected_code",
    [
        (lambda service: service.write(kind="unknown", content="note"), "memory_scope_invalid"),
        (lambda service: service.write(kind="scratchpad", content=" "), "memory_content_invalid"),
        (lambda service: service.write(kind="scratchpad", content="x" * 16001), "memory_content_invalid"),
        (lambda service: service.write(kind="scratchpad", content="note", tags=["x" * 65]), "memory_tags_invalid"),
        (lambda service: service.search(query=" "), "memory_query_invalid"),
        (lambda service: service.search(query="note", max_results=0), "memory_limit_invalid"),
        (lambda service: service.search(query="note", max_results=21), "memory_limit_invalid"),
    ],
)
def test_memory_service_rejects_invalid_writes_and_queries(tmp_path, operation, expected_code):
    service = MemoryService(
        store=MemoryStore(tmp_path / "memory.jsonl"),
        session_id="session-1",
        thread_id="thread-1",
    )

    with pytest.raises(MemoryServiceError) as exc:
        operation(service)

    assert exc.value.code == expected_code
    assert service.list_current() == []


def test_memory_service_rejects_foreign_legacy_scope_override(tmp_path):
    service = MemoryService(
        store=MemoryStore(tmp_path / "memory.jsonl"),
        session_id="session-1",
        thread_id="thread-1",
    )

    service.validate_legacy_scope_override("thread-1")
    with pytest.raises(MemoryServiceError) as exc:
        service.validate_legacy_scope_override("thread-2")

    assert exc.value.code == "memory_scope_denied"
