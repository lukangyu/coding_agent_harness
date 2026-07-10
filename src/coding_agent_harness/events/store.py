from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from uuid import uuid4


@dataclass(frozen=True)
class EventEnvelope:
    event_id: str
    event_type: str
    thread_id: str | None
    sequence: int
    payload: dict[str, Any]
    session_id: str | None = None
    run_id: str | None = None
    turn_id: str | None = None
    correlation_id: str | None = None
    causation_id: str | None = None
    producer: str = "events"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    metadata: dict[str, Any] = field(default_factory=dict)
    schema_version: str = "1"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EventEnvelope":
        return cls(**data)


class JsonlEventStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(
        self,
        *,
        event_type: str,
        payload: dict[str, Any],
        thread_id: str | None = None,
        session_id: str | None = None,
        run_id: str | None = None,
        turn_id: str | None = None,
        correlation_id: str | None = None,
        causation_id: str | None = None,
        producer: str = "events",
        metadata: dict[str, Any] | None = None,
    ) -> EventEnvelope:
        event = EventEnvelope(
            event_id=f"event-{uuid4().hex}",
            event_type=event_type,
            thread_id=thread_id,
            sequence=self._next_sequence(thread_id),
            payload=payload,
            session_id=session_id,
            run_id=run_id,
            turn_id=turn_id,
            correlation_id=correlation_id,
            causation_id=causation_id,
            producer=producer,
            metadata=metadata or {},
        )
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event.to_dict(), sort_keys=True) + "\n")
        return event

    def replay(self, thread_id: str | None = None) -> Iterable[EventEnvelope]:
        for event in self.list_events():
            if thread_id is None or event.thread_id == thread_id:
                yield event

    def list_events(self) -> list[EventEnvelope]:
        if not self.path.exists():
            return []
        events: list[EventEnvelope] = []
        with self.path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    events.append(EventEnvelope.from_dict(json.loads(line)))
        return events

    def _next_sequence(self, thread_id: str | None) -> int:
        matching = [event.sequence for event in self.list_events() if event.thread_id == thread_id]
        return max(matching, default=0) + 1
