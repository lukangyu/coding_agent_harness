from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol

from coding_agent_harness.agent.profile import AgentProfileRegistry
from coding_agent_harness.config.loader import ConfigLoader
from coding_agent_harness.context.ledger import ContextLedger
from coding_agent_harness.goal.governor import GoalSpec
from coding_agent_harness.governance.approval import ApprovalStore
from coding_agent_harness.ingress.requests import ApprovalSubmitted, CancelRequested, UserInputSubmitted
from coding_agent_harness.model.provider import ModelStreamDelta
from coding_agent_harness.runtime.react_runtime import (
    RunResult,
    RuntimeProgressUpdate,
    UserInputStore,
)
from coding_agent_harness.runtime.state import RuntimeStateStore
from coding_agent_harness.thread.store import ThreadRecord


@dataclass(frozen=True)
class TuiThreadItem:
    thread_id: str
    title: str
    profile_id: str
    kind: str
    status: str
    is_active: bool


@dataclass(frozen=True)
class TuiSessionItem:
    session_id: str
    title: str
    status: str
    is_active: bool


@dataclass(frozen=True)
class TuiHistoryEntry:
    kind: str
    label: str
    content: str
    ok: bool | None = None


@dataclass(frozen=True)
class TuiPendingApproval:
    approval_id: str
    tool_name: str
    reason: str


@dataclass(frozen=True)
class TuiPendingQuestion:
    question_id: str
    question: str


@dataclass(frozen=True)
class TuiSnapshot:
    workspace: str
    provider_id: str
    model_id: str
    active_session_id: str
    sessions: tuple[TuiSessionItem, ...]
    active_thread_id: str | None
    selected_thread_id: str | None
    threads: tuple[TuiThreadItem, ...]
    history: tuple[TuiHistoryEntry, ...]
    runtime_status: str
    pending_approval: TuiPendingApproval | None = None
    pending_question: TuiPendingQuestion | None = None

    @property
    def selected_thread(self) -> TuiThreadItem | None:
        return next(
            (item for item in self.threads if item.thread_id == self.selected_thread_id),
            None,
        )


@dataclass(frozen=True)
class TuiRunOutcome:
    status: str
    final_message: str | None = None
    approval_id: str | None = None
    question_id: str | None = None


class TuiBackend(Protocol):
    def set_stream_observer(
        self,
        observer: Callable[[ModelStreamDelta], None] | None,
    ) -> None: ...

    def set_progress_observer(
        self,
        observer: Callable[[RuntimeProgressUpdate], None] | None,
    ) -> None: ...

    def snapshot(self, thread_id: str | None = None) -> TuiSnapshot: ...

    def start_new_conversation(self) -> TuiSnapshot: ...

    def resume_conversation(self, conversation_id: str) -> TuiSnapshot: ...

    def run(self, message: str, thread_id: str | None) -> TuiRunOutcome: ...

    def run_goal(
        self,
        message: str,
        *,
        objective: str,
        criteria: list[str],
        thread_id: str | None,
    ) -> TuiRunOutcome: ...

    def submit_approval(self, approval_id: str, decision: str) -> TuiRunOutcome: ...

    def submit_answer(self, question_id: str, answer: str) -> TuiRunOutcome: ...

    def cancel(self, thread_id: str | None) -> TuiRunOutcome: ...

    def compact_context(self, thread_id: str | None) -> TuiRunOutcome: ...


class WorkspaceTuiBackend:
    """Maps TUI operations onto existing workspace services and Runtime ingress."""

    def __init__(
        self,
        workspace: str | Path,
        *,
        model_script_path: str | Path | None = None,
    ) -> None:
        self.workspace = Path(workspace).resolve()
        self.model_script_path = (
            Path(model_script_path).resolve() if model_script_path is not None else None
        )
        self._selected_thread_id: str | None = None
        self._runtimes: dict[str, object] = {}
        self._goal_counter = 0
        self._stream_observer: Callable[[ModelStreamDelta], None] | None = None
        self._progress_observer: Callable[[RuntimeProgressUpdate], None] | None = None

    def set_stream_observer(
        self,
        observer: Callable[[ModelStreamDelta], None] | None,
    ) -> None:
        self._stream_observer = observer
        for runtime in self._runtimes.values():
            runtime.stream_observer = observer

    def set_progress_observer(
        self,
        observer: Callable[[RuntimeProgressUpdate], None] | None,
    ) -> None:
        self._progress_observer = observer
        for runtime in self._runtimes.values():
            runtime.progress_observer = observer

    def snapshot(self, thread_id: str | None = None) -> TuiSnapshot:
        snapshot = ConfigLoader().load(self.workspace)
        lifecycle = self._lifecycle()
        status = lifecycle.status()
        if status.active_thread is None:
            active = lifecycle.resolve_primary_thread(
                default_profile_id=self._configured_profile(snapshot.normalized_settings)
            )
        else:
            active = status.active_thread

        threads = lifecycle.list_threads(include_workers=True)
        selected = active
        self._selected_thread_id = selected.thread_id
        state = RuntimeStateStore(
            self.workspace / ".coding-agent" / "runtime-state" / f"{selected.thread_id}.json"
        ).read()
        runtime_status = state.status if state is not None else selected.status
        pending_approval = self._pending_approval(
            state.pending_approval_id if state is not None else None
        )
        pending_question = self._pending_question(
            state.pending_question_id if state is not None else None
        )
        settings = snapshot.normalized_settings
        model_settings = settings.get("model", {})
        sessions = [
            session
            for session in lifecycle.session_store.list_sessions()
            if session.workspace_root == str(self.workspace)
        ]
        return TuiSnapshot(
            workspace=str(self.workspace),
            provider_id=str(model_settings.get("provider", "mock")),
            model_id=str(model_settings.get("model", "scripted")),
            active_session_id=status.session.session_id,
            sessions=tuple(
                TuiSessionItem(
                    session_id=session.session_id,
                    title=session.title,
                    status=session.status,
                    is_active=session.session_id == status.session.session_id,
                )
                for session in sessions
            ),
            active_thread_id=active.thread_id,
            selected_thread_id=selected.thread_id,
            threads=tuple(
                TuiThreadItem(
                    thread_id=item.thread_id,
                    title=item.title,
                    profile_id=item.profile_id,
                    kind=item.thread_kind,
                    status=item.status,
                    is_active=item.thread_id == active.thread_id,
                )
                for item in threads
            ),
            history=self._history(selected.thread_id),
            runtime_status=runtime_status,
            pending_approval=pending_approval,
            pending_question=pending_question,
        )

    def select_thread(self, thread_id: str) -> TuiSnapshot:
        lifecycle = self._lifecycle()
        record = next(
            (item for item in lifecycle.list_threads(include_workers=True) if item.thread_id == thread_id),
            None,
        )
        if record is None:
            raise KeyError(thread_id)
        if record.thread_kind == "primary":
            lifecycle.use_primary_thread(thread_id)
        self._selected_thread_id = thread_id
        return self.snapshot(thread_id)

    def create_thread(self, title: str, profile_id: str) -> ThreadRecord:
        clean_title = title.strip()
        AgentProfileRegistry.built_in().get(profile_id)
        record = self._lifecycle().create_primary_thread(
            profile_id=profile_id,
            title=clean_title,
        )
        self._selected_thread_id = record.thread_id
        return record

    def start_new_conversation(self) -> TuiSnapshot:
        snapshot = ConfigLoader().load(self.workspace)
        lifecycle = self._lifecycle()
        session_count = len(
            [
                item
                for item in lifecycle.session_store.list_sessions()
                if item.workspace_root == str(self.workspace)
            ]
        )
        lifecycle.session_store.create_session(
            str(self.workspace), title=f"Conversation {session_count + 1}"
        )
        record = lifecycle.create_primary_thread(
            profile_id=self._configured_profile(snapshot.normalized_settings),
            title="Main",
        )
        self._selected_thread_id = record.thread_id
        return self.snapshot()

    def resume_conversation(self, conversation_id: str) -> TuiSnapshot:
        lifecycle = self._lifecycle()
        session = lifecycle.session_store.get_session(conversation_id)
        if session.workspace_root != str(self.workspace):
            raise KeyError(conversation_id)
        lifecycle.session_store.activate_session(conversation_id)
        record = lifecycle.resolve_primary_thread(
            default_profile_id=self._configured_profile(
                ConfigLoader().load(self.workspace).normalized_settings
            )
        )
        self._selected_thread_id = record.thread_id
        return self.snapshot()

    def archive_thread(self, thread_id: str) -> ThreadRecord:
        archived = self._lifecycle().archive_primary_thread(thread_id)
        self._runtimes.pop(thread_id, None)
        if self._selected_thread_id == thread_id:
            self._selected_thread_id = None
        return archived

    def run(self, message: str, thread_id: str | None) -> TuiRunOutcome:
        runtime = self._runtime(thread_id)
        return self._outcome(runtime.run_user_message(message.strip()))

    def run_goal(
        self,
        message: str,
        *,
        objective: str,
        criteria: list[str],
        thread_id: str | None,
    ) -> TuiRunOutcome:
        self._goal_counter += 1
        runtime = self._runtime(thread_id)
        goal_spec = GoalSpec(
            goal_id=f"goal-tui-{self._goal_counter:04d}",
            objective=objective.strip(),
            success_criteria=[item.strip() for item in criteria if item.strip()],
        )
        return self._outcome(runtime.run_goal_message(message.strip(), goal_spec=goal_spec))

    def submit_approval(self, approval_id: str, decision: str) -> TuiRunOutcome:
        record = ApprovalStore(self.workspace / ".coding-agent" / "approvals.jsonl").get(
            approval_id
        )
        runtime = self._runtime(record.thread_id, allow_empty_mock_script=True)
        submission = ApprovalSubmitted.normalize(
            {
                "request_id": "tui-approval",
                "approval_id": approval_id,
                "decision": decision,
                "thread_id": record.thread_id,
            }
        )
        return self._outcome(runtime.submit_approval(submission))

    def submit_answer(self, question_id: str, answer: str) -> TuiRunOutcome:
        record = UserInputStore(
            self.workspace / ".coding-agent" / "user-inputs.jsonl"
        ).get(question_id)
        runtime = self._runtime(record.thread_id)
        submission = UserInputSubmitted.normalize(
            {
                "request_id": "tui-user-input",
                "question_id": question_id,
                "answer": answer.strip(),
                "thread_id": record.thread_id,
            }
        )
        return self._outcome(runtime.submit_user_input(submission))

    def cancel(self, thread_id: str | None) -> TuiRunOutcome:
        runtime = self._runtime(thread_id, allow_empty_mock_script=True)
        submission = CancelRequested.normalize(
            {
                "request_id": "tui-cancel",
                "thread_id": runtime.thread_id,
                "reason": "cancelled from TUI",
            }
        )
        return self._outcome(runtime.submit_cancel(submission))

    def compact_context(self, thread_id: str | None) -> TuiRunOutcome:
        runtime = self._runtime(thread_id)
        return TuiRunOutcome(status=runtime.compact_context())

    def _runtime(self, thread_id: str | None, *, allow_empty_mock_script: bool = False):
        target = thread_id or self.snapshot().active_thread_id
        if target is None:
            raise RuntimeError("thread_target_required")
        if target not in self._runtimes:
            # Import lazily so CLI and TUI remain sibling adapters without an import cycle.
            from coding_agent_harness.cli import _runtime_from_workspace

            self._runtimes[target] = _runtime_from_workspace(
                self.workspace,
                self.model_script_path,
                requested_thread_id=target,
                allow_empty_mock_script=allow_empty_mock_script,
            )
            self._runtimes[target].stream_observer = self._stream_observer
            self._runtimes[target].progress_observer = self._progress_observer
        return self._runtimes[target]

    def _lifecycle(self):
        from coding_agent_harness.cli import _thread_lifecycle_service

        return _thread_lifecycle_service(self.workspace)

    def _history(self, thread_id: str) -> tuple[TuiHistoryEntry, ...]:
        ledger = ContextLedger(
            thread_id,
            self.workspace / ".coding-agent" / "context" / f"{thread_id}.jsonl",
        )
        entries: list[TuiHistoryEntry] = []
        for block in ledger.list():
            if block.metadata.get("pinned") is True:
                continue
            if block.block_type == "message":
                entries.append(TuiHistoryEntry("user", "You", self._display_content(block.content)))
            elif block.block_type == "user_input":
                entries.append(TuiHistoryEntry("user", "Answer", self._display_content(block.content)))
            elif block.block_type == "goal_spec":
                entries.append(TuiHistoryEntry("goal", "Goal", self._display_content(block.content)))
            elif block.block_type == "goal_feedback":
                entries.append(TuiHistoryEntry("goal", "Goal feedback", self._display_content(block.content)))
            elif block.block_type == "final_message":
                entries.append(TuiHistoryEntry("assistant", "Agent", self._display_content(block.content)))
            elif block.block_type == "summary_checkpoint":
                entries.append(TuiHistoryEntry("summary", "Context summary", self._display_content(block.content)))
            elif block.block_type == "model_tool_call":
                label = str(block.metadata.get("tool_name", "tool"))
                entries.append(
                    TuiHistoryEntry(
                        "tool_call",
                        label,
                        self._display_content(
                            block.content,
                            limit=800,
                            marker="[preview truncated]",
                        ),
                    )
                )
            elif block.block_type == "observation":
                label = str(block.metadata.get("tool_name", block.source))
                entries.append(
                    TuiHistoryEntry(
                        "tool_result",
                        label,
                        self._display_content(
                            block.content,
                            limit=1_200,
                            force_truncated=(
                                block.metadata.get("observation_truncated") is True
                                or block.metadata.get("truncated") is True
                            ),
                            marker="[preview truncated]",
                        ),
                        ok=block.metadata.get("ok"),
                    )
                )
        return tuple(entries)

    def _pending_approval(self, approval_id: str | None) -> TuiPendingApproval | None:
        if approval_id is None:
            return None
        try:
            record = ApprovalStore(
                self.workspace / ".coding-agent" / "approvals.jsonl"
            ).get(approval_id)
        except KeyError:
            return None
        if record.status != "pending":
            return None
        return TuiPendingApproval(
            record.approval_id,
            record.tool_name,
            self._display_content(record.reason, limit=500),
        )

    def _pending_question(self, question_id: str | None) -> TuiPendingQuestion | None:
        if question_id is None:
            return None
        try:
            record = UserInputStore(
                self.workspace / ".coding-agent" / "user-inputs.jsonl"
            ).get(question_id)
        except KeyError:
            return None
        if record.status != "pending":
            return None
        return TuiPendingQuestion(
            record.question_id,
            self._display_content(record.question, limit=2_000),
        )

    @staticmethod
    def _configured_profile(settings: dict) -> str:
        agent = settings.get("agent", {})
        return str(agent.get("profile", "coding"))

    @staticmethod
    def _display_content(
        content: str,
        *,
        limit: int = 20_000,
        force_truncated: bool = False,
        marker: str = "[display truncated]",
    ) -> str:
        if not force_truncated and len(content) <= limit:
            return content
        if content.endswith(marker) and len(content) <= limit + len(marker) + 2:
            return content
        return f"{content[:limit]}\n\n{marker}"

    @staticmethod
    def _outcome(result: RunResult) -> TuiRunOutcome:
        return TuiRunOutcome(
            status=result.status,
            final_message=result.final_message,
            approval_id=result.approval_id,
            question_id=result.question_id,
        )
