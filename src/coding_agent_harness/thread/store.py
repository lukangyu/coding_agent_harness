from __future__ import annotations

from dataclasses import asdict, dataclass, replace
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


@dataclass(frozen=True)
class ThreadMessage:
    message_id: str
    session_id: str
    thread_id: str
    source_thread_id: str
    target_thread_id: str
    message_type: str
    content: str
    created_at: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


class ThreadStore:
    def __init__(self, ids: DeterministicIdProvider) -> None:
        self.ids = ids
        self._threads: dict[str, ThreadRecord] = {}
        self._messages: dict[str, list[ThreadMessage]] = {}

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

    def list_threads(self) -> list[ThreadRecord]:
        return [self._threads[thread_id] for thread_id in sorted(self._threads)]

    def update_thread_status(self, thread_id: str, status: str) -> ThreadRecord:
        thread = self.get_thread(thread_id)
        updated = replace(thread, status=status, updated_at=_now())
        self._threads[thread_id] = updated
        return updated

    def append_message(
        self,
        *,
        source_thread_id: str,
        target_thread_id: str,
        content: str,
        message_type: str = "task",
    ) -> ThreadMessage:
        target = self.get_thread(target_thread_id)
        message = ThreadMessage(
            message_id=self.ids.new_id("message"),
            session_id=target.session_id,
            thread_id=target.thread_id,
            source_thread_id=source_thread_id,
            target_thread_id=target_thread_id,
            message_type=message_type,
            content=content,
            created_at=_now(),
        )
        self._messages.setdefault(target_thread_id, []).append(message)
        return message

    def list_messages(self, thread_id: str) -> list[ThreadMessage]:
        self.get_thread(thread_id)
        return list(self._messages.get(thread_id, []))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
