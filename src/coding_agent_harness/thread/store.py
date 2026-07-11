from __future__ import annotations

import json
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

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


class ThreadStoreError(RuntimeError):
    def __init__(self, *, code: str) -> None:
        super().__init__(code)
        self.code = code


class ThreadStore:
    def __init__(
        self,
        ids: DeterministicIdProvider,
        path: str | Path | None = None,
        message_path: str | Path | None = None,
    ) -> None:
        self.ids = ids
        self.path = Path(path) if path is not None else None
        self.message_path = Path(message_path) if message_path is not None else None
        self._threads: dict[str, ThreadRecord] = {}
        self._messages: dict[str, list[ThreadMessage]] = {}
        self._all_messages: list[ThreadMessage] = []
        if self.path is not None and self.path.exists():
            self._load_threads()
        if self.message_path is not None and self.message_path.exists():
            self._load_messages()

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
        self._persist_thread(thread)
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
        self._persist_thread(updated)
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
        self._all_messages.append(message)
        self._persist_message(message)
        return message

    def list_messages(self, thread_id: str) -> list[ThreadMessage]:
        self.get_thread(thread_id)
        return list(self._messages.get(thread_id, []))

    def list_conversation(self, thread_id: str) -> list[ThreadMessage]:
        self.get_thread(thread_id)
        return [
            message
            for message in self._all_messages
            if message.source_thread_id == thread_id or message.target_thread_id == thread_id
        ]

    def _load_threads(self) -> None:
        assert self.path is not None
        try:
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                payload = json.loads(line)
                if not isinstance(payload, dict):
                    raise ValueError("thread record must be an object")
                record = ThreadRecord(**payload)
                self._threads[record.thread_id] = record
                self._reserve_id("thread", record.thread_id)
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            raise ThreadStoreError(code="thread_store_invalid") from exc

    def _load_messages(self) -> None:
        assert self.message_path is not None
        try:
            for line in self.message_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                payload = json.loads(line)
                if not isinstance(payload, dict):
                    raise ValueError("thread message must be an object")
                message = ThreadMessage(**payload)
                if message.target_thread_id not in self._threads:
                    raise ValueError("thread message target does not exist")
                self._messages.setdefault(message.target_thread_id, []).append(message)
                self._all_messages.append(message)
                self._reserve_id("message", message.message_id)
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            raise ThreadStoreError(code="thread_message_store_invalid") from exc

    def _persist_thread(self, thread: ThreadRecord) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(asdict(thread), sort_keys=True) + "\n")

    def _persist_message(self, message: ThreadMessage) -> None:
        if self.message_path is None:
            return
        self.message_path.parent.mkdir(parents=True, exist_ok=True)
        with self.message_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(message.to_dict(), sort_keys=True) + "\n")

    def _reserve_id(self, kind: str, value: str) -> None:
        prefix = f"{self.ids.prefix}-{kind}-"
        if not value.startswith(prefix):
            return
        try:
            self.ids.reserve(kind, int(value[len(prefix) :]))
        except ValueError:
            return


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
