from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from coding_agent_harness.events.store import EventEnvelope, JsonlEventStore


@dataclass(frozen=True)
class ReplayInvariantFailure:
    invariant_id: str
    event_sequence: int | None
    message: str


@dataclass(frozen=True)
class ReplayInvariantReport:
    ok: bool
    checked_invariant_count: int
    failed_invariant_count: int
    failures: list[ReplayInvariantFailure] = field(default_factory=list)


def replay_events(path: str | Path) -> list[EventEnvelope]:
    return list(JsonlEventStore(path).replay())


def evaluate_replay_invariants(path: str | Path) -> ReplayInvariantReport:
    events = replay_events(path)
    failures = []
    failures.extend(_check_tool_lifecycle_order(events))
    failures.extend(_check_model_request_order(events))
    failures.extend(_check_budget_exceeded_payload(events))
    failures.extend(_check_secret_like_event_payload(events))
    return ReplayInvariantReport(
        ok=not failures,
        checked_invariant_count=4,
        failed_invariant_count=len(failures),
        failures=failures,
    )


def _check_tool_lifecycle_order(events: list[EventEnvelope]) -> list[ReplayInvariantFailure]:
    failures: list[ReplayInvariantFailure] = []
    approved_by_thread: dict[str | None, int] = {}
    for event in events:
        if event.event_type == "PolicyEvaluated" and event.payload.get("decision") == "approved":
            approved_by_thread[event.thread_id] = approved_by_thread.get(event.thread_id, 0) + 1
        elif event.event_type == "ApprovalGranted":
            approved_by_thread[event.thread_id] = approved_by_thread.get(event.thread_id, 0) + 1
        elif event.event_type == "ToolExecutionStarted":
            approvals = approved_by_thread.get(event.thread_id, 0)
            if approvals <= 0:
                failures.append(
                    ReplayInvariantFailure(
                        invariant_id="tool_lifecycle_order",
                        event_sequence=event.sequence,
                        message=f"ToolExecutionStarted before policy approval in thread {event.thread_id}",
                    )
                )
            else:
                approved_by_thread[event.thread_id] = approvals - 1
    return failures


def _check_model_request_order(events: list[EventEnvelope]) -> list[ReplayInvariantFailure]:
    failures: list[ReplayInvariantFailure] = []
    pending_by_thread: dict[str | None, int] = {}
    for event in events:
        if event.event_type == "ModelRequestPrepared":
            pending_by_thread[event.thread_id] = pending_by_thread.get(event.thread_id, 0) + 1
        elif event.event_type in {"ModelResponseReceived", "ModelErrorReceived"}:
            pending = pending_by_thread.get(event.thread_id, 0)
            if pending <= 0:
                failures.append(
                    ReplayInvariantFailure(
                        invariant_id="model_request_order",
                        event_sequence=event.sequence,
                        message=f"{event.event_type} before ModelRequestPrepared in thread {event.thread_id}",
                    )
                )
            else:
                pending_by_thread[event.thread_id] = pending - 1
    return failures


def _check_secret_like_event_payload(events: list[EventEnvelope]) -> list[ReplayInvariantFailure]:
    failures = []
    for event in events:
        payload_text = json.dumps(event.payload, sort_keys=True)
        if _looks_secret_like(payload_text):
            failures.append(
                ReplayInvariantFailure(
                    invariant_id="secret_like_event_payload",
                    event_sequence=event.sequence,
                    message=f"secret-like value found in event payload at sequence {event.sequence}",
                )
            )
    return failures


def _looks_secret_like(value: str) -> bool:
    patterns = (
        r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+",
        r"\b[A-Za-z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD)[A-Za-z0-9_]*=([^\s\"}]+)",
        r"\bsk-[A-Za-z0-9_-]{8,}",
    )
    return any(re.search(pattern, value) for pattern in patterns)


def _check_budget_exceeded_payload(events: list[EventEnvelope]) -> list[ReplayInvariantFailure]:
    failures = []
    for event in events:
        if event.event_type != "RunBudgetExceeded":
            continue
        limit = event.payload.get("limit")
        turns_completed = event.payload.get("turns_completed")
        valid = (
            event.payload.get("budget_type") == "turns"
            and isinstance(limit, int)
            and not isinstance(limit, bool)
            and isinstance(turns_completed, int)
            and not isinstance(turns_completed, bool)
            and limit >= 0
            and turns_completed >= 0
            and turns_completed <= limit
        )
        if not valid:
            failures.append(
                ReplayInvariantFailure(
                    invariant_id="budget_exceeded_payload",
                    event_sequence=event.sequence,
                    message=f"invalid RunBudgetExceeded payload at sequence {event.sequence}",
                )
            )
    return failures
