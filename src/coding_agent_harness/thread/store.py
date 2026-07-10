from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone

from coding_agent_harness.ids import DeterministicIdProvider


@dataclass(frozen=True)
class ThreadRecord:
    thread_id: str
    session_id: str
    profile_id: str
    title: str
    parent_thread_id: str | None = None
    thread_kind: str = "primary"
    status: str = "ready"
    created_at: str = ""
    updated_at: str = ""


class ThreadStore:
    def __init__(self, ids: DeterministicIdProvider) -> None:
        self.ids = ids
        self._threads: dict[str, ThreadRecord] = {}

    def create_thread(
        self,
        *,
        session_id: str,
        profile_id: str,
        title: str,
        thread_kind: str = "primary",
        parent_thread_id: str | None = None,
    ) -> ThreadRecord:
        now = _now()
        thread = ThreadRecord(
            thread_id=self.ids.new_id("thread"),
            session_id=session_id,
            profile_id=profile_id,
            title=title,
            parent_thread_id=parent_thread_id,
            thread_kind=thread_kind,
            created_at=now,
            updated_at=now,
        )
        self._threads[thread.thread_id] = thread
        return thread

    def create_worker_thread(self, *, parent_thread_id: str, profile_id: str, title: str) -> ThreadRecord:
        parent = self.get_thread(parent_thread_id)
        return self.create_thread(
            session_id=parent.session_id,
            profile_id=profile_id,
            title=title,
            thread_kind="worker",
            parent_thread_id=parent.thread_id,
        )

    def get_thread(self, thread_id: str) -> ThreadRecord:
        return self._threads[thread_id]

    def update_thread_status(self, thread_id: str, status: str) -> ThreadRecord:
        thread = self.get_thread(thread_id)
        updated = replace(thread, status=status, updated_at=_now())
        self._threads[thread_id] = updated
        return updated


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
