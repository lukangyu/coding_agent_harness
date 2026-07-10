from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from coding_agent_harness.eval.replay import evaluate_replay_invariants, replay_events


@dataclass(frozen=True)
class GoldenTrace:
    trace_id: str
    event_types: tuple[str, ...]
    event_count: int
    event_type_hash: str
    schema_version: str = "1"

    def to_dict(self) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "event_types": list(self.event_types),
            "event_count": self.event_count,
            "event_type_hash": self.event_type_hash,
            "schema_version": self.schema_version,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> GoldenTrace:
        return cls(
            trace_id=str(payload["trace_id"]),
            event_types=tuple(str(event_type) for event_type in payload["event_types"]),
            event_count=int(payload["event_count"]),
            event_type_hash=str(payload["event_type_hash"]),
            schema_version=str(payload.get("schema_version", "1")),
        )


@dataclass(frozen=True)
class GoldenTraceCheckReport:
    ok: bool
    trace_id: str
    event_count_match: bool
    event_type_hash_match: bool
    replay_invariants_ok: bool
    failures: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "trace_id": self.trace_id,
            "event_count_match": self.event_count_match,
            "event_type_hash_match": self.event_type_hash_match,
            "replay_invariants_ok": self.replay_invariants_ok,
            "failures": self.failures,
        }


class GoldenTraceStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def create(self, trace_id: str, events_path: str | Path) -> GoldenTrace:
        trace = self._trace_from_events(trace_id, events_path)
        self.root.mkdir(parents=True, exist_ok=True)
        self._trace_path(trace_id).write_text(json.dumps(trace.to_dict(), sort_keys=True, indent=2) + "\n", encoding="utf-8")
        return trace

    def load(self, trace_id: str) -> GoldenTrace:
        return GoldenTrace.from_dict(json.loads(self._trace_path(trace_id).read_text(encoding="utf-8")))

    def check(self, trace_id: str, events_path: str | Path) -> GoldenTraceCheckReport:
        expected = self.load(trace_id)
        actual = self._trace_from_events(trace_id, events_path)
        replay_report = evaluate_replay_invariants(events_path)
        failures: list[dict[str, Any]] = []

        if expected.event_count != actual.event_count:
            failures.append({"kind": "event_count", "expected": expected.event_count, "actual": actual.event_count})
        if expected.event_type_hash != actual.event_type_hash or expected.event_types != actual.event_types:
            failures.append(
                {
                    "kind": "event_type_sequence",
                    "expected_hash": expected.event_type_hash,
                    "actual_hash": actual.event_type_hash,
                }
            )
        for failure in replay_report.failures:
            failures.append(
                {
                    "kind": "replay_invariant",
                    "invariant_id": failure.invariant_id,
                    "event_sequence": failure.event_sequence,
                    "message": failure.message,
                }
            )

        return GoldenTraceCheckReport(
            ok=not failures,
            trace_id=trace_id,
            event_count_match=expected.event_count == actual.event_count,
            event_type_hash_match=expected.event_type_hash == actual.event_type_hash,
            replay_invariants_ok=replay_report.ok,
            failures=failures,
        )

    def _trace_path(self, trace_id: str) -> Path:
        if re.fullmatch(r"[A-Za-z0-9_.-]+", trace_id) is None:
            raise ValueError(f"invalid trace id: {trace_id}")
        return self.root / f"{trace_id}.json"

    def _trace_from_events(self, trace_id: str, events_path: str | Path) -> GoldenTrace:
        event_types = tuple(event.event_type for event in replay_events(events_path))
        return GoldenTrace(
            trace_id=trace_id,
            event_types=event_types,
            event_count=len(event_types),
            event_type_hash=_event_type_hash(event_types),
        )


def _event_type_hash(event_types: tuple[str, ...]) -> str:
    return hashlib.sha256(json.dumps(list(event_types), separators=(",", ":")).encode("utf-8")).hexdigest()
