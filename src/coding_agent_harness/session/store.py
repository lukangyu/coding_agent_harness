from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone

from coding_agent_harness.ids import DeterministicIdProvider


@dataclass(frozen=True)
class SessionRecord:
    session_id: str
    workspace_root: str
    status: str = "active"
    active_thread_id: str | None = None
    created_at: str = ""
    updated_at: str = ""


class SessionStore:
    def __init__(self, ids: DeterministicIdProvider) -> None:
        self.ids = ids
        self._sessions: dict[str, SessionRecord] = {}

    def create_session(self, workspace_root: str) -> SessionRecord:
        now = _now()
        session = SessionRecord(
            session_id=self.ids.new_id("session"),
            workspace_root=workspace_root,
            created_at=now,
            updated_at=now,
        )
        self._sessions[session.session_id] = session
        return session

    def get_session(self, session_id: str) -> SessionRecord:
        return self._sessions[session_id]

    def set_active_thread(self, session_id: str, thread_id: str) -> SessionRecord:
        session = self.get_session(session_id)
        updated = replace(session, active_thread_id=thread_id, updated_at=_now())
        self._sessions[session_id] = updated
        return updated


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
