from __future__ import annotations

import json
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

from coding_agent_harness.ids import DeterministicIdProvider


@dataclass(frozen=True)
class SessionRecord:
    session_id: str
    workspace_root: str
    status: str = "active"
    active_thread_id: str | None = None
    created_at: str = ""
    updated_at: str = ""


class SessionStoreError(RuntimeError):
    def __init__(self, *, code: str) -> None:
        super().__init__(code)
        self.code = code


class SessionStore:
    def __init__(self, ids: DeterministicIdProvider, path: str | Path | None = None) -> None:
        self.ids = ids
        self.path = Path(path) if path is not None else None
        self._sessions: dict[str, SessionRecord] = {}
        if self.path is not None and self.path.exists():
            self._load()

    def create_session(self, workspace_root: str) -> SessionRecord:
        now = _now()
        session = SessionRecord(
            session_id=self.ids.new_id("session"),
            workspace_root=workspace_root,
            created_at=now,
            updated_at=now,
        )
        self._sessions[session.session_id] = session
        self._persist(session)
        return session

    def get_session(self, session_id: str) -> SessionRecord:
        return self._sessions[session_id]

    def list_sessions(self) -> list[SessionRecord]:
        return [self._sessions[session_id] for session_id in sorted(self._sessions)]

    def set_active_thread(self, session_id: str, thread_id: str | None) -> SessionRecord:
        session = self.get_session(session_id)
        updated = replace(session, active_thread_id=thread_id, updated_at=_now())
        self._sessions[session_id] = updated
        self._persist(updated)
        return updated

    def _load(self) -> None:
        assert self.path is not None
        try:
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                payload = json.loads(line)
                if not isinstance(payload, dict):
                    raise ValueError("session record must be an object")
                record = SessionRecord(**payload)
                self._sessions[record.session_id] = record
                self._reserve_id("session", record.session_id)
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            raise SessionStoreError(code="session_store_invalid") from exc

    def _persist(self, session: SessionRecord) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(asdict(session), sort_keys=True) + "\n")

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
