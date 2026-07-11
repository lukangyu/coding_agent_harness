from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from collections.abc import Callable
from typing import Any

from coding_agent_harness.agent.profile import AgentProfile
from coding_agent_harness.core.contracts import Observation, PolicyDecision, ResolvedToolCall
from coding_agent_harness.governance.command_risk import (
    CommandRiskClassifier,
    CommandRiskStrategy,
)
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


@dataclass(frozen=True)
class HookContext:
    hook_point: str
    resolved: ResolvedToolCall
    decision_so_far: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class HookResult:
    hook_id: str
    result: str
    reason: str = ""
    warnings: list[str] = field(default_factory=list)
    annotations: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "hook_id": self.hook_id,
            "result": self.result,
            "reason": self.reason,
            "warnings": self.warnings,
            "annotations": self.annotations,
        }


class HookChain:
    def __init__(
        self,
        hooks: list[Callable[[HookContext], HookResult | None]] | None = None,
        *,
        hook_set_hash: str = "",
        hook_ids: tuple[str, ...] = (),
    ) -> None:
        self.hooks = hooks or []
        self.hook_set_hash = hook_set_hash
        self.hook_ids = hook_ids

    def run(self, context: HookContext) -> list[HookResult]:
        results: list[HookResult] = []
        for index, hook in enumerate(self.hooks):
            try:
                result = hook(context)
                if result is not None:
                    results.append(result)
            except Exception as exc:
                results.append(HookResult(hook_id=f"hook-{index}", result="error", reason=str(exc)))
        return results


class ExecutionPolicy:
    def __init__(
        self,
        visible_tool_names: set[str],
        policy_version: str = "1",
        hook_chain: HookChain | None = None,
        command_risk_classifier: CommandRiskStrategy | None = None,
    ) -> None:
        self.visible_tool_names = visible_tool_names
        self.policy_version = policy_version
        self.hook_chain = hook_chain or HookChain()
        self.command_risk_classifier = command_risk_classifier or CommandRiskClassifier()

    def evaluate(self, resolved: ResolvedToolCall) -> PolicyDecision:
        tool = resolved.tool
        call = resolved.tool_call
        if tool.name not in self.visible_tool_names:
            return self._decision(call.tool_call_id, "denied", f"tool {tool.name} is not visible in this turn")

        if tool.name == "run_command":
            purpose = call.args.get("purpose")
            assessment = self.command_risk_classifier.classify(
                str(call.args.get("cmd", "")),
                purpose=purpose if isinstance(purpose, str) else None,
            )
            if assessment.decision == "approval_required":
                return self._decision(
                    call.tool_call_id,
                    "approval_required",
                    f"command_risk:{assessment.reason_code}",
                )

        if tool.risk.requires_approval_by_default:
            return self._decision(call.tool_call_id, "approval_required", "tool requires approval by default")

        hook_results = self.hook_chain.run(HookContext(hook_point="before_tool_call", resolved=resolved, decision_so_far="approved"))
        for hook_result in hook_results:
            if hook_result.result == "deny":
                return self._decision(
                    call.tool_call_id,
                    "denied",
                    hook_result.reason,
                    hook_results=[result.to_dict() for result in hook_results],
                )
            if hook_result.result == "require_approval":
                return self._decision(
                    call.tool_call_id,
                    "approval_required",
                    hook_result.reason,
                    hook_results=[result.to_dict() for result in hook_results],
                )
            if hook_result.result == "error" and (tool.risk.shell_access or tool.risk.risk_level in {"high", "critical"}):
                return self._decision(
                    call.tool_call_id,
                    "denied",
                    f"hook failed closed: {hook_result.reason}",
                    hook_results=[result.to_dict() for result in hook_results],
                )

        return self._decision(
            call.tool_call_id,
            "approved",
            "approved by policy",
            hook_results=[result.to_dict() for result in hook_results],
        )

    def run_post_tool_hooks(self, resolved: ResolvedToolCall, decision: PolicyDecision, observation: Observation) -> list[dict[str, Any]]:
        if not self.hook_chain.hooks:
            return []
        hook_results = self.hook_chain.run(
            HookContext(
                hook_point="after_tool_call",
                resolved=resolved,
                decision_so_far=decision.decision,
                metadata={"observation": observation},
            )
        )
        return [result.to_dict() for result in hook_results]

    def _decision(
        self,
        tool_call_id: str,
        decision: str,
        reason: str,
        hook_results: list[dict[str, Any]] | None = None,
    ) -> PolicyDecision:
        return PolicyDecision(
            decision_id=f"policy-{tool_call_id}",
            tool_call_id=tool_call_id,
            decision=decision,
            reason=reason,
            policy_version=self.policy_version,
            hook_results=hook_results or [],
        )
