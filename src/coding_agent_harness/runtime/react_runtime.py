from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from coding_agent_harness.capabilities.registry import ToolRegistry, built_in_tools
from coding_agent_harness.context.ledger import ContextLedger
from coding_agent_harness.core.contracts import ApprovedToolCall, Observation, PolicyDecision
from coding_agent_harness.decision.parser import DecisionParser
from coding_agent_harness.events.store import EventEnvelope, JsonlEventStore
from coding_agent_harness.execution.dispatcher import ExecutionDispatcher
from coding_agent_harness.execution.handlers import WorkspaceHandlers
from coding_agent_harness.governance.policy import ExecutionPolicy
from coding_agent_harness.model.mock_provider import MockModelProvider
from coding_agent_harness.tool_result.processor import ToolResultProcessor


@dataclass(frozen=True)
class RunResult:
    status: str
    final_message: str | None = None
    observations: list[Observation] = field(default_factory=list)
    events: list[EventEnvelope] = field(default_factory=list)


class ReActRuntime:
    def __init__(
        self,
        *,
        workspace_root: str | Path,
        model: MockModelProvider,
        registry: ToolRegistry,
        visible_tool_names: set[str],
        max_turns: int = 10,
    ) -> None:
        self.workspace_root = Path(workspace_root)
        self.model = model
        self.registry = registry
        self.visible_tool_names = visible_tool_names
        self.max_turns = max_turns
        self.parser = DecisionParser()
        self.policy = ExecutionPolicy(visible_tool_names=visible_tool_names)
        self.dispatcher = ExecutionDispatcher(WorkspaceHandlers(self.workspace_root))
        self.processor = ToolResultProcessor()
        self.ledger = ContextLedger(thread_id="test-thread")
        self.events = JsonlEventStore(self.workspace_root / ".coding-agent" / "events.jsonl")

    @classmethod
    def for_test(
        cls,
        *,
        workspace_root: str | Path,
        model_script: list[dict[str, Any]],
        visible_tool_names: set[str] | None = None,
    ) -> "ReActRuntime":
        registry = ToolRegistry()
        for tool in built_in_tools():
            registry.register(tool)
        return cls(
            workspace_root=workspace_root,
            model=MockModelProvider(model_script),
            registry=registry,
            visible_tool_names=visible_tool_names or {tool.name for tool in registry.list_all()},
        )

    def run_user_message(self, content: str) -> RunResult:
        observations: list[Observation] = []
        final_message: str | None = None
        status = "failed"
        self.ledger.append(source="user", block_type="message", content=content)
        self._event("UserMessageSubmitted", {"content_preview": content[:80]})

        for turn_index in range(1, self.max_turns + 1):
            response = self.model.complete({"request_id": f"model-request-{turn_index:04d}"})
            self._event("ModelResponseReceived", {"response_id": response.response_id})
            tool_call = self.parser.parse(response.content)
            self._event("ToolCallProposed", {"tool_name": tool_call.tool_name})
            resolved = self.registry.resolve(tool_call)
            decision = self.policy.evaluate(resolved)

            if decision.decision == "denied":
                self._event("PolicyDenied", {"tool_name": tool_call.tool_name, "reason": decision.reason})
                status = "blocked"
                break

            if decision.decision == "approval_required":
                self._event("ApprovalRequired", {"tool_name": tool_call.tool_name, "reason": decision.reason})
                status = "blocked"
                break

            approved = ApprovedToolCall(tool_call=tool_call, tool=resolved.tool, policy_decision=decision)
            if tool_call.tool_name == "finish":
                final_message = str(tool_call.args.get("message", ""))
                self._event("RunFinished", {"message": final_message})
                status = "finished"
                break

            self._event("ToolExecutionStarted", {"tool_name": tool_call.tool_name})
            raw = self.dispatcher.execute(approved)
            observation = self.processor.process(raw)
            observations.append(observation)
            self.ledger.append(source="tool_result", block_type="observation", content=observation.content)
            self._event("ObservationCreated", {"tool_name": observation.tool_name, "ok": observation.ok})
        else:
            status = "budget_exceeded"

        return RunResult(status=status, final_message=final_message, observations=observations, events=list(self.events.replay()))

    def _event(self, event_type: str, payload: dict[str, Any]) -> EventEnvelope:
        return self.events.append(event_type=event_type, thread_id="test-thread", payload=payload, producer="runtime")
