from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from coding_agent_harness.agent.profile import AgentProfile
from coding_agent_harness.core.contracts import PolicyDecision, ResolvedToolCall
from coding_agent_harness.tools.registry import ToolRegistry


@dataclass(frozen=True)
class VisibleToolMenu:
    visible_tools: list[dict[str, Any]]
    hidden_tool_names: list[str]
    tool_schema_hash: str
    metadata: dict[str, Any] = field(default_factory=dict)


class VisibilityPolicy:
    def compute_visible_menu(
        self,
        *,
        registry: ToolRegistry,
        profile: AgentProfile,
        goal_mode_enabled: bool = False,
        enabled_tool_names: set[str] | None = None,
    ) -> VisibleToolMenu:
        enabled_tool_names = enabled_tool_names or set()
        visible_tools = []
        hidden_tool_names = []
        for tool in registry.list_all():
            kind_visible = tool.kind.value in profile.default_tool_kinds
            explicitly_enabled = tool.name in enabled_tool_names
            goal_visible = tool.kind.value != "goal" or goal_mode_enabled
            if (kind_visible or explicitly_enabled) and goal_visible:
                visible_tools.append(tool.to_schema_view())
            else:
                hidden_tool_names.append(tool.name)
        payload = {"visible_tools": visible_tools, "hidden_tool_names": hidden_tool_names}
        return VisibleToolMenu(
            visible_tools=visible_tools,
            hidden_tool_names=hidden_tool_names,
            tool_schema_hash=hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest(),
            metadata={"profile_id": profile.profile_id, "goal_mode_enabled": goal_mode_enabled},
        )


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
