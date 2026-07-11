from __future__ import annotations

from dataclasses import dataclass

from coding_agent_harness.session.store import SessionRecord, SessionStore
from coding_agent_harness.thread.store import ThreadRecord, ThreadStore


class ThreadLifecycleError(RuntimeError):
    def __init__(self, *, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class ThreadLifecycleStatus:
    session: SessionRecord
    active_thread: ThreadRecord | None


class ThreadLifecycleService:
    def __init__(
        self,
        *,
        session_store: SessionStore,
        thread_store: ThreadStore,
        workspace_root: str,
    ) -> None:
        self.session_store = session_store
        self.thread_store = thread_store
        self.workspace_root = workspace_root

    def ensure_workspace_session(self) -> SessionRecord:
        try:
            active = self.session_store.get_active_session(self.workspace_root)
        except Exception as exc:
            if getattr(exc, "code", None) == "workspace_session_ambiguous":
                raise ThreadLifecycleError(code="workspace_session_ambiguous") from exc
            raise
        if active is not None:
            return active
        return self.session_store.create_session(self.workspace_root)

    def create_primary_thread(
        self,
        *,
        profile_id: str,
        title: str,
        make_active: bool = True,
    ) -> ThreadRecord:
        if not profile_id.strip() or not title.strip():
            raise ThreadLifecycleError(code="thread_configuration_invalid")
        session = self.ensure_workspace_session()
        thread = self.thread_store.create_thread(
            session_id=session.session_id,
            profile_id=profile_id,
            title=title,
        )
        if make_active:
            self.session_store.set_active_thread(session.session_id, thread.thread_id)
        return thread

    def resolve_primary_thread(
        self,
        *,
        default_profile_id: str,
        requested_thread_id: str | None = None,
    ) -> ThreadRecord:
        session = self.ensure_workspace_session()
        if requested_thread_id is not None:
            thread = self._get_primary_thread(session, requested_thread_id)
            if thread.status == "archived":
                raise ThreadLifecycleError(code="thread_archived")
            self.session_store.set_active_thread(session.session_id, thread.thread_id)
            return thread
        if session.active_thread_id is not None:
            thread = self._get_primary_thread(session, session.active_thread_id)
            if thread.status != "archived":
                return thread
            self.session_store.set_active_thread(session.session_id, None)
        return self.create_primary_thread(
            profile_id=default_profile_id,
            title="Main",
        )

    def use_primary_thread(self, thread_id: str) -> ThreadRecord:
        session = self.ensure_workspace_session()
        thread = self._get_primary_thread(session, thread_id)
        if thread.status == "archived":
            thread = self.thread_store.update_thread_status(thread.thread_id, "ready")
        elif thread.status != "ready":
            raise ThreadLifecycleError(code="thread_not_resumable")
        self.session_store.set_active_thread(session.session_id, thread.thread_id)
        return thread

    def archive_primary_thread(self, thread_id: str) -> ThreadRecord:
        session = self.ensure_workspace_session()
        thread = self._get_primary_thread(session, thread_id)
        archived = self.thread_store.update_thread_status(thread.thread_id, "archived")
        if session.active_thread_id == thread.thread_id:
            self.session_store.set_active_thread(session.session_id, None)
        return archived

    def list_threads(self, *, include_workers: bool = True) -> list[ThreadRecord]:
        session = self.ensure_workspace_session()
        return [
            thread
            for thread in self.thread_store.list_threads()
            if thread.session_id == session.session_id
            and (include_workers or thread.thread_kind == "primary")
        ]

    def status(self) -> ThreadLifecycleStatus:
        session = self.ensure_workspace_session()
        if session.active_thread_id is None:
            return ThreadLifecycleStatus(session=session, active_thread=None)
        try:
            active = self.thread_store.get_thread(session.active_thread_id)
        except KeyError as exc:
            raise ThreadLifecycleError(code="active_thread_not_found") from exc
        return ThreadLifecycleStatus(session=session, active_thread=active)

    def _get_primary_thread(
        self,
        session: SessionRecord,
        thread_id: str,
    ) -> ThreadRecord:
        try:
            thread = self.thread_store.get_thread(thread_id)
        except KeyError as exc:
            raise ThreadLifecycleError(code="thread_not_found") from exc
        if thread.session_id != session.session_id:
            raise ThreadLifecycleError(code="thread_session_mismatch")
        if thread.thread_kind != "primary":
            raise ThreadLifecycleError(code="thread_not_primary")
        return thread
