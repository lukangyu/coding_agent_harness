from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from coding_agent_harness.artifact.store import FileArtifactStore
from coding_agent_harness.tools.registry import ToolRegistry, built_in_tools
from coding_agent_harness.context.ledger import ContextLedger
from coding_agent_harness.core.contracts import ApprovedToolCall, Observation, PolicyDecision, ToolCall
from coding_agent_harness.decision.parser import DecisionParser
from coding_agent_harness.events.store import EventEnvelope, JsonlEventStore
from coding_agent_harness.execution.dispatcher import ExecutionDispatcher
from coding_agent_harness.execution.handlers import ThreadHandlers, WorkspaceHandlers
from coding_agent_harness.goal.governor import GoalGovernor, GoalSpec
from coding_agent_harness.governance.approval import ApprovalRecord, ApprovalStore
from coding_agent_harness.governance.policy import ExecutionPolicy
from coding_agent_harness.ids import DeterministicIdProvider
from coding_agent_harness.ingress.requests import ApprovalSubmitted
from coding_agent_harness.model.mock_provider import MockModelProvider
from coding_agent_harness.telemetry.store import JsonlTelemetryStore, TelemetrySpan
from coding_agent_harness.thread.store import ThreadStore
from coding_agent_harness.tool_result.processor import ToolResultProcessor


@dataclass(frozen=True)
class RunResult:
    status: str
    final_message: str | None = None
    approval_id: str | None = None
    observations: list[Observation] = field(default_factory=list)
    events: list[EventEnvelope] = field(default_factory=list)


@dataclass(frozen=True)
class ToolExecutionResult:
    status: str
    observation: Observation | None = None
    final_message: str | None = None
    approval: ApprovalRecord | None = None


class ToolExecutionCoordinator:
    def __init__(
        self,
        *,
        registry: ToolRegistry,
        policy: ExecutionPolicy,
        dispatcher: ExecutionDispatcher,
        processor: ToolResultProcessor,
        event_store: JsonlEventStore,
        thread_id: str,
        approval_store: ApprovalStore | None = None,
        telemetry_store: JsonlTelemetryStore | None = None,
    ) -> None:
        self.registry = registry
        self.policy = policy
        self.dispatcher = dispatcher
        self.processor = processor
        self.event_store = event_store
        self.thread_id = thread_id
        self.approval_store = approval_store or ApprovalStore()
        self.telemetry_store = telemetry_store

    def run(self, tool_call: ToolCall) -> ToolExecutionResult:
        try:
            resolved = self.registry.resolve(tool_call)
        except KeyError:
            message = f"unknown tool: {tool_call.tool_name}"
            observation = Observation(tool_name=tool_call.tool_name, content=message, ok=False)
            self._event("ToolResolutionFailed", {"tool_name": tool_call.tool_name, "reason": message})
            self._span(tool_call, "tool.resolve", 1)
            return ToolExecutionResult(status="resolution_failed", observation=observation)
        self._event("ToolCallResolved", {"tool_name": tool_call.tool_name})
        self._span(tool_call, "tool.resolve", 1)

        validation_error = self._validate_args(tool_call.args, resolved.tool.input_schema)
        if validation_error is not None:
            observation = Observation(tool_name=tool_call.tool_name, content=validation_error, ok=False)
            self._event("ToolValidationFailed", {"tool_name": tool_call.tool_name, "reason": validation_error})
            return ToolExecutionResult(status="validation_failed", observation=observation)

        decision = self.policy.evaluate(resolved)
        self._event("PolicyEvaluated", {"tool_name": tool_call.tool_name, "decision": decision.decision})
        self._span(tool_call, "tool.governance", 2)

        if decision.decision == "denied":
            self._event("PolicyDenied", {"tool_name": tool_call.tool_name, "reason": decision.reason})
            return ToolExecutionResult(status="denied")

        if decision.decision == "approval_required":
            approval = self.approval_store.request_approval(
                tool_call_id=tool_call.tool_call_id,
                tool_name=tool_call.tool_name,
                reason=decision.reason,
                tool_call=tool_call,
            )
            self._event(
                "ApprovalRequired",
                {
                    "approval_id": approval.approval_id,
                    "tool_call_id": approval.tool_call_id,
                    "tool_name": tool_call.tool_name,
                    "reason": decision.reason,
                },
            )
            return ToolExecutionResult(status="approval_required", approval=approval)

        approved = ApprovedToolCall(tool_call=tool_call, tool=resolved.tool, policy_decision=decision)
        return self._execute_approved(approved)

    def resume_approval(self, approval_id: str, *, run_id: str | None = None) -> ToolExecutionResult:
        approval = self.approval_store.get(approval_id)
        if approval.status != "approved":
            observation = Observation(
                tool_name=approval.tool_name,
                content=f"approval {approval_id} is {approval.status}, not approved",
                ok=False,
            )
            return ToolExecutionResult(status="approval_not_granted", observation=observation)
        if approval.tool_call is None:
            observation = Observation(
                tool_name=approval.tool_name,
                content=f"approval {approval_id} has no stored tool call",
                ok=False,
            )
            return ToolExecutionResult(status="approval_missing_tool_call", observation=observation)

        tool_call = approval.tool_call
        if run_id is not None:
            tool_call = replace(tool_call, run_id=run_id)
        resolved = self.registry.resolve(tool_call)
        decision = PolicyDecision(
            decision_id=f"approval-{approval.approval_id}",
            tool_call_id=tool_call.tool_call_id,
            decision="approved",
            reason="approved by user",
            approval_id=approval.approval_id,
        )
        self._event(
            "ApprovalGranted",
            {
                "approval_id": approval.approval_id,
                "tool_call_id": approval.tool_call_id,
                "tool_name": approval.tool_name,
                "run_id": run_id,
                "resume_run_id": run_id,
            },
        )
        return self._execute_approved(ApprovedToolCall(tool_call=tool_call, tool=resolved.tool, policy_decision=decision))

    def _execute_approved(self, approved: ApprovedToolCall) -> ToolExecutionResult:
        tool_call = approved.tool_call
        self._event("ToolExecutionStarted", {"tool_name": tool_call.tool_name})
        raw = self.dispatcher.execute(approved)
        self._event("RawToolResultReceived", {"tool_name": tool_call.tool_name, "ok": raw.ok})
        self._span(tool_call, "tool.execution", 3)
        observation = self.processor.process(raw)
        self._event("ObservationCreated", {"tool_name": observation.tool_name, "ok": observation.ok})
        self._span(tool_call, "tool.result_processing", 4)

        if tool_call.tool_name == "finish":
            return ToolExecutionResult(status="finished", observation=observation, final_message=observation.content)
        return ToolExecutionResult(status="executed", observation=observation)

    def _event(self, event_type: str, payload: dict[str, Any]) -> EventEnvelope:
        return self.event_store.append(event_type=event_type, thread_id=self.thread_id, payload=payload, producer="runtime")

    def _span(self, tool_call: ToolCall, name: str, sequence: int) -> None:
        if self.telemetry_store is None:
            return
        self.telemetry_store.append(
            TelemetrySpan(
                trace_id=f"trace-{tool_call.tool_call_id}",
                span_id=f"{tool_call.tool_call_id}-span-{sequence:04d}",
                name=name,
                latency_ms=0,
            )
        )

    def _validate_args(self, args: dict[str, Any], input_schema: dict[str, Any]) -> str | None:
        for field_name in input_schema.get("required", []):
            if field_name not in args:
                return f"missing required tool argument: {field_name}"
        properties = input_schema.get("properties", {})
        for field_name, schema in properties.items():
            if field_name not in args:
                continue
            expected_type = schema.get("type")
            if expected_type == "string" and not isinstance(args[field_name], str):
                return f"tool argument {field_name} must be string"
        return None


class ReActRuntime:
    def __init__(
        self,
        *,
        workspace_root: str | Path,
        model: MockModelProvider,
        registry: ToolRegistry,
        visible_tool_names: set[str],
        max_turns: int = 10,
        approval_store: ApprovalStore | None = None,
    ) -> None:
        self.workspace_root = Path(workspace_root)
        self.model = model
        self.registry = registry
        self.visible_tool_names = visible_tool_names
        self.max_turns = max_turns
        self.parser = DecisionParser()
        self.goal_governor = GoalGovernor()
        self.policy = ExecutionPolicy(visible_tool_names=visible_tool_names)
        self.ids = DeterministicIdProvider(prefix="runtime")
        self.thread_store = ThreadStore(self.ids)
        self.primary_thread = self.thread_store.create_thread(session_id="runtime-session", profile_id="coding", title="Main")
        self.thread_id = self.primary_thread.thread_id
        self.dispatcher = ExecutionDispatcher(
            WorkspaceHandlers(self.workspace_root),
            thread_handlers=ThreadHandlers(thread_store=self.thread_store, ids=self.ids, current_thread_id=self.thread_id),
        )
        self.processor = ToolResultProcessor(artifact_store=FileArtifactStore(self.workspace_root / ".coding-agent" / "artifacts"))
        self.ledger = ContextLedger(thread_id=self.thread_id)
        self.events = JsonlEventStore(self.workspace_root / ".coding-agent" / "events.jsonl")
        self.telemetry = JsonlTelemetryStore(self.workspace_root / ".coding-agent" / "telemetry.jsonl")
        self.tool_execution = ToolExecutionCoordinator(
            registry=self.registry,
            policy=self.policy,
            dispatcher=self.dispatcher,
            processor=self.processor,
            event_store=self.events,
            telemetry_store=self.telemetry,
            thread_id=self.thread_id,
            approval_store=approval_store,
        )

    @classmethod
    def for_test(
        cls,
        *,
        workspace_root: str | Path,
        model_script: list[dict[str, Any]],
        visible_tool_names: set[str] | None = None,
        approval_store: ApprovalStore | None = None,
    ) -> "ReActRuntime":
        registry = ToolRegistry()
        for tool in built_in_tools():
            registry.register(tool)
        return cls(
            workspace_root=workspace_root,
            model=MockModelProvider(model_script),
            registry=registry,
            visible_tool_names=visible_tool_names or {tool.name for tool in registry.list_all()},
            approval_store=approval_store,
        )

    def run_user_message(self, content: str) -> RunResult:
        return self._run_message(content, goal_spec=None)

    def run_goal_message(self, content: str, *, goal_spec: GoalSpec) -> RunResult:
        return self._run_message(content, goal_spec=goal_spec)

    def submit_approval(self, submission: ApprovalSubmitted) -> RunResult:
        if submission.thread_id is not None and submission.thread_id != self.thread_id:
            self._event(
                "ApprovalRejected",
                {
                    "approval_id": submission.approval_id,
                    "reason": "approval thread does not match active runtime thread",
                },
            )
            return RunResult(status="blocked", events=list(self.events.replay()))

        self._event(
            "ApprovalSubmitted",
            {
                "request_id": submission.request_id,
                "approval_id": submission.approval_id,
                "decision": submission.decision,
                "message_preview": (submission.message or "")[:80],
            },
        )
        try:
            self.tool_execution.approval_store.get(submission.approval_id)
        except KeyError:
            self._event(
                "ApprovalRejected",
                {
                    "approval_id": submission.approval_id,
                    "reason": "unknown approval id",
                },
            )
            return RunResult(status="blocked", events=list(self.events.replay()))

        if submission.decision != "approved":
            self.tool_execution.approval_store.deny(submission.approval_id, reason=submission.message or submission.decision)
            self._event(
                "ApprovalDenied",
                {
                    "approval_id": submission.approval_id,
                    "decision": submission.decision,
                    "message_preview": (submission.message or "")[:80],
                },
            )
            return RunResult(status="blocked", events=list(self.events.replay()))

        self.tool_execution.approval_store.grant(submission.approval_id)
        run_id = self.ids.new_id("run")
        self._event(
            "ThreadResumed",
            {
                "resume_reason": "approval_granted",
                "approval_id": submission.approval_id,
                "resume_run_id": run_id,
            },
        )
        self._event(
            "RunStarted",
            {
                "run_id": run_id,
                "resume_reason": "approval_granted",
                "approval_id": submission.approval_id,
            },
        )
        tool_result = self.tool_execution.resume_approval(submission.approval_id, run_id=run_id)
        observations = [tool_result.observation] if tool_result.observation is not None else []
        if tool_result.observation is not None:
            self.ledger.append(source="tool_result", block_type="observation", content=tool_result.observation.content)
        status = "finished" if tool_result.status == "finished" else "resumed"
        return RunResult(status=status, final_message=tool_result.final_message, observations=observations, events=list(self.events.replay()))

    def _run_message(self, content: str, *, goal_spec: GoalSpec | None) -> RunResult:
        observations: list[Observation] = []
        final_message: str | None = None
        status = "failed"
        self.ledger.append(source="user", block_type="message", content=content)
        self._event("UserMessageSubmitted", {"content_preview": content[:80]})
        if goal_spec is not None:
            self.ledger.append(
                source="goal",
                block_type="goal_spec",
                content=goal_spec.objective,
                metadata={"goal_id": goal_spec.goal_id, "success_criteria": goal_spec.success_criteria},
            )
            self._event(
                "GoalSubmitted",
                {
                    "goal_id": goal_spec.goal_id,
                    "objective": goal_spec.objective,
                    "success_criteria": goal_spec.success_criteria,
                },
            )

        for turn_index in range(1, self.max_turns + 1):
            response = self.model.complete({"request_id": f"model-request-{turn_index:04d}"})
            self._event("ModelResponseReceived", {"response_id": response.response_id})
            tool_call = self.parser.parse(response.content)
            self._event("ToolCallProposed", {"tool_name": tool_call.tool_name})
            tool_result = self.tool_execution.run(tool_call)

            if tool_result.status in {"denied", "approval_required"}:
                status = "blocked"
                approval_id = tool_result.approval.approval_id if tool_result.approval is not None else None
                return RunResult(
                    status=status,
                    final_message=final_message,
                    approval_id=approval_id,
                    observations=observations,
                    events=list(self.events.replay()),
                )

            if tool_result.status == "finished":
                if goal_spec is not None:
                    self._event("GoalEvaluationRequested", {"goal_id": goal_spec.goal_id, "final_message": tool_result.final_message})
                    decision = self.goal_governor.evaluate_finish(goal_spec=goal_spec, final_message=tool_result.final_message or "")
                    if decision.status == "satisfied":
                        self._event("GoalSatisfied", {"goal_id": goal_spec.goal_id})
                    else:
                        self._event("GoalNotSatisfied", {"goal_id": goal_spec.goal_id, "feedback": decision.feedback})
                        self.ledger.append(
                            source="goal",
                            block_type="goal_feedback",
                            content=decision.feedback,
                            metadata={"goal_id": goal_spec.goal_id},
                        )
                        continue
                final_message = tool_result.final_message
                self._event("RunFinished", {"message": final_message})
                status = "finished"
                break

            if tool_result.observation is not None:
                observations.append(tool_result.observation)
                self.ledger.append(source="tool_result", block_type="observation", content=tool_result.observation.content)
        else:
            status = "budget_exceeded"

        return RunResult(status=status, final_message=final_message, observations=observations, events=list(self.events.replay()))

    def _event(self, event_type: str, payload: dict[str, Any]) -> EventEnvelope:
        return self.events.append(event_type=event_type, thread_id=self.thread_id, payload=payload, producer="runtime")
