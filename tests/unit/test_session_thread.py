import pytest

from coding_agent_harness.ids import DeterministicIdProvider
from coding_agent_harness.session.store import SessionStore, SessionStoreError
from coding_agent_harness.thread.service import ThreadLifecycleError, ThreadLifecycleService
from coding_agent_harness.thread.store import ThreadStore, ThreadStoreError


def test_session_manages_threads():
    ids = DeterministicIdProvider(prefix="test")
    sessions = SessionStore(ids)
    threads = ThreadStore(ids)

    session = sessions.create_session(workspace_root="/tmp/work")
    thread = threads.create_thread(session_id=session.session_id, profile_id="coding", title="Main")
    sessions.set_active_thread(session.session_id, thread.thread_id)

    assert sessions.get_session(session.session_id).active_thread_id == thread.thread_id
    assert threads.get_thread(thread.thread_id).session_id == session.session_id


def test_worker_thread_uses_same_session():
    ids = DeterministicIdProvider(prefix="test")
    threads = ThreadStore(ids)
    parent = threads.create_thread(session_id="s-1", profile_id="coding", title="Main")
    worker = threads.create_worker_thread(parent_thread_id=parent.thread_id, profile_id="research", title="Research")

    assert worker.session_id == parent.session_id
    assert worker.parent_thread_id == parent.thread_id
    assert worker.thread_kind == "worker"


def test_session_store_reloads_latest_snapshot_and_continues_ids(tmp_path):
    path = tmp_path / "sessions.jsonl"
    first_ids = DeterministicIdProvider(prefix="workspace")
    first_store = SessionStore(first_ids, path=path)
    first = first_store.create_session(workspace_root="/tmp/work")
    first_store.set_active_thread(first.session_id, "workspace-thread-0001")

    second_ids = DeterministicIdProvider(prefix="workspace")
    second_store = SessionStore(second_ids, path=path)

    assert second_store.get_session(first.session_id).active_thread_id == "workspace-thread-0001"
    assert second_store.list_sessions() == [second_store.get_session(first.session_id)]
    second_store.set_active_thread(first.session_id, None)
    second = second_store.create_session(workspace_root="/tmp/other")
    assert second.session_id == "workspace-session-0002"
    assert SessionStore(DeterministicIdProvider(prefix="workspace"), path=path).get_session(
        first.session_id
    ).active_thread_id is None


def test_session_store_switches_active_session_within_workspace():
    store = SessionStore(DeterministicIdProvider(prefix="workspace"))
    first = store.create_session("/tmp/work", title="First conversation")
    second = store.create_session("/tmp/work", title="Second conversation")

    assert store.get_session(first.session_id).status == "inactive"
    assert store.get_active_session("/tmp/work").session_id == second.session_id

    resumed = store.activate_session(first.session_id)

    assert resumed.status == "active"
    assert store.get_session(second.session_id).status == "inactive"
    assert store.get_active_session("/tmp/work").session_id == first.session_id


def test_thread_store_reloads_snapshots_messages_and_continues_ids(tmp_path):
    thread_path = tmp_path / "threads.jsonl"
    message_path = tmp_path / "messages.jsonl"
    first_store = ThreadStore(
        DeterministicIdProvider(prefix="workspace"),
        path=thread_path,
        message_path=message_path,
    )
    parent = first_store.create_thread(session_id="workspace-session-0001", profile_id="coding", title="Main")
    worker = first_store.create_worker_thread(parent_thread_id=parent.thread_id, profile_id="research", title="Research")
    message = first_store.append_message(
        source_thread_id=parent.thread_id,
        target_thread_id=worker.thread_id,
        content="inspect docs",
    )
    first_store.update_thread_status(worker.thread_id, "closed")

    second_store = ThreadStore(
        DeterministicIdProvider(prefix="workspace"),
        path=thread_path,
        message_path=message_path,
    )

    assert second_store.get_thread(worker.thread_id).status == "closed"
    assert second_store.list_messages(worker.thread_id) == [message]
    next_thread = second_store.create_thread(
        session_id="workspace-session-0001",
        profile_id="plan",
        title="Plan",
    )
    next_message = second_store.append_message(
        source_thread_id=parent.thread_id,
        target_thread_id=next_thread.thread_id,
        content="next",
    )
    assert next_thread.thread_id == "workspace-thread-0003"
    assert next_message.message_id == "workspace-message-0002"


def test_thread_store_conversation_includes_inbound_and_outbound_messages_after_reload(tmp_path):
    thread_path = tmp_path / "threads.jsonl"
    message_path = tmp_path / "messages.jsonl"
    store = ThreadStore(
        DeterministicIdProvider(prefix="workspace"),
        path=thread_path,
        message_path=message_path,
    )
    parent = store.create_thread(session_id="workspace-session-0001", profile_id="coding", title="Main")
    worker = store.create_worker_thread(
        parent_thread_id=parent.thread_id,
        profile_id="research",
        title="Research",
    )
    task = store.append_message(
        source_thread_id=parent.thread_id,
        target_thread_id=worker.thread_id,
        content="inspect docs",
        message_type="task",
    )
    result = store.append_message(
        source_thread_id=worker.thread_id,
        target_thread_id=parent.thread_id,
        content="found docs",
        message_type="result",
    )

    reloaded = ThreadStore(
        DeterministicIdProvider(prefix="workspace"),
        path=thread_path,
        message_path=message_path,
    )

    assert reloaded.list_messages(worker.thread_id) == [task]
    assert reloaded.list_conversation(worker.thread_id) == [task, result]


@pytest.mark.parametrize(
    "store_factory, error_type",
    [
        (
            lambda root: SessionStore(
                DeterministicIdProvider(prefix="workspace"),
                path=root / "sessions.jsonl",
            ),
            SessionStoreError,
        ),
        (
            lambda root: ThreadStore(
                DeterministicIdProvider(prefix="workspace"),
                path=root / "threads.jsonl",
                message_path=root / "messages.jsonl",
            ),
            ThreadStoreError,
        ),
    ],
)
def test_persistent_stores_fail_closed_for_malformed_json(tmp_path, store_factory, error_type):
    (tmp_path / "sessions.jsonl").write_text("{not-json\n", encoding="utf-8")
    (tmp_path / "threads.jsonl").write_text("{not-json\n", encoding="utf-8")

    with pytest.raises(error_type) as exc:
        store_factory(tmp_path)

    assert exc.value.code.endswith("_store_invalid")


def test_deterministic_id_provider_reserve_only_advances_counter():
    ids = DeterministicIdProvider(prefix="workspace")

    ids.reserve("thread", 4)
    ids.reserve("thread", 2)

    assert ids.new_id("thread") == "workspace-thread-0005"


def _persistent_lifecycle(tmp_path):
    ids = DeterministicIdProvider(prefix="workspace")
    sessions = SessionStore(ids, path=tmp_path / "sessions.jsonl")
    threads = ThreadStore(
        ids,
        path=tmp_path / "threads.jsonl",
        message_path=tmp_path / "messages.jsonl",
    )
    return ThreadLifecycleService(
        session_store=sessions,
        thread_store=threads,
        workspace_root=str(tmp_path),
    )


def test_lifecycle_bootstraps_and_reconstructs_active_primary_thread(tmp_path):
    first_service = _persistent_lifecycle(tmp_path)

    first = first_service.resolve_primary_thread(default_profile_id="coding")
    first_status = first_service.status()

    second_service = _persistent_lifecycle(tmp_path)
    second = second_service.resolve_primary_thread(default_profile_id="plan")
    second_status = second_service.status()

    assert second == first
    assert first.profile_id == "coding"
    assert first_status.session.session_id == second_status.session.session_id
    assert second_status.active_thread == first


def test_lifecycle_create_use_and_archive_transitions_persist(tmp_path):
    service = _persistent_lifecycle(tmp_path)
    first = service.resolve_primary_thread(default_profile_id="coding")
    second = service.create_primary_thread(profile_id="plan", title="Plan")

    assert service.status().active_thread == second
    assert [thread.thread_id for thread in service.list_threads(include_workers=False)] == [
        first.thread_id,
        second.thread_id,
    ]
    service.use_primary_thread(first.thread_id)
    archived = service.archive_primary_thread(first.thread_id)

    assert archived.status == "archived"
    assert service.status().active_thread is None
    resumed = service.use_primary_thread(first.thread_id)
    assert resumed.status == "ready"
    assert _persistent_lifecycle(tmp_path).status().active_thread == resumed


def test_lifecycle_rejects_worker_as_user_primary_thread(tmp_path):
    service = _persistent_lifecycle(tmp_path)
    parent = service.resolve_primary_thread(default_profile_id="coding")
    worker = service.thread_store.create_worker_thread(
        parent_thread_id=parent.thread_id,
        profile_id="research",
        title="Worker",
    )

    with pytest.raises(ThreadLifecycleError) as exc:
        service.use_primary_thread(worker.thread_id)

    assert exc.value.code == "thread_not_primary"


def test_lifecycle_does_not_silently_reuse_archived_thread(tmp_path):
    service = _persistent_lifecycle(tmp_path)
    first = service.resolve_primary_thread(default_profile_id="coding")
    service.archive_primary_thread(first.thread_id)

    replacement = service.resolve_primary_thread(default_profile_id="review")

    assert replacement.thread_id != first.thread_id
    assert replacement.profile_id == "review"
    assert service.thread_store.get_thread(first.thread_id).status == "archived"


def test_lifecycle_rejects_unknown_requested_thread_with_stable_code(tmp_path):
    service = _persistent_lifecycle(tmp_path)

    with pytest.raises(ThreadLifecycleError) as exc:
        service.resolve_primary_thread(default_profile_id="coding", requested_thread_id="missing")

    assert exc.value.code == "thread_not_found"
