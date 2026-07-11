from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

from coding_agent_harness.events.store import EventEnvelope


@dataclass(frozen=True)
class RuntimeStateSnapshot:
    thread_id: str
    status: str
    last_sequence: int = 0
    pending_approval_id: str | None = None
    pending_question_id: str | None = None
    final_message: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


class RuntimeStateStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def project(self, *, thread_id: str, events: Iterable[EventEnvelope]) -> RuntimeStateSnapshot:
        status = "idle"
        last_sequence = 0
        pending_approval_id: str | None = None
        pending_question_id: str | None = None
        final_message: str | None = None

        for event in events:
            last_sequence = max(last_sequence, event.sequence)
            if event.event_type in {"UserMessageSubmitted", "RunStarted", "ModelResponseReceived", "ToolCallProposed"}:
                status = "running"
                final_message = None
            elif event.event_type == "ApprovalRequired":
                status = "blocked"
                pending_approval_id = event.payload.get("approval_id")
                pending_question_id = None
            elif event.event_type == "UserInputRequired":
                status = "input_required"
                pending_question_id = event.payload.get("question_id")
                pending_approval_id = None
            elif event.event_type in {"ThreadResumed", "ApprovalGranted", "UserInputSubmitted"}:
                status = "running"
                pending_approval_id = None
                pending_question_id = None
            elif event.event_type in {
                "ApprovalDenied",
                "ApprovalRejected",
                "UserInputRejected",
                "PolicyDenied",
                "GoalBlocked",
            }:
                status = "blocked"
                pending_approval_id = None
                pending_question_id = None
                final_message = None
            elif event.event_type == "RunCancelled":
                status = "cancelled"
                pending_approval_id = None
                pending_question_id = None
                final_message = None
            elif event.event_type == "RunBudgetExceeded":
                status = "budget_exceeded"
                pending_approval_id = None
                pending_question_id = None
                final_message = None
            elif event.event_type == "ModelErrorReceived":
                status = "model_error"
                pending_approval_id = None
                pending_question_id = None
                final_message = None
            elif event.event_type == "RunFinished":
                status = "finished"
                final_message = event.payload.get("message")
                pending_approval_id = None
                pending_question_id = None

        return RuntimeStateSnapshot(
            thread_id=thread_id,
            status=status,
            last_sequence=last_sequence,
            pending_approval_id=pending_approval_id,
            pending_question_id=pending_question_id,
            final_message=final_message,
        )

    def write(self, snapshot: RuntimeStateSnapshot) -> RuntimeStateSnapshot:
        self.path.write_text(json.dumps(snapshot.to_dict(), sort_keys=True), encoding="utf-8")
        return snapshot

    def read(self) -> RuntimeStateSnapshot | None:
        if not self.path.exists():
            return None
        return RuntimeStateSnapshot(**json.loads(self.path.read_text(encoding="utf-8")))
