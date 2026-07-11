from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable

from coding_agent_harness.agent.profile import AgentProfile, AgentProfileRegistry
from coding_agent_harness.artifact.store import FileArtifactStore
from coding_agent_harness.tools.registry import ToolRegistry, built_in_tools
from coding_agent_harness.context.compression import (
    CompressionPolicy,
    ContextCompressionError,
    ModelContextCompressor,
)
from coding_agent_harness.context.ledger import ContextBlock, ContextLedger, PinnedContextSeed
from coding_agent_harness.context.projection import ContextWindowProjection
from coding_agent_harness.core.contracts import (
    ApprovedToolCall,
    Observation,
    PolicyDecision,
    ResolvedToolCall,
    ToolCall,
    ToolKind,
)
from coding_agent_harness.decision.parser import DecisionParser, InvalidDecision
from coding_agent_harness.events.store import EventEnvelope, JsonlEventStore
from coding_agent_harness.execution.dispatcher import ExecutionDispatcher
from coding_agent_harness.execution.handlers import ThreadHandlers, WorkspaceHandlers
from coding_agent_harness.goal.governor import GoalGovernor, GoalSpec
from coding_agent_harness.governance.approval import (
    ApprovalRecord,
    ApprovalStore,
    ApprovalTransitionError,
)
from coding_agent_harness.governance.policy import ExecutionPolicy, HookChain
from coding_agent_harness.ids import DeterministicIdProvider
from coding_agent_harness.ingress.requests import ApprovalSubmitted, CancelRequested, UserInputSubmitted
from coding_agent_harness.model.mock_provider import MockModelProvider
from coding_agent_harness.model.provider import (
    ModelError,
    ModelProvider,
    ModelRequest,
    ModelStreamDelta,
    StreamingModelProvider,
)
from coding_agent_harness.model.retry import normalize_retry_summary
from coding_agent_harness.memory.store import MemoryStore
from coding_agent_harness.memory.service import MemoryService
from coding_agent_harness.prompts.registry import PromptRegistry, PromptTemplate
from coding_agent_harness.skills.manifest import SkillContext, SkillRegistry, built_in_skill_manifests
from coding_agent_harness.telemetry.store import JsonlTelemetryStore, TelemetrySpan
from coding_agent_harness.thread.store import ThreadStore
from coding_agent_harness.tool_result.processor import ToolResultProcessor
from coding_agent_harness.tool_result.redaction import redact_secret_like
from coding_agent_harness.runtime.state import RuntimeStateStore
from coding_agent_harness.runtime.worker import WorkerRuntimeCoordinator


@dataclass(frozen=True)
class RunResult:
    status: str
    final_message: str | None = None
    approval_id: str | None = None
    question_id: str | None = None
    observations: list[Observation] = field(default_factory=list)
    events: list[EventEnvelope] = field(default_factory=list)


@dataclass(frozen=True)
class RuntimeProgressUpdate:
    kind: str
    label: str
    content: str
    truncated: bool = False
    ok: bool | None = None

    def __post_init__(self) -> None:
        if self.kind not in {"tool_call", "tool_result"}:
            raise ValueError("unsupported runtime progress kind")


@dataclass(frozen=True)
class ToolExecutionResult:
    status: str
    observation: Observation | None = None
    final_message: str | None = None
    approval: ApprovalRecord | None = None
    user_input: "UserInputRecord | None" = None


@dataclass(frozen=True)
class UserInputRecord:
    question_id: str
    tool_call_id: str
    question: str
    status: str = "pending"
    answer: str | None = None
    tool_call: ToolCall | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    session_id: str | None = None
    thread_id: str | None = None
    run_id: str | None = None


class UserInputStore:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else None
        self._counter = 0
        self._records: dict[str, UserInputRecord] = {}
        if self.path is not None and self.path.exists():
            self._load()

    def request_input(self, *, tool_call: ToolCall, question: str) -> UserInputRecord:
        self._counter += 1
        record = UserInputRecord(
            question_id=f"question-{self._counter:04d}",
            tool_call_id=tool_call.tool_call_id,
            question=question,
            tool_call=tool_call,
            session_id=tool_call.session_id,
            thread_id=tool_call.thread_id,
            run_id=tool_call.run_id,
        )
        self._records[record.question_id] = record
        self._persist(record)
        return record

    def answer(self, question_id: str, answer: str) -> UserInputRecord:
        record = self.get(question_id)
        updated = replace(record, status="answered", answer=answer)
        self._records[question_id] = updated
        self._persist(updated)
        return updated

    def update_metadata(self, question_id: str, metadata: dict[str, Any]) -> UserInputRecord:
        record = self.get(question_id)
        updated = replace(record, metadata={**record.metadata, **metadata})
        self._records[question_id] = updated
        self._persist(updated)
        return updated

    def get(self, question_id: str) -> UserInputRecord:
        return self._records[question_id]

    def _load(self) -> None:
        assert self.path is not None
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = self._record_from_dict(json.loads(line))
            self._records[record.question_id] = record
            try:
                self._counter = max(self._counter, int(record.question_id.rsplit("-", 1)[1]))
            except (IndexError, ValueError):
                continue

    def _persist(self, record: UserInputRecord) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            payload = {
                "question_id": record.question_id,
                "tool_call_id": record.tool_call_id,
                "question": record.question,
                "status": record.status,
                "answer": record.answer,
                "metadata": record.metadata,
                "session_id": record.session_id,
                "thread_id": record.thread_id,
                "run_id": record.run_id,
                "tool_call": record.tool_call.to_dict() if record.tool_call is not None else None,
            }
            handle.write(json.dumps(payload, sort_keys=True) + "\n")

    def _record_from_dict(self, payload: dict[str, Any]) -> UserInputRecord:
        tool_call_payload = payload.get("tool_call")
        tool_call = ToolCall(**tool_call_payload) if isinstance(tool_call_payload, dict) else None
        return UserInputRecord(
            question_id=str(payload["question_id"]),
            tool_call_id=str(payload["tool_call_id"]),
            question=str(payload.get("question", "")),
            status=str(payload.get("status", "pending")),
            answer=payload.get("answer"),
            tool_call=tool_call,
            metadata=dict(payload.get("metadata", {})),
            session_id=payload.get("session_id"),
            thread_id=payload.get("thread_id"),
            run_id=payload.get("run_id"),
        )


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
        user_input_store: UserInputStore | None = None,
        telemetry_store: JsonlTelemetryStore | None = None,
        event_identity: Callable[[], dict[str, str | None]] | None = None,
    ) -> None:
        self.registry = registry
        self.policy = policy
        self.dispatcher = dispatcher
        self.processor = processor
        self.event_store = event_store
        self.thread_id = thread_id
        self.approval_store = approval_store or ApprovalStore()
        self.user_input_store = user_input_store or UserInputStore()
        self.telemetry_store = telemetry_store
        self.event_identity = event_identity or (lambda: {})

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
        if decision.hook_results:
            self._event(
                "PreHookEvaluated",
                self._hook_event_payload(tool_call.tool_name, decision.hook_results),
            )
        self._span(tool_call, "tool.governance", 2)

        if decision.decision == "denied":
            denied_reason = (
                "governance_hook_denied"
                if any(result.get("result") == "deny" for result in decision.hook_results)
                else decision.reason
            )
            self._event(
                "PolicyDenied",
                {"tool_name": tool_call.tool_name, "reason": denied_reason},
            )
            return ToolExecutionResult(status="denied")

        if decision.decision == "approval_required":
            approval = self.approval_store.request_approval(
                tool_call_id=tool_call.tool_call_id,
                tool_name=tool_call.tool_name,
                reason=decision.reason,
                tool_call=tool_call,
                session_id=tool_call.session_id,
                thread_id=tool_call.thread_id,
                run_id=tool_call.run_id,
            )
            self._event(
                "ApprovalRequired",
                {
                    "approval_id": approval.approval_id,
                    "tool_call_id": approval.tool_call_id,
                    "tool_name": tool_call.tool_name,
                    "reason": (
                        "governance_hook_approval_required"
                        if any(
                            result.get("result") == "require_approval"
                            for result in decision.hook_results
                        )
                        else decision.reason
                    ),
                },
            )
            return ToolExecutionResult(status="approval_required", approval=approval)

        if tool_call.tool_name == "ask_user":
            question = str(tool_call.args.get("question", "")).strip()
            if not question:
                observation = Observation(tool_name=tool_call.tool_name, content="ask_user requires a non-empty question", ok=False)
                self._event("ToolValidationFailed", {"tool_name": tool_call.tool_name, "reason": observation.content})
                return ToolExecutionResult(status="validation_failed", observation=observation)
            user_input = self.user_input_store.request_input(tool_call=tool_call, question=question)
            self._event(
                "UserInputRequired",
                {
                    "question_id": user_input.question_id,
                    "tool_call_id": user_input.tool_call_id,
                    "question_preview": question[:80],
                },
            )
            return ToolExecutionResult(status="input_required", user_input=user_input)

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
        try:
            approval = self.approval_store.consume(approval_id)
        except ApprovalTransitionError:
            current = self.approval_store.get(approval_id)
            observation = Observation(
                tool_name=current.tool_name,
                content=f"approval {approval_id} is {current.status}, not available for execution",
                ok=False,
            )
            return ToolExecutionResult(status="approval_not_granted", observation=observation)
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
        resolved = ResolvedToolCall(tool_call=tool_call, tool=approved.tool)
        post_hook_results = self.policy.run_post_tool_hooks(resolved, approved.policy_decision, observation)
        if post_hook_results:
            hook_annotations = {
                result["hook_id"]: result["annotations"]
                for result in post_hook_results
                if result.get("annotations")
            }
            metadata = {**observation.metadata, "post_hook_results": post_hook_results}
            if hook_annotations:
                metadata["hook_annotations"] = hook_annotations
            observation = replace(
                observation,
                metadata=metadata,
            )
            self._event(
                "PostHookEvaluated",
                self._hook_event_payload(tool_call.tool_name, post_hook_results),
            )

        if tool_call.tool_name == "finish":
            return ToolExecutionResult(status="finished", observation=observation, final_message=observation.content)
        return ToolExecutionResult(status="executed", observation=observation)

    def _event(self, event_type: str, payload: dict[str, Any]) -> EventEnvelope:
        return self.event_store.append(
            event_type=event_type,
            thread_id=self.thread_id,
            payload=payload,
            producer="runtime",
            **self.event_identity(),
        )

    def _hook_event_payload(
        self,
        tool_name: str,
        hook_results: list[dict[str, Any]],
    ) -> dict[str, Any]:
        return {
            "tool_name": tool_name,
            "hook_ids": [str(result.get("hook_id", "")) for result in hook_results],
            "results": [str(result.get("result", "")) for result in hook_results],
            "hook_set_hash": (
                self.policy.hook_chain.hook_set_hash
                or "programmatic-unversioned"
            ),
        }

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
            if expected_type is not None and not self._matches_schema_type(args[field_name], str(expected_type)):
                return f"tool argument {field_name} must be {expected_type}"
            allowed_values = schema.get("enum")
            if isinstance(allowed_values, list) and args[field_name] not in allowed_values:
                return f"tool argument {field_name} must be one of: {', '.join(str(value) for value in allowed_values)}"
        return None

    def _matches_schema_type(self, value: Any, expected_type: str) -> bool:
        if expected_type == "string":
            return isinstance(value, str)
        if expected_type == "array":
            return isinstance(value, list)
        if expected_type == "integer":
            return isinstance(value, int) and not isinstance(value, bool)
        if expected_type == "boolean":
            return isinstance(value, bool)
        if expected_type == "object":
            return isinstance(value, dict)
        if expected_type == "number":
            return isinstance(value, (int, float)) and not isinstance(value, bool)
        return True


class ReActRuntime:
    def __init__(
        self,
        *,
        workspace_root: str | Path,
        model: ModelProvider,
        registry: ToolRegistry,
        visible_tool_names: set[str],
        max_turns: int = 50,
        model_provider_id: str = "runtime",
        model_id: str = "runtime-default",
        context_max_tokens: int = 200_000,
        compression_policy: CompressionPolicy | None = None,
        context_compressor: ModelContextCompressor | None = None,
        agent_profile: AgentProfile | None = None,
        system_prompt: PromptTemplate | None = None,
        profile_prompt: PromptTemplate | None = None,
        skill_context: SkillContext | None = None,
        approval_store: ApprovalStore | None = None,
        user_input_store: UserInputStore | None = None,
        session_id: str = "runtime-session",
        thread_store: ThreadStore | None = None,
        thread_id: str | None = None,
        context_ledger: ContextLedger | None = None,
        state_store: RuntimeStateStore | None = None,
        worker_execution_enabled: bool = True,
        hook_chain: HookChain | None = None,
        stream_observer: Callable[[ModelStreamDelta], None] | None = None,
        progress_observer: Callable[[RuntimeProgressUpdate], None] | None = None,
    ) -> None:
        self.workspace_root = Path(workspace_root)
        self.model = model
        self.stream_observer = stream_observer
        self.progress_observer = progress_observer
        self.model_provider_id = model_provider_id
        self.model_id = model_id
        self.context_max_tokens = context_max_tokens
        self.compression_policy = compression_policy
        self.context_compressor = context_compressor
        self.agent_profile = agent_profile
        self.profile_id = agent_profile.profile_id if agent_profile is not None else "coding"
        if (system_prompt is None) != (profile_prompt is None):
            raise ValueError("system_prompt and profile_prompt must be provided together")
        if skill_context is not None and system_prompt is None:
            raise ValueError("skill_context requires system and profile prompts")
        self.system_prompt = system_prompt
        self.profile_prompt = profile_prompt
        self.skill_context = skill_context
        self.context_template_hashes: dict[str, str] = {}
        if system_prompt is not None and profile_prompt is not None:
            self.context_template_hashes = {
                "system": system_prompt.content_hash,
                "profile": profile_prompt.content_hash,
            }
            if skill_context is not None:
                self.context_template_hashes.update(
                    {
                        f"skill:{skill_id}": prompt_hash
                        for skill_id, prompt_hash in skill_context.prompt_hashes.items()
                    }
                )
        self._failed_compression_coverage: int | None = None
        self.registry = registry
        self.visible_tool_names = visible_tool_names
        self.max_turns = max_turns
        self.session_id = session_id
        self.current_run_id: str | None = None
        self.current_turn_id: str | None = None
        self._goal_mode_active = False
        self.parser = DecisionParser()
        self.goal_governor = GoalGovernor()
        self.hook_chain = hook_chain or HookChain()
        self.policy = ExecutionPolicy(
            visible_tool_names=visible_tool_names,
            hook_chain=self.hook_chain,
        )
        self.ids = DeterministicIdProvider(prefix="runtime")
        self.thread_store = thread_store or ThreadStore(self.ids)
        if thread_id is None:
            self.primary_thread = self.thread_store.create_thread(
                session_id=self.session_id,
                profile_id=self.profile_id,
                title="Main",
            )
        else:
            self.primary_thread = self.thread_store.get_thread(thread_id)
            if self.primary_thread.session_id != self.session_id:
                raise ValueError("thread session does not match runtime session")
            if self.primary_thread.profile_id != self.profile_id:
                raise ValueError("thread profile does not match runtime profile")
        self.thread_id = self.primary_thread.thread_id
        self.artifact_store = FileArtifactStore(self.workspace_root / ".coding-agent" / "artifacts")
        worker_executor = (
            WorkerRuntimeCoordinator(self._create_worker_runtime)
            if worker_execution_enabled
            else None
        )
        self.dispatcher = ExecutionDispatcher(
            WorkspaceHandlers(self.workspace_root),
            thread_handlers=ThreadHandlers(
                thread_store=self.thread_store,
                ids=self.thread_store.ids,
                current_thread_id=self.thread_id,
                worker_executor=worker_executor,
                max_worker_turns=self.max_turns,
            ),
            memory_service=MemoryService(
                store=MemoryStore(
                    self.workspace_root / ".coding-agent" / "memory.jsonl"
                ),
                session_id=self.session_id,
                thread_id=self.thread_id,
            ),
            artifact_store=self.artifact_store,
        )
        self.processor = ToolResultProcessor(artifact_store=self.artifact_store)
        self.ledger = context_ledger or ContextLedger(thread_id=self.thread_id)
        if self.ledger.thread_id != self.thread_id:
            raise ValueError("context ledger thread does not match runtime thread")
        if system_prompt is not None and profile_prompt is not None:
            pinned_seeds = [
                PinnedContextSeed(
                    source="system",
                    block_type="system_prompt",
                    content=system_prompt.content,
                    metadata={
                        "prompt_id": system_prompt.template_id,
                        "prompt_version": system_prompt.version,
                        "prompt_hash": system_prompt.content_hash,
                    },
                ),
                PinnedContextSeed(
                    source="agent",
                    block_type="profile_context",
                    content=profile_prompt.content,
                    metadata={
                        "profile_id": self.profile_id,
                        "prompt_id": profile_prompt.template_id,
                        "prompt_version": profile_prompt.version,
                        "prompt_hash": profile_prompt.content_hash,
                    },
                ),
            ]
            if skill_context is not None:
                pinned_seeds.append(
                    PinnedContextSeed(
                        source="skills",
                        block_type="skill_context",
                        content=skill_context.content,
                        metadata={
                            "skill_ids": list(skill_context.skill_ids),
                            "prompt_refs": list(skill_context.prompt_refs),
                            "prompt_hashes": dict(skill_context.prompt_hashes),
                            "skill_context_hash": skill_context.content_hash,
                        },
                    )
                )
            self.ledger.ensure_pinned_prefix(pinned_seeds)
        self.events = JsonlEventStore(self.workspace_root / ".coding-agent" / "events.jsonl")
        self.telemetry = JsonlTelemetryStore(self.workspace_root / ".coding-agent" / "telemetry.jsonl")
        self.state_store = state_store or RuntimeStateStore(
            self.workspace_root / ".coding-agent" / "runtime-state.json"
        )
        prior_events = list(self.events.replay(thread_id=self.thread_id))
        self._run_counter = sum(event.event_type == "RunStarted" for event in prior_events)
        self._model_request_counter = sum(
            event.event_type == "ModelRequestPrepared" for event in prior_events
        )
        self._compression_request_counter = sum(
            event.event_type == "ContextCompressionRequested" for event in prior_events
        )
        self._tool_call_counter = sum(
            event.event_type == "ToolCallProposed" for event in prior_events
        )
        self.tool_execution = ToolExecutionCoordinator(
            registry=self.registry,
            policy=self.policy,
            dispatcher=self.dispatcher,
            processor=self.processor,
            event_store=self.events,
            telemetry_store=self.telemetry,
            thread_id=self.thread_id,
            approval_store=approval_store,
            user_input_store=user_input_store,
            event_identity=self._event_identity,
        )

    def _create_worker_runtime(
        self,
        worker_thread_id: str,
        max_turns: int,
    ) -> "ReActRuntime":
        worker = self.thread_store.get_thread(worker_thread_id)
        profiles = AgentProfileRegistry.built_in()
        profile = profiles.get(worker.profile_id)
        skills = SkillRegistry.from_manifests(built_in_skill_manifests())
        visible_tool_names = set(profile.visible_tool_names(skills))
        visible_tool_names &= self.visible_tool_names
        visible_tool_names -= {
            tool.name
            for tool in self.registry.list_all()
            if tool.kind == ToolKind.THREAD
        }

        profile_prompt: PromptTemplate | None = None
        skill_context: SkillContext | None = None
        if self.system_prompt is not None:
            prompts = PromptRegistry().load_builtin()
            profile_prompt = prompts.get(
                profile.profile_prompt_id,
                version=profile.profile_prompt_version,
            )
            skill_context = skills.build_context(profile.default_skill_ids, prompts)
        data_dir = self.workspace_root / ".coding-agent"
        return ReActRuntime(
            workspace_root=self.workspace_root,
            model=self.model,
            registry=self.registry,
            visible_tool_names=visible_tool_names,
            max_turns=max_turns,
            model_provider_id=self.model_provider_id,
            model_id=self.model_id,
            context_max_tokens=self.context_max_tokens,
            compression_policy=self.compression_policy,
            context_compressor=self.context_compressor,
            agent_profile=profile,
            system_prompt=self.system_prompt,
            profile_prompt=profile_prompt,
            skill_context=skill_context,
            approval_store=self.tool_execution.approval_store,
            user_input_store=self.tool_execution.user_input_store,
            session_id=self.session_id,
            thread_store=self.thread_store,
            thread_id=worker_thread_id,
            context_ledger=ContextLedger(
                worker_thread_id,
                data_dir / "context" / f"{worker_thread_id}.jsonl",
            ),
            state_store=RuntimeStateStore(
                data_dir / "runtime-state" / f"{worker_thread_id}.json",
            ),
            worker_execution_enabled=False,
            hook_chain=self.hook_chain,
        )

    @classmethod
    def default_registry(cls) -> ToolRegistry:
        registry = ToolRegistry()
        for tool in built_in_tools():
            registry.register(tool)
        return registry

    @classmethod
    def for_test(
        cls,
        *,
        workspace_root: str | Path,
        model_script: list[dict[str, Any]],
        visible_tool_names: set[str] | None = None,
        max_turns: int = 50,
        model_provider_id: str = "runtime",
        model_id: str = "runtime-default",
        context_max_tokens: int = 200_000,
        compression_policy: CompressionPolicy | None = None,
        context_compressor: ModelContextCompressor | None = None,
        agent_profile: AgentProfile | None = None,
        system_prompt: PromptTemplate | None = None,
        profile_prompt: PromptTemplate | None = None,
        skill_context: SkillContext | None = None,
        approval_store: ApprovalStore | None = None,
        user_input_store: UserInputStore | None = None,
        progress_observer: Callable[[RuntimeProgressUpdate], None] | None = None,
    ) -> "ReActRuntime":
        registry = cls.default_registry()
        model = MockModelProvider(model_script)
        return cls(
            workspace_root=workspace_root,
            model=model,
            registry=registry,
            visible_tool_names=visible_tool_names or {tool.name for tool in registry.list_all()},
            max_turns=max_turns,
            model_provider_id=model_provider_id,
            model_id=model_id,
            context_max_tokens=context_max_tokens,
            compression_policy=compression_policy,
            context_compressor=context_compressor,
            agent_profile=agent_profile,
            system_prompt=system_prompt,
            profile_prompt=profile_prompt,
            skill_context=skill_context,
            approval_store=approval_store,
            user_input_store=user_input_store,
            progress_observer=progress_observer,
        )

    def run_user_message(self, content: str) -> RunResult:
        return self._run_message(content, goal_spec=None)

    def run_goal_message(self, content: str, *, goal_spec: GoalSpec) -> RunResult:
        return self._run_message(content, goal_spec=goal_spec)

    def submit_cancel(self, submission: CancelRequested) -> RunResult:
        if submission.thread_id is not None and submission.thread_id != self.thread_id:
            self._event(
                "CancelRejected",
                {
                    "request_id": submission.request_id,
                    "reason": "cancel thread does not match active runtime thread",
                },
            )
            return self._finish_result(RunResult(status="blocked", events=self._thread_events()))

        reason_preview = (submission.reason or "")[:80]
        self._event(
            "CancelRequested",
            {
                "request_id": submission.request_id,
                "reason_preview": reason_preview,
            },
        )
        self._event(
            "RunCancelled",
            {
                "request_id": submission.request_id,
                "reason_preview": reason_preview,
            },
        )
        return self._finish_result(RunResult(status="cancelled", events=self._thread_events()))

    def submit_approval(self, submission: ApprovalSubmitted) -> RunResult:
        if submission.thread_id is not None and submission.thread_id != self.thread_id:
            self._event(
                "ApprovalRejected",
                {
                    "approval_id": submission.approval_id,
                    "reason": "approval thread does not match active runtime thread",
                },
            )
            return self._finish_result(RunResult(status="blocked", events=self._thread_events()))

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
            approval_record = self.tool_execution.approval_store.get(submission.approval_id)
        except KeyError:
            self._event(
                "ApprovalRejected",
                {
                    "approval_id": submission.approval_id,
                    "reason": "unknown approval id",
                },
            )
            return self._finish_result(RunResult(status="blocked", events=self._thread_events()))
        if (
            approval_record.thread_id is not None
            and approval_record.thread_id != self.thread_id
        ) or (
            approval_record.session_id is not None
            and approval_record.session_id != self.session_id
        ):
            self._event(
                "ApprovalRejected",
                {
                    "approval_id": submission.approval_id,
                    "reason": "approval record target does not match active runtime",
                },
            )
            return self._finish_result(RunResult(status="blocked", events=self._thread_events()))

        if approval_record.status not in {"pending", "approved"}:
            self._event(
                "ApprovalRejected",
                {
                    "approval_id": submission.approval_id,
                    "current_status": approval_record.status,
                    "reason": "approval_not_pending",
                },
            )
            return self._finish_result(RunResult(status="blocked", events=self._thread_events()))

        if approval_record.tool_call is None:
            self._event(
                "ApprovalRejected",
                {
                    "approval_id": submission.approval_id,
                    "reason": "approval_missing_tool_call",
                },
            )
            return self._finish_result(RunResult(status="blocked", events=self._thread_events()))

        if submission.decision != "approved" and approval_record.status != "pending":
            self._event(
                "ApprovalRejected",
                {
                    "approval_id": submission.approval_id,
                    "current_status": approval_record.status,
                    "reason": "approval_already_granted",
                },
            )
            return self._finish_result(RunResult(status="blocked", events=self._thread_events()))

        resume_reason = (
            "approval_granted" if submission.decision == "approved" else "approval_denied"
        )
        run_id = self._allocate_run()
        self._event(
            "ThreadResumed",
            {
                "resume_reason": resume_reason,
                "approval_id": submission.approval_id,
                "resume_run_id": run_id,
            },
        )
        self._emit_run_started(
            resume_reason=resume_reason,
            correlation={"approval_id": submission.approval_id},
        )
        resumed_tool_call = replace(approval_record.tool_call, run_id=run_id)

        if submission.decision != "approved":
            self.tool_execution.approval_store.deny(
                submission.approval_id,
                reason=submission.message or submission.decision,
            )
            self._event(
                "ApprovalDenied",
                {
                    "approval_id": submission.approval_id,
                    "decision": submission.decision,
                    "message_preview": (submission.message or "")[:80],
                },
            )
            observation = Observation(
                tool_name=approval_record.tool_name,
                content="Tool execution denied by user.",
                ok=False,
                metadata={
                    "classification": "approval_denied",
                    "approval_id": submission.approval_id,
                },
            )
            self._append_tool_exchange(resumed_tool_call, observation)
            self._emit_tool_result_progress(observation)
            return self._run_loop(
                goal_spec=self._goal_spec_from_metadata(approval_record.metadata),
                observations=[observation],
            )

        if approval_record.status == "pending":
            self.tool_execution.approval_store.grant(submission.approval_id)
        tool_result = self.tool_execution.resume_approval(submission.approval_id, run_id=run_id)
        if tool_result.observation is None:
            return self._finish_result(RunResult(status="blocked", events=self._thread_events()))
        self._append_tool_exchange(resumed_tool_call, tool_result.observation)
        self._emit_tool_result_progress(tool_result.observation)
        return self._run_loop(
            goal_spec=self._goal_spec_from_metadata(approval_record.metadata),
            observations=[tool_result.observation],
        )

    def submit_user_input(self, submission: UserInputSubmitted) -> RunResult:
        if submission.thread_id is not None and submission.thread_id != self.thread_id:
            self._event(
                "UserInputRejected",
                {
                    "question_id": submission.question_id,
                    "reason": "input thread does not match active runtime thread",
                },
            )
            return self._finish_result(RunResult(status="blocked", events=self._thread_events()))

        try:
            pending_record = self.tool_execution.user_input_store.get(submission.question_id)
        except KeyError:
            self._event(
                "UserInputRejected",
                {
                    "question_id": submission.question_id,
                    "reason": "unknown question id",
                },
            )
            return self._finish_result(RunResult(status="blocked", events=self._thread_events()))
        if (
            pending_record.thread_id is not None
            and pending_record.thread_id != self.thread_id
        ) or (
            pending_record.session_id is not None
            and pending_record.session_id != self.session_id
        ):
            self._event(
                "UserInputRejected",
                {
                    "question_id": submission.question_id,
                    "reason": "input record target does not match active runtime",
                },
            )
            return self._finish_result(RunResult(status="blocked", events=self._thread_events()))

        self._event(
            "UserInputSubmitted",
            {
                "request_id": submission.request_id,
                "question_id": submission.question_id,
                "answer_preview": submission.answer[:80],
            },
        )
        record = self.tool_execution.user_input_store.answer(
            submission.question_id,
            submission.answer,
        )

        if record.tool_call is None:
            self._event(
                "UserInputRejected",
                {
                    "question_id": submission.question_id,
                    "reason": "input_missing_tool_call",
                },
            )
            return self._finish_result(RunResult(status="blocked", events=self._thread_events()))
        run_id = self._allocate_run()
        self._event(
            "ThreadResumed",
            {
                "resume_reason": "user_input_submitted",
                "question_id": submission.question_id,
                "resume_run_id": run_id,
            },
        )
        self._emit_run_started(
            resume_reason="user_input_submitted",
            correlation={"question_id": submission.question_id},
        )
        observation = Observation(
            tool_name=record.tool_call.tool_name,
            content=submission.answer,
            ok=True,
            metadata={
                "classification": "user_answer",
                "question_id": record.question_id,
            },
        )
        resumed_tool_call = replace(record.tool_call, run_id=run_id)
        self._append_tool_exchange(resumed_tool_call, observation)
        self._emit_tool_result_progress(observation)
        goal_spec = self._goal_spec_from_pending_input(record)
        return self._run_loop(goal_spec=goal_spec, observations=[observation])

    def _run_message(self, content: str, *, goal_spec: GoalSpec | None) -> RunResult:
        observations: list[Observation] = []
        final_message: str | None = None
        status = "failed"
        self._start_run(resume_reason="user_message")
        self.ledger.append(source="user", block_type="message", content=content)
        self._event("UserMessageSubmitted", {"content_preview": content[:80]})
        if goal_spec is not None:
            self.ledger.append(
                source="goal",
                block_type="goal_spec",
                content=goal_spec.objective,
                metadata={
                    "goal_id": goal_spec.goal_id,
                    "success_criteria": list(goal_spec.success_criteria),
                    "blocked_threshold": goal_spec.blocked_threshold,
                    "schema_version": goal_spec.schema_version,
                },
            )
            self._event(
                "GoalSubmitted",
                {
                    "goal_id": goal_spec.goal_id,
                    "success_criteria_count": len(goal_spec.success_criteria),
                },
            )

        return self._run_loop(goal_spec=goal_spec, observations=observations, final_message=final_message)

    def compact_context(self) -> str:
        """Manually compact eligible context through the normal compression mechanism."""
        if self.context_compressor is None:
            return "disabled"
        policy = self.compression_policy or CompressionPolicy(
            max_tokens=self.context_max_tokens,
            min_blocks=1,
        )
        return self._compress_context_if_needed(-1, force=True, policy=policy)

    def _run_loop(
        self,
        *,
        goal_spec: GoalSpec | None,
        observations: list[Observation],
        final_message: str | None = None,
    ) -> RunResult:
        status = "failed"
        self._goal_mode_active = goal_spec is not None
        for turn_index in range(1, self.max_turns + 1):
            self.current_turn_id = f"{self.current_run_id}-turn-{turn_index:04d}"
            self._compress_context_if_needed(turn_index)
            self._model_request_counter += 1
            request_id = f"model-request-{self._model_request_counter:04d}"
            model_request = self._build_model_request(request_id)
            self._event("ModelRequestPrepared", self._model_request_event_payload(model_request))
            try:
                if (
                    self.stream_observer is not None
                    and isinstance(self.model, StreamingModelProvider)
                    and self.model.stream
                ):
                    response = self.model.complete_stream(
                        model_request.to_dict(),
                        self.stream_observer,
                    )
                else:
                    response = self.model.complete(model_request.to_dict())
            except ModelError as exc:
                provider_retry = normalize_retry_summary(exc.retry_summary)
                if provider_retry is not None and provider_retry["retry_count"] > 0:
                    self._model_retry_event(
                        "ModelRetryExhausted",
                        request_id=request_id,
                        summary=provider_retry,
                    )
                self._model_span(
                    request_id,
                    "unknown",
                    {"error": {"code": exc.code, "provider_id": exc.provider_id}},
                    provider_retry=provider_retry,
                )
                metadata = {
                    "request_id": request_id,
                    "code": exc.code,
                    "provider_id": exc.provider_id,
                    "classification": "model_error",
                }
                if provider_retry is not None:
                    metadata["provider_retry"] = provider_retry
                observation = Observation(
                    tool_name="model",
                    content=f"model error: {exc.code}",
                    ok=False,
                    metadata=metadata,
                )
                observations.append(observation)
                self.ledger.append(source="model", block_type="observation", content=observation.content, metadata=metadata)
                self._event(
                    "ModelErrorReceived",
                    {
                        "request_id": request_id,
                        "code": exc.code,
                        "provider_id": exc.provider_id,
                    },
                )
                return self._finish_result(
                    RunResult(
                        status="model_error",
                        observations=observations,
                        events=self._thread_events(),
                    )
                )
            provider_retry = normalize_retry_summary(response.metadata.get("provider_retry"))
            stream_summary = self._stream_summary(response.metadata)
            if provider_retry is not None and provider_retry["retry_count"] > 0:
                self._model_retry_event(
                    "ModelRetryCompleted",
                    request_id=request_id,
                    summary=provider_retry,
                )
            self._event(
                "ModelResponseReceived",
                {
                    "response_id": response.response_id,
                    "request_id": request_id,
                    **stream_summary,
                },
            )
            self._model_span(
                request_id,
                response.usage,
                response.cache,
                provider_retry=provider_retry,
                stream_summary=stream_summary,
            )
            natural_final = response.content.get("final_message")
            if isinstance(natural_final, str):
                if goal_spec is None:
                    final_message = natural_final
                    self.ledger.append(
                        source="agent",
                        block_type="final_message",
                        content=final_message,
                    )
                    self._event("RunFinished", {"message": final_message})
                    status = "finished"
                    break
                observation = Observation(
                    tool_name="decision",
                    content=(
                        "Goal mode requires the finish Tool to request evidence "
                        "evaluation; continue working or call finish."
                    ),
                    ok=False,
                    metadata={"classification": "goal_finish_required"},
                )
                observations.append(observation)
                self.ledger.append(
                    source="decision",
                    block_type="observation",
                    content=observation.content,
                    metadata=observation.metadata,
                )
                self._event(
                    "InvalidDecisionReceived",
                    {
                        "response_id": response.response_id,
                        "reason": "goal_finish_required",
                    },
                )
                continue
            try:
                parse_result = self.parser.parse_result(response.content)
            except InvalidDecision as exc:
                observation = Observation(
                    tool_name="decision",
                    content=f"invalid decision: {exc}",
                    ok=False,
                    metadata={"response_id": response.response_id, "classification": "invalid_decision"},
                )
                observations.append(observation)
                self.ledger.append(source="decision", block_type="observation", content=observation.content, metadata=observation.metadata)
                self._event("InvalidDecisionReceived", {"response_id": response.response_id, "reason": str(exc)})
                continue
            tool_call = parse_result.tool_call
            if parse_result.repaired:
                self._event(
                    "DecisionRepaired",
                    {
                        "response_id": response.response_id,
                        "repair_reason": parse_result.repair_reason,
                    },
                )
            if tool_call.tool_name == "finish" and goal_spec is None:
                message = tool_call.args.get("message")
                final_message = message if isinstance(message, str) else ""
                self.ledger.append(
                    source="agent",
                    block_type="final_message",
                    content=final_message,
                )
                self._event("RunFinished", {"message": final_message})
                status = "finished"
                break
            self._tool_call_counter += 1
            decision_payload = response.content.get("decision", response.content)
            tool_call_id = tool_call.tool_call_id
            if not isinstance(decision_payload, dict) or "tool_call_id" not in decision_payload:
                tool_call_id = f"tool-call-{self._tool_call_counter:04d}"
            tool_call = replace(
                tool_call,
                tool_call_id=tool_call_id,
                session_id=self.session_id,
                thread_id=self.thread_id,
                run_id=self.current_run_id,
                turn_id=self.current_turn_id,
                source_response_id=response.response_id,
            )
            self._event("ToolCallProposed", {"tool_name": tool_call.tool_name})
            self._emit_tool_call_progress(tool_call)
            repeated_observation = self._repeated_tool_call_observation(tool_call)
            if repeated_observation is not None:
                observations.append(repeated_observation)
                self._append_tool_exchange(tool_call, repeated_observation)
                self._emit_tool_result_progress(repeated_observation)
                continue
            tool_result = self.tool_execution.run(tool_call)
            if tool_result.observation is not None:
                self._append_tool_exchange(tool_call, tool_result.observation)
                self._emit_tool_result_progress(tool_result.observation)

            if tool_result.status == "input_required":
                question_id = tool_result.user_input.question_id if tool_result.user_input is not None else None
                if question_id is not None and goal_spec is not None:
                    self.tool_execution.user_input_store.update_metadata(
                        question_id,
                        {"goal_spec": self._goal_spec_payload(goal_spec)},
                    )
                return self._finish_result(RunResult(
                    status="input_required",
                    final_message=final_message,
                    question_id=question_id,
                    observations=observations,
                    events=self._thread_events(),
                ))

            if tool_result.status in {"denied", "approval_required"}:
                status = "blocked"
                approval_id = tool_result.approval.approval_id if tool_result.approval is not None else None
                if approval_id is not None and goal_spec is not None:
                    self.tool_execution.approval_store.update_metadata(
                        approval_id,
                        {"goal_spec": self._goal_spec_payload(goal_spec)},
                    )
                return self._finish_result(RunResult(
                    status=status,
                    final_message=final_message,
                    approval_id=approval_id,
                    observations=observations,
                    events=self._thread_events(),
                ))

            if tool_result.status == "finished":
                if goal_spec is not None:
                    (
                        goal_observations,
                        attempt,
                        previous_progress_signature,
                        previous_repeat_count,
                    ) = self._goal_evaluation_state(goal_spec)
                    decision = self.goal_governor.evaluate_finish(
                        goal_spec=goal_spec,
                        final_message=tool_result.final_message or "",
                        observations=goal_observations,
                        attempt=attempt,
                        previous_progress_signature=previous_progress_signature,
                        previous_repeat_count=previous_repeat_count,
                    )
                    self._event(
                        "GoalEvaluationRequested",
                        {
                            "goal_id": goal_spec.goal_id,
                            "attempt": decision.attempt,
                            "evidence_count": decision.evidence_count,
                            "evidence_hash": decision.evidence_hash,
                        },
                    )
                    if decision.status == "satisfied":
                        self._event(
                            "GoalSatisfied",
                            {
                                "goal_id": goal_spec.goal_id,
                                "attempt": decision.attempt,
                                "evidence_count": decision.evidence_count,
                                "evidence_hash": decision.evidence_hash,
                            },
                        )
                    else:
                        self.ledger.append(
                            source="goal",
                            block_type="goal_feedback",
                            content=decision.feedback,
                            metadata={
                                "goal_id": goal_spec.goal_id,
                                "decision": decision.status,
                                "attempt": decision.attempt,
                                "progress_signature": decision.progress_signature,
                                "repeat_count": decision.repeat_count,
                                "evidence_hash": decision.evidence_hash,
                                "evidence_count": decision.evidence_count,
                                "missing_criteria_count": len(decision.missing_criteria),
                                "satisfied_criteria_count": len(decision.satisfied_criteria),
                            },
                        )
                        if decision.status == "blocked":
                            self._event(
                                "GoalBlocked",
                                {
                                    "goal_id": goal_spec.goal_id,
                                    "attempt": decision.attempt,
                                    "progress_signature": decision.progress_signature,
                                    "repeat_count": decision.repeat_count,
                                    "blocked_threshold": goal_spec.blocked_threshold,
                                },
                            )
                            return self._finish_result(
                                RunResult(
                                    status="blocked",
                                    observations=observations,
                                    events=self._thread_events(),
                                )
                            )
                        self._event(
                            "GoalNotSatisfied",
                            {
                                "goal_id": goal_spec.goal_id,
                                "attempt": decision.attempt,
                                "missing_criteria_count": len(decision.missing_criteria),
                                "satisfied_criteria_count": len(decision.satisfied_criteria),
                                "progress_signature": decision.progress_signature,
                                "repeat_count": decision.repeat_count,
                            },
                        )
                        continue
                final_message = tool_result.final_message
                self.ledger.append(
                    source="agent",
                    block_type="final_message",
                    content=final_message or "",
                )
                self._event("RunFinished", {"message": final_message})
                status = "finished"
                break

            if tool_result.observation is not None:
                observations.append(tool_result.observation)
        else:
            status = "budget_exceeded"
            self._event(
                "RunBudgetExceeded",
                {
                    "budget_type": "turns",
                    "limit": self.max_turns,
                    "turns_completed": self.max_turns,
                    "reason": "max_turns reached",
                },
            )

        return self._finish_result(RunResult(status=status, final_message=final_message, observations=observations, events=self._thread_events()))

    def _event(self, event_type: str, payload: dict[str, Any]) -> EventEnvelope:
        return self.events.append(
            event_type=event_type,
            thread_id=self.thread_id,
            session_id=self.session_id,
            run_id=self.current_run_id,
            turn_id=self.current_turn_id,
            payload=payload,
            producer="runtime",
        )

    def _event_identity(self) -> dict[str, str | None]:
        return {
            "session_id": self.session_id,
            "run_id": self.current_run_id,
            "turn_id": self.current_turn_id,
        }

    def _allocate_run(self) -> str:
        self._run_counter += 1
        self.current_run_id = f"runtime-run-{self._run_counter:04d}"
        self.current_turn_id = None
        self._tool_call_signature_counts: dict[str, int] = {}
        return self.current_run_id

    def _emit_run_started(
        self,
        *,
        resume_reason: str,
        correlation: dict[str, Any] | None = None,
    ) -> None:
        assert self.current_run_id is not None
        self._event(
            "RunStarted",
            {
                "run_id": self.current_run_id,
                "resume_reason": resume_reason,
                **(correlation or {}),
            },
        )

    def _start_run(
        self,
        *,
        resume_reason: str,
        correlation: dict[str, Any] | None = None,
    ) -> str:
        run_id = self._allocate_run()
        self._emit_run_started(resume_reason=resume_reason, correlation=correlation)
        return run_id

    def _thread_events(self) -> list[EventEnvelope]:
        return list(self.events.replay(thread_id=self.thread_id))

    def _append_tool_exchange(
        self,
        tool_call: ToolCall,
        observation: Observation,
    ) -> None:
        arguments = json.dumps(
            tool_call.args,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        redacted_arguments, _ = redact_secret_like(arguments)
        self.ledger.append(
            source="model",
            block_type="model_tool_call",
            content=redacted_arguments,
            metadata={
                "tool_name": tool_call.tool_name,
                "tool_call_id": tool_call.tool_call_id,
            },
        )
        self._append_tool_observation(
            observation,
            tool_call_id=tool_call.tool_call_id,
        )

    def _append_tool_observation(
        self,
        observation: Observation,
        *,
        tool_call_id: str | None = None,
    ) -> None:
        metadata = {
            **observation.metadata,
            "tool_name": observation.tool_name,
            "ok": observation.ok,
            "observation_truncated": observation.truncated,
        }
        if tool_call_id is not None:
            metadata["tool_call_id"] = tool_call_id
        metadata.setdefault("truncated", observation.truncated)
        if observation.artifact_refs:
            metadata["artifact_refs"] = [
                {
                    "artifact_id": ref.artifact_id,
                    "kind": ref.kind,
                    "content_hash": ref.content_hash,
                }
                for ref in observation.artifact_refs
            ]
        self.ledger.append(source="tool_result", block_type="observation", content=observation.content, metadata=metadata)

    def _repeated_tool_call_observation(
        self,
        tool_call: ToolCall,
    ) -> Observation | None:
        signature_payload = json.dumps(
            {"tool_name": tool_call.tool_name, "args": tool_call.args},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        signature_hash = hashlib.sha256(signature_payload.encode("utf-8")).hexdigest()
        previous_count = self._tool_call_signature_counts.get(signature_hash, 0)
        self._tool_call_signature_counts[signature_hash] = previous_count + 1
        if previous_count == 0:
            return None
        repeat_count = previous_count + 1
        observation = Observation(
            tool_name=tool_call.tool_name,
            content=(
                f"Repeated tool call blocked: {tool_call.tool_name} already ran "
                "with identical arguments in this Run. Choose different arguments, "
                "narrow the path or query, or use another targeted Tool such as "
                "read_file or rg_search."
            ),
            ok=False,
            metadata={
                "classification": "repeated_tool_call",
                "repeat_count": repeat_count,
                "signature_hash": signature_hash,
            },
        )
        self._event(
            "RepeatedToolCallBlocked",
            {
                "tool_name": tool_call.tool_name,
                "repeat_count": repeat_count,
                "signature_hash": signature_hash,
            },
        )
        return observation

    def _emit_tool_call_progress(self, tool_call: ToolCall) -> None:
        if self.progress_observer is None:
            return
        content = json.dumps(tool_call.args, ensure_ascii=False, sort_keys=True)
        preview, truncated = self._progress_preview(content, limit=800)
        self.progress_observer(
            RuntimeProgressUpdate(
                kind="tool_call",
                label=tool_call.tool_name,
                content=preview,
                truncated=truncated,
            )
        )

    def _emit_tool_result_progress(self, observation: Observation) -> None:
        if self.progress_observer is None:
            return
        preview, truncated = self._progress_preview(
            observation.content,
            limit=1200,
            already_truncated=observation.truncated,
        )
        self.progress_observer(
            RuntimeProgressUpdate(
                kind="tool_result",
                label=observation.tool_name,
                content=preview,
                truncated=truncated,
                ok=observation.ok,
            )
        )

    @staticmethod
    def _progress_preview(
        content: str,
        *,
        limit: int,
        already_truncated: bool = False,
    ) -> tuple[str, bool]:
        redacted, _ = redact_secret_like(content)
        truncated = already_truncated or len(redacted) > limit
        if not truncated:
            return redacted, False
        return f"{redacted[:limit]}\n[preview truncated]", True

    def _model_span(
        self,
        request_id: str,
        usage: dict[str, Any] | str,
        cache: dict[str, Any] | str,
        *,
        provider_retry: dict[str, Any] | None = None,
        stream_summary: dict[str, Any] | None = None,
    ) -> None:
        metadata = {
            "request_id": request_id,
            "provider_id": self.model_provider_id,
            "model_id": self.model_id,
            "profile_id": self.profile_id,
            "context_template_hashes": self.context_template_hashes,
        }
        if provider_retry is not None:
            metadata["provider_retry"] = provider_retry
        if stream_summary:
            metadata.update(stream_summary)
        self.telemetry.append(
            TelemetrySpan(
                trace_id=f"trace-{request_id}",
                span_id=f"{request_id}-span-model",
                name="model.complete",
                latency_ms=0,
                tokens=usage,
                cache=cache,
                metadata=metadata,
            )
        )

    @staticmethod
    def _stream_summary(metadata: dict[str, Any]) -> dict[str, Any]:
        if metadata.get("stream") is not True:
            return {}
        chunk_count = metadata.get("stream_chunk_count")
        protocol = metadata.get("stream_protocol")
        if (
            not isinstance(chunk_count, int)
            or isinstance(chunk_count, bool)
            or not 0 <= chunk_count <= 1_000_000
            or protocol not in {"responses", "chat_completions"}
        ):
            return {}
        return {
            "stream": True,
            "stream_protocol": protocol,
            "stream_chunk_count": chunk_count,
        }

    def _model_retry_event(
        self,
        event_type: str,
        *,
        request_id: str,
        summary: dict[str, Any],
    ) -> None:
        self._event(event_type, {"request_id": request_id, **summary})

    def _compress_context_if_needed(
        self,
        turn_index: int,
        *,
        force: bool = False,
        policy: CompressionPolicy | None = None,
    ) -> str:
        active_policy = policy or self.compression_policy
        if active_policy is None or self.context_compressor is None:
            return "disabled"
        decision = active_policy.evaluate(self.ledger.list(), force=force)
        if not decision.should_compress or decision.covers_through_sequence is None:
            return "not_needed"
        if not force and decision.covers_through_sequence == self._failed_compression_coverage:
            return "not_needed"

        self._compression_request_counter += 1
        request_id = f"context-compression-{self._compression_request_counter:04d}"
        prompt_metadata = self.context_compressor.prompt_metadata()
        event_metadata = {
            "request_id": request_id,
            "provider_id": self.model_provider_id,
            "model_id": self.model_id,
            "covers_through_sequence": decision.covers_through_sequence,
            "source_block_count": len(decision.blocks_to_compress),
            "estimated_tokens": decision.estimated_tokens,
            **prompt_metadata,
        }
        self._event("ContextCompressionRequested", event_metadata)
        try:
            result = self.context_compressor.compress(
                request_id=request_id,
                provider_id=self.model_provider_id,
                model_id=self.model_id,
                blocks=decision.blocks_to_compress,
                previous_summary=decision.previous_summary,
                covers_through_sequence=decision.covers_through_sequence,
            )
        except (ModelError, ContextCompressionError) as exc:
            self._failed_compression_coverage = decision.covers_through_sequence
            error_code = exc.code
            provider_retry = (
                normalize_retry_summary(exc.retry_summary)
                if isinstance(exc, ModelError)
                else None
            )
            failure_metadata = {**event_metadata, "code": error_code}
            if provider_retry is not None:
                failure_metadata["provider_retry"] = provider_retry
            self._event("ContextCompressionFailed", failure_metadata)
            self._compression_span(
                request_id=request_id,
                usage="unknown",
                cache="unknown",
                metadata={
                    **event_metadata,
                    "error": {"code": error_code},
                    **(
                        {"provider_retry": provider_retry}
                        if provider_retry is not None
                        else {}
                    ),
                },
            )
            return "failed"

        checkpoint = self.ledger.append_summary_checkpoint(
            content=result.summary,
            covers_through_sequence=decision.covers_through_sequence,
            covered_block_ids=[
                block.block_id
                for block in self.ledger.list()
                if block.sequence <= decision.covers_through_sequence
                and block.metadata.get("pinned") is not True
            ],
        )
        self._failed_compression_coverage = None
        self._event(
            "ContextCompressionCompleted",
            {
                **event_metadata,
                "checkpoint_id": checkpoint.block_id,
                "summary_hash": result.summary_hash,
                "summary_chars": len(result.summary),
                "response_id": result.response_id,
                **(
                    {"provider_retry": result.provider_retry}
                    if result.provider_retry is not None
                    else {}
                ),
            },
        )
        self._compression_span(
            request_id=request_id,
            usage=result.usage,
            cache=result.cache,
            metadata={
                **event_metadata,
                "checkpoint_id": checkpoint.block_id,
                **(
                    {"provider_retry": result.provider_retry}
                    if result.provider_retry is not None
                    else {}
                ),
            },
        )
        return "compacted"

    def _compression_span(
        self,
        *,
        request_id: str,
        usage: dict[str, Any] | str,
        cache: dict[str, Any] | str,
        metadata: dict[str, Any],
    ) -> None:
        self.telemetry.append(
            TelemetrySpan(
                trace_id=f"trace-{request_id}",
                span_id=f"{request_id}-span-model",
                name="model.compress",
                latency_ms=0,
                tokens=usage,
                cache=cache,
                metadata=metadata,
            )
        )

    def _build_model_request(self, request_id: str) -> ModelRequest:
        tool_schemas = self._visible_tool_schemas()
        context_window = ContextWindowProjection(max_tokens=self.context_max_tokens).project(self.ledger.list(), tool_schemas=tool_schemas)
        messages = [
            {
                "role": self._context_block_role(block),
                "content": block.content,
                "metadata": self._context_block_message_metadata(block),
            }
            for block in context_window.blocks
        ]
        return ModelRequest(
            request_id=request_id,
            provider_id=self.model_provider_id,
            model_id=self.model_id,
            messages=messages,
            tool_schemas=context_window.tool_schemas,
            metadata={
                "thread_id": self.thread_id,
                "cache_prefix_hash": context_window.cache_prefix_hash,
                "estimated_tokens": context_window.estimated_tokens,
                "context_window": context_window.diagnostics,
                "profile_id": self.profile_id,
                "context_template_hashes": self.context_template_hashes,
            },
        )

    def _model_request_event_payload(self, model_request: ModelRequest) -> dict[str, Any]:
        context_window = model_request.metadata.get("context_window", {})
        return {
            "request_id": model_request.request_id,
            "provider_id": model_request.provider_id,
            "model_id": model_request.model_id,
            "cache_prefix_hash": model_request.metadata.get("cache_prefix_hash"),
            "estimated_tokens": model_request.metadata.get("estimated_tokens"),
            "selected_blocks": context_window.get("selected_blocks") if isinstance(context_window, dict) else None,
            "tool_schema_count": len(model_request.tool_schemas),
            "profile_id": model_request.metadata.get("profile_id"),
            "context_template_hashes": model_request.metadata.get("context_template_hashes", {}),
        }

    def _context_block_role(self, block: ContextBlock) -> str:
        if block.block_type == "system_prompt":
            return "system"
        if block.block_type in {"profile_context", "skill_context"}:
            return "developer"
        if block.block_type == "model_tool_call":
            return "assistant_tool_call"
        if (
            block.block_type == "observation"
            and block.metadata.get("tool_call_id") is not None
        ):
            return "tool_observation"
        return "context"

    def _context_block_message_metadata(self, block: ContextBlock) -> dict[str, Any]:
        metadata = {
            "block_id": block.block_id,
            "source": block.source,
            "block_type": block.block_type,
            "sequence": block.sequence,
            "content_hash": block.content_hash,
        }
        allowed_block_metadata = {
            "ok",
            "truncated",
            "observation_truncated",
            "classification",
            "edit_summary",
            "changed_paths",
            "checkpoint_id",
            "artifact_refs",
            "goal_id",
            "success_criteria",
            "blocked_threshold",
            "schema_version",
            "tool_name",
            "tool_call_id",
            "question_id",
            "covers_through_sequence",
            "covered_block_ids",
            "profile_id",
            "skill_ids",
            "prompt_refs",
            "prompt_hashes",
            "skill_context_hash",
            "prompt_id",
            "prompt_version",
            "memory_ids",
            "memory_kinds",
            "result_count",
            "total_matches",
            "scope_identity",
            "prompt_hash",
            "pinned",
        }
        for key in sorted(allowed_block_metadata):
            if key in block.metadata:
                metadata[key] = block.metadata[key]
        return metadata

    def _visible_tool_schemas(self) -> list[dict[str, Any]]:
        visible_tools = [
            tool
            for tool in self.registry.list_all()
            if tool.name in self.visible_tool_names
            and (tool.name != "finish" or self._goal_mode_active)
        ]
        return [tool.to_schema_view() for tool in sorted(visible_tools, key=lambda tool: tool.name)]

    def _finish_result(self, result: RunResult) -> RunResult:
        snapshot = self.state_store.project(thread_id=self.thread_id, events=self.events.replay(thread_id=self.thread_id))
        self.state_store.write(snapshot)
        return result

    def _goal_spec_from_pending_input(self, record: UserInputRecord) -> GoalSpec | None:
        return self._goal_spec_from_metadata(record.metadata)

    @staticmethod
    def _goal_spec_payload(goal_spec: GoalSpec) -> dict[str, Any]:
        return {
            "goal_id": goal_spec.goal_id,
            "objective": goal_spec.objective,
            "success_criteria": list(goal_spec.success_criteria),
            "blocked_threshold": goal_spec.blocked_threshold,
            "schema_version": goal_spec.schema_version,
        }

    @staticmethod
    def _goal_spec_from_metadata(metadata: dict[str, Any]) -> GoalSpec | None:
        payload = metadata.get("goal_spec")
        if not isinstance(payload, dict):
            return None
        return GoalSpec(
            goal_id=str(payload["goal_id"]),
            objective=str(payload["objective"]),
            success_criteria=[str(item) for item in payload.get("success_criteria", [])],
            blocked_threshold=int(payload.get("blocked_threshold", 3)),
            schema_version=str(payload.get("schema_version", "1")),
        )

    def _goal_evaluation_state(
        self,
        goal_spec: GoalSpec,
    ) -> tuple[list[Observation], int, str | None, int]:
        blocks = self.ledger.list()
        goal_start = next(
            (
                block.sequence
                for block in reversed(blocks)
                if block.block_type == "goal_spec"
                and block.metadata.get("goal_id") == goal_spec.goal_id
            ),
            0,
        )
        observations: list[Observation] = []
        feedback_blocks: list[ContextBlock] = []
        for block in blocks:
            if block.sequence <= goal_start:
                continue
            if (
                block.block_type == "observation"
                and block.source == "tool_result"
                and block.metadata.get("tool_name") != "finish"
            ):
                observations.append(
                    Observation(
                        tool_name=str(block.metadata.get("tool_name", "unknown")),
                        content=block.content,
                        ok=block.metadata.get("ok") is True,
                        truncated=block.metadata.get("observation_truncated") is True,
                        metadata=dict(block.metadata),
                    )
                )
            elif (
                block.block_type == "goal_feedback"
                and block.metadata.get("goal_id") == goal_spec.goal_id
            ):
                feedback_blocks.append(block)

        if not feedback_blocks:
            return observations, 1, None, 0
        latest = feedback_blocks[-1]
        signature = latest.metadata.get("progress_signature")
        repeat_count = latest.metadata.get("repeat_count")
        attempt = latest.metadata.get("attempt")
        if (
            not isinstance(signature, str)
            or not signature
            or not isinstance(repeat_count, int)
            or isinstance(repeat_count, bool)
            or repeat_count < 1
            or not isinstance(attempt, int)
            or isinstance(attempt, bool)
            or attempt < 1
        ):
            raise ValueError("invalid persisted goal feedback state")
        return observations, attempt + 1, signature, repeat_count
