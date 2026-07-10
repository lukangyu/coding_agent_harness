from __future__ import annotations

from coding_agent_harness.core.contracts import PolicyDecision, ResolvedToolCall


class ExecutionPolicy:
    def __init__(self, visible_tool_names: set[str], policy_version: str = "1") -> None:
        self.visible_tool_names = visible_tool_names
        self.policy_version = policy_version

    def evaluate(self, resolved: ResolvedToolCall) -> PolicyDecision:
        tool = resolved.tool
        call = resolved.tool_call
        if tool.name not in self.visible_tool_names:
            return self._decision(call.tool_call_id, "denied", f"tool {tool.name} is not visible in this turn")

        if tool.name == "run_command" and self._is_dangerous_command(str(call.args.get("cmd", ""))):
            return self._decision(call.tool_call_id, "approval_required", "dangerous command requires approval")

        if tool.risk.requires_approval_by_default:
            return self._decision(call.tool_call_id, "approval_required", "tool requires approval by default")

        return self._decision(call.tool_call_id, "approved", "approved by policy")

    def _decision(self, tool_call_id: str, decision: str, reason: str) -> PolicyDecision:
        return PolicyDecision(
            decision_id=f"policy-{tool_call_id}",
            tool_call_id=tool_call_id,
            decision=decision,
            reason=reason,
            policy_version=self.policy_version,
        )

    def _is_dangerous_command(self, cmd: str) -> bool:
        normalized = " ".join(cmd.strip().lower().split())
        dangerous_fragments = (
            "rm -rf /",
            "rm -rf /*",
            "mkfs",
            "shutdown",
            "reboot",
            ":(){",
            "dd if=",
        )
        return any(fragment in normalized for fragment in dangerous_fragments)
