from __future__ import annotations

from dataclasses import dataclass, replace

from coding_agent_harness.core.contracts import ToolCall


@dataclass(frozen=True)
class ApprovalRecord:
    approval_id: str
    tool_call_id: str
    tool_name: str
    reason: str
    status: str = "pending"
    decision_reason: str | None = None
    tool_call: ToolCall | None = None


class ApprovalStore:
    def __init__(self) -> None:
        self._counter = 0
        self._records: dict[str, ApprovalRecord] = {}

    def request_approval(
        self,
        *,
        tool_call_id: str,
        tool_name: str,
        reason: str,
        tool_call: ToolCall | None = None,
    ) -> ApprovalRecord:
        self._counter += 1
        record = ApprovalRecord(
            approval_id=f"approval-{self._counter:04d}",
            tool_call_id=tool_call_id,
            tool_name=tool_name,
            reason=reason,
            tool_call=tool_call,
        )
        self._records[record.approval_id] = record
        return record

    def get(self, approval_id: str) -> ApprovalRecord:
        return self._records[approval_id]

    def grant(self, approval_id: str) -> ApprovalRecord:
        return self._decide(approval_id, "approved", None)

    def deny(self, approval_id: str, *, reason: str) -> ApprovalRecord:
        return self._decide(approval_id, "denied", reason)

    def _decide(self, approval_id: str, status: str, reason: str | None) -> ApprovalRecord:
        record = self.get(approval_id)
        updated = replace(record, status=status, decision_reason=reason)
        self._records[approval_id] = updated
        return updated
