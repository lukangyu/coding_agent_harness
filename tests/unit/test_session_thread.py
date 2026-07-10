from coding_agent_harness.ids import DeterministicIdProvider
from coding_agent_harness.session.store import SessionStore
from coding_agent_harness.thread.store import ThreadStore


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
