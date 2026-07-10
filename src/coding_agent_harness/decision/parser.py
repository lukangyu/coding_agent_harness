from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from coding_agent_harness.core.contracts import ToolCall


class InvalidDecision(ValueError):
    pass


@dataclass(frozen=True)
class DecisionParseResult:
    tool_call: ToolCall
    repaired: bool = False
    repair_reason: str | None = None


class DecisionParser:
    def parse(self, payload: dict[str, Any]) -> ToolCall:
        return self.parse_result(payload).tool_call

    def parse_result(self, payload: dict[str, Any]) -> DecisionParseResult:
        decision, repaired, repair_reason = self._normalize_decision(payload)
        tool_call = self._parse_decision(decision)
        return DecisionParseResult(tool_call=tool_call, repaired=repaired, repair_reason=repair_reason)

    def _normalize_decision(self, payload: dict[str, Any]) -> tuple[dict[str, Any], bool, str | None]:
        decision = payload.get("decision")
        if decision is None and "tool_name" in payload:
            return payload, True, "wrapped_top_level_tool_call"
        if not isinstance(decision, dict):
            raise InvalidDecision("decision must be an object")
        return decision, False, None

    def _parse_decision(self, decision: dict[str, Any]) -> ToolCall:
        tool_name = decision.get("tool_name")
        if not isinstance(tool_name, str) or not tool_name:
            raise InvalidDecision("decision.tool_name is required")
        args = decision.get("args", {})
        if not isinstance(args, dict):
            raise InvalidDecision("decision.args must be an object")
        return ToolCall(
            tool_call_id=str(decision.get("tool_call_id", "tool-call-0001")),
            tool_name=tool_name,
            args=args,
            message=decision.get("message"),
        )
