from __future__ import annotations

from pathlib import Path

from coding_agent_harness.events.store import EventEnvelope, JsonlEventStore


def replay_events(path: str | Path) -> list[EventEnvelope]:
    return list(JsonlEventStore(path).replay())
