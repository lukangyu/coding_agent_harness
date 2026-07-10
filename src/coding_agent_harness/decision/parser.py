from __future__ import annotations

from typing import Any

from coding_agent_harness.core.contracts import ToolCall


class InvalidDecision(ValueError):
    pass


class DecisionParser:
    def parse(self, payload: dict[str, Any]) -> ToolCall:
        decision = payload.get("decision")
        if not isinstance(decision, dict):
            raise InvalidDecision("decision must be an object")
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
