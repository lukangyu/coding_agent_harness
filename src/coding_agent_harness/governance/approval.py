from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

from coding_agent_harness.core.contracts import ToolCall


class ApprovalTransitionError(ValueError):
    def __init__(
        self,
        *,
        approval_id: str,
        current_status: str,
        requested_status: str,
    ) -> None:
        super().__init__(
            f"approval {approval_id} cannot transition from {current_status} to {requested_status}"
        )
        self.approval_id = approval_id
        self.current_status = current_status
        self.requested_status = requested_status


@dataclass(frozen=True)
class ApprovalRecord:
    approval_id: str
    tool_call_id: str
    tool_name: str
    reason: str
    status: str = "pending"
    decision_reason: str | None = None
    tool_call: ToolCall | None = None
    session_id: str | None = None
    thread_id: str | None = None
    run_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class ApprovalStore:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else None
        self._counter = 0
        self._records: dict[str, ApprovalRecord] = {}
        if self.path is not None and self.path.exists():
            self._load()

    def request_approval(
        self,
        *,
        tool_call_id: str,
        tool_name: str,
        reason: str,
        tool_call: ToolCall | None = None,
        session_id: str | None = None,
        thread_id: str | None = None,
        run_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ApprovalRecord:
        self._counter += 1
        record = ApprovalRecord(
            approval_id=f"approval-{self._counter:04d}",
            tool_call_id=tool_call_id,
            tool_name=tool_name,
            reason=reason,
            tool_call=tool_call,
            session_id=session_id,
            thread_id=thread_id,
            run_id=run_id,
            metadata=dict(metadata or {}),
        )
        self._records[record.approval_id] = record
        self._persist(record)
        return record

    def get(self, approval_id: str) -> ApprovalRecord:
        return self._records[approval_id]

    def grant(self, approval_id: str) -> ApprovalRecord:
        return self._transition(approval_id, expected_status="pending", status="approved")

    def deny(self, approval_id: str, *, reason: str) -> ApprovalRecord:
        return self._transition(
            approval_id,
            expected_status="pending",
            status="denied",
            reason=reason,
        )

    def consume(self, approval_id: str) -> ApprovalRecord:
        return self._transition(
            approval_id,
            expected_status="approved",
            status="consumed",
        )

    def update_metadata(self, approval_id: str, metadata: dict[str, Any]) -> ApprovalRecord:
        record = self.get(approval_id)
        updated = replace(record, metadata={**record.metadata, **metadata})
        self._records[approval_id] = updated
        self._persist(updated)
        return updated

    def _transition(
        self,
        approval_id: str,
        *,
        expected_status: str,
        status: str,
        reason: str | None = None,
    ) -> ApprovalRecord:
        record = self.get(approval_id)
        if record.status != expected_status:
            raise ApprovalTransitionError(
                approval_id=approval_id,
                current_status=record.status,
                requested_status=status,
            )
        updated = replace(record, status=status, decision_reason=reason)
        self._records[approval_id] = updated
        self._persist(updated)
        return updated

    def _load(self) -> None:
        assert self.path is not None
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = self._record_from_dict(json.loads(line))
            self._records[record.approval_id] = record
            try:
                self._counter = max(self._counter, int(record.approval_id.rsplit("-", 1)[1]))
            except (IndexError, ValueError):
                continue

    def _persist(self, record: ApprovalRecord) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(self._record_to_dict(record), sort_keys=True) + "\n")

    def _record_to_dict(self, record: ApprovalRecord) -> dict[str, Any]:
        payload = asdict(record)
        if record.tool_call is not None:
            payload["tool_call"] = record.tool_call.to_dict()
        return payload

    def _record_from_dict(self, payload: dict[str, Any]) -> ApprovalRecord:
        tool_call_payload = payload.get("tool_call")
        tool_call = ToolCall(**tool_call_payload) if isinstance(tool_call_payload, dict) else None
        return ApprovalRecord(
            approval_id=str(payload["approval_id"]),
            tool_call_id=str(payload["tool_call_id"]),
            tool_name=str(payload["tool_name"]),
            reason=str(payload.get("reason", "")),
            status=str(payload.get("status", "pending")),
            decision_reason=payload.get("decision_reason"),
            tool_call=tool_call,
            session_id=payload.get("session_id"),
            thread_id=payload.get("thread_id"),
            run_id=payload.get("run_id"),
            metadata=dict(payload.get("metadata", {})),
        )
