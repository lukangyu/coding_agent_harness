from coding_agent_harness.events.store import JsonlEventStore
from coding_agent_harness.runtime.react_runtime import ToolExecutionCoordinator
from coding_agent_harness.tools.registry import ToolRegistry, built_in_tools
from coding_agent_harness.core.contracts import Tool, ToolCall, ToolKind, ToolRisk
from coding_agent_harness.execution.dispatcher import ExecutionDispatcher
from coding_agent_harness.execution.handlers import WorkspaceHandlers
from coding_agent_harness.governance.policy import ExecutionPolicy, HookChain, HookContext, HookResult
from coding_agent_harness.governance.hooks import DeclarativeHookCompiler
from coding_agent_harness.governance.approval import ApprovalStore
from coding_agent_harness.telemetry.store import JsonlTelemetryStore
from coding_agent_harness.tool_result.processor import ToolResultProcessor


def _registry() -> ToolRegistry:
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    return registry


def test_tool_execution_coordinator_records_responsibility_chain_events(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "README.md").write_text("hello", encoding="utf-8")
    events = JsonlEventStore(tmp_path / "events.jsonl")
    coordinator = ToolExecutionCoordinator(
        registry=_registry(),
        policy=ExecutionPolicy(visible_tool_names={"read_file"}),
        dispatcher=ExecutionDispatcher(WorkspaceHandlers(workspace)),
        processor=ToolResultProcessor(),
        event_store=events,
        thread_id="th-1",
    )

    result = coordinator.run(ToolCall(tool_call_id="tc-1", tool_name="read_file", args={"path": "README.md"}))

    assert result.status == "executed"
    assert result.observation is not None
    assert result.observation.content == "hello"
    assert [event.event_type for event in events.replay(thread_id="th-1")] == [
        "ToolCallResolved",
        "PolicyEvaluated",
        "ToolExecutionStarted",
        "RawToolResultReceived",
        "ObservationCreated",
    ]


def test_tool_execution_coordinator_records_tool_chain_telemetry_spans(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "README.md").write_text("hello", encoding="utf-8")
    events = JsonlEventStore(tmp_path / "events.jsonl")
    telemetry = JsonlTelemetryStore(tmp_path / "telemetry.jsonl")
    coordinator = ToolExecutionCoordinator(
        registry=_registry(),
        policy=ExecutionPolicy(visible_tool_names={"read_file"}),
        dispatcher=ExecutionDispatcher(WorkspaceHandlers(workspace)),
        processor=ToolResultProcessor(),
        event_store=events,
        telemetry_store=telemetry,
        thread_id="th-1",
    )

    result = coordinator.run(ToolCall(tool_call_id="tc-telemetry", tool_name="read_file", args={"path": "README.md"}))

    assert result.status == "executed"
    spans = list(telemetry.replay())
    assert [span.name for span in spans] == [
        "tool.resolve",
        "tool.governance",
        "tool.execution",
        "tool.result_processing",
    ]
    assert {span.trace_id for span in spans} == {"trace-tc-telemetry"}
    assert all(span.latency_ms != "unknown" for span in spans)
    assert all(span.tokens == "unknown" for span in spans)
    assert all(span.cache == "unknown" for span in spans)


def test_tool_execution_coordinator_runs_post_tool_hooks_after_observation(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "README.md").write_text("hello", encoding="utf-8")
    events = JsonlEventStore(tmp_path / "events.jsonl")
    seen_contexts: list[HookContext] = []

    def audit_hook(context: HookContext) -> HookResult | None:
        seen_contexts.append(context)
        if context.hook_point != "after_tool_call":
            return None
        return HookResult(
            hook_id="audit-read",
            result="annotate",
            reason="observation audited",
            annotations={"observation_ok": context.metadata["observation"].ok},
        )

    coordinator = ToolExecutionCoordinator(
        registry=_registry(),
        policy=ExecutionPolicy(visible_tool_names={"read_file"}, hook_chain=HookChain([audit_hook])),
        dispatcher=ExecutionDispatcher(WorkspaceHandlers(workspace)),
        processor=ToolResultProcessor(),
        event_store=events,
        thread_id="th-1",
    )

    result = coordinator.run(ToolCall(tool_call_id="tc-post-hook", tool_name="read_file", args={"path": "README.md"}))

    assert result.status == "executed"
    assert result.observation is not None
    assert seen_contexts[-1].hook_point == "after_tool_call"
    assert seen_contexts[-1].metadata["observation"].content == "hello"
    assert result.observation.metadata["post_hook_results"] == [
        {
            "hook_id": "audit-read",
            "result": "annotate",
            "reason": "observation audited",
            "warnings": [],
            "annotations": {"observation_ok": True},
        }
    ]
    assert result.observation.metadata["hook_annotations"] == {
        "audit-read": {"observation_ok": True}
    }
    replayed = list(events.replay(thread_id="th-1"))
    assert [event.event_type for event in replayed] == [
        "ToolCallResolved",
        "PolicyEvaluated",
        "ToolExecutionStarted",
        "RawToolResultReceived",
        "ObservationCreated",
        "PostHookEvaluated",
    ]
    assert replayed[-1].payload == {
        "tool_name": "read_file",
        "hook_ids": ["audit-read"],
        "results": ["annotate"],
        "hook_set_hash": "programmatic-unversioned",
    }


def test_tool_execution_coordinator_records_post_hook_errors_without_failing_tool(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "README.md").write_text("hello", encoding="utf-8")
    events = JsonlEventStore(tmp_path / "events.jsonl")

    def failing_post_hook(context: HookContext) -> HookResult:
        if context.hook_point == "after_tool_call":
            raise RuntimeError("post hook failed")
        return HookResult(hook_id="before", result="allow")

    coordinator = ToolExecutionCoordinator(
        registry=_registry(),
        policy=ExecutionPolicy(visible_tool_names={"read_file"}, hook_chain=HookChain([failing_post_hook])),
        dispatcher=ExecutionDispatcher(WorkspaceHandlers(workspace)),
        processor=ToolResultProcessor(),
        event_store=events,
        thread_id="th-1",
    )

    result = coordinator.run(ToolCall(tool_call_id="tc-post-hook-error", tool_name="read_file", args={"path": "README.md"}))

    assert result.status == "executed"
    assert result.observation is not None
    assert result.observation.ok is True
    assert result.observation.content == "hello"
    assert result.observation.metadata["post_hook_results"][0]["result"] == "error"
    assert result.observation.metadata["post_hook_results"][0]["reason"] == "post hook failed"
    replayed = list(events.replay(thread_id="th-1"))
    assert replayed[-1].event_type == "PostHookEvaluated"
    assert replayed[-1].payload["results"] == ["error"]


def test_tool_execution_coordinator_emits_slim_pre_hook_event_before_denial(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    registry = _registry()
    compiled = DeclarativeHookCompiler(registry).compile(
        [
            {
                "id": "deny-reads",
                "point": "before_tool_call",
                "tools": ["read_file"],
                "effect": "deny",
                "reason": "configured denial",
            }
        ]
    )
    events = JsonlEventStore(tmp_path / "events.jsonl")
    coordinator = ToolExecutionCoordinator(
        registry=registry,
        policy=ExecutionPolicy(
            visible_tool_names={"read_file"},
            hook_chain=compiled.chain,
        ),
        dispatcher=ExecutionDispatcher(WorkspaceHandlers(workspace)),
        processor=ToolResultProcessor(),
        event_store=events,
        thread_id="th-1",
    )

    result = coordinator.run(
        ToolCall(
            tool_call_id="tc-denied-read",
            tool_name="read_file",
            args={"path": "README.md", "secret": "must-not-appear"},
        )
    )

    assert result.status == "denied"
    replayed = list(events.replay(thread_id="th-1"))
    assert [event.event_type for event in replayed] == [
        "ToolCallResolved",
        "PolicyEvaluated",
        "PreHookEvaluated",
        "PolicyDenied",
    ]
    assert replayed[2].payload == {
        "tool_name": "read_file",
        "hook_ids": ["deny-reads"],
        "results": ["deny"],
        "hook_set_hash": compiled.hook_set_hash,
    }
    assert replayed[3].payload["reason"] == "governance_hook_denied"
    assert "must-not-appear" not in (tmp_path / "events.jsonl").read_text(encoding="utf-8")


def test_tool_execution_coordinator_short_circuits_approval_required(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    events = JsonlEventStore(tmp_path / "events.jsonl")
    coordinator = ToolExecutionCoordinator(
        registry=_registry(),
        policy=ExecutionPolicy(visible_tool_names={"run_command"}),
        dispatcher=ExecutionDispatcher(WorkspaceHandlers(workspace)),
        processor=ToolResultProcessor(),
        event_store=events,
        thread_id="th-1",
        approval_store=ApprovalStore(),
    )

    result = coordinator.run(ToolCall(tool_call_id="tc-2", tool_name="run_command", args={"cmd": "rm -rf /"}))

    assert result.status == "approval_required"
    assert result.approval is not None
    assert result.approval.tool_call_id == "tc-2"
    assert result.observation is None
    replayed = list(events.replay(thread_id="th-1"))
    assert [event.event_type for event in replayed] == [
        "ToolCallResolved",
        "PolicyEvaluated",
        "ApprovalRequired",
    ]
    assert replayed[-1].payload["approval_id"] == "approval-0001"


def test_command_risk_stops_before_execution_without_event_argument_leak(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    events_path = tmp_path / "events.jsonl"
    coordinator = ToolExecutionCoordinator(
        registry=_registry(),
        policy=ExecutionPolicy(visible_tool_names={"run_command"}),
        dispatcher=ExecutionDispatcher(WorkspaceHandlers(workspace)),
        processor=ToolResultProcessor(),
        event_store=JsonlEventStore(events_path),
        thread_id="th-1",
        approval_store=ApprovalStore(),
    )
    private_url = "https://example.com/must-not-enter-events"

    result = coordinator.run(
        ToolCall(
            tool_call_id="tc-network",
            tool_name="run_command",
            args={"cmd": f"curl {private_url}"},
        )
    )

    assert result.status == "approval_required"
    assert result.approval is not None
    replayed = list(JsonlEventStore(events_path).replay(thread_id="th-1"))
    assert not any(
        event.event_type == "ToolExecutionStarted"
        for event in replayed
    )
    assert private_url not in events_path.read_text(encoding="utf-8")


def test_tool_execution_coordinator_short_circuits_invalid_args_before_policy(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    events = JsonlEventStore(tmp_path / "events.jsonl")
    coordinator = ToolExecutionCoordinator(
        registry=_registry(),
        policy=ExecutionPolicy(visible_tool_names={"read_file"}),
        dispatcher=ExecutionDispatcher(WorkspaceHandlers(workspace)),
        processor=ToolResultProcessor(),
        event_store=events,
        thread_id="th-1",
    )

    result = coordinator.run(ToolCall(tool_call_id="tc-3", tool_name="read_file", args={}))

    assert result.status == "validation_failed"
    assert result.observation is not None
    assert result.observation.ok is False
    assert "path" in result.observation.content
    assert [event.event_type for event in events.replay(thread_id="th-1")] == [
        "ToolCallResolved",
        "ToolValidationFailed",
    ]


def test_tool_execution_coordinator_validates_array_args_before_policy(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    events = JsonlEventStore(tmp_path / "events.jsonl")
    coordinator = ToolExecutionCoordinator(
        registry=_registry(),
        policy=ExecutionPolicy(visible_tool_names={"update_plan"}),
        dispatcher=ExecutionDispatcher(WorkspaceHandlers(workspace)),
        processor=ToolResultProcessor(),
        event_store=events,
        thread_id="th-1",
    )

    result = coordinator.run(ToolCall(tool_call_id="tc-array", tool_name="update_plan", args={"items": "not a list"}))

    assert result.status == "validation_failed"
    assert result.observation is not None
    assert result.observation.content == "tool argument items must be array"
    assert [event.event_type for event in events.replay(thread_id="th-1")] == [
        "ToolCallResolved",
        "ToolValidationFailed",
    ]


def test_tool_execution_coordinator_validates_integer_args_before_policy(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    events = JsonlEventStore(tmp_path / "events.jsonl")
    coordinator = ToolExecutionCoordinator(
        registry=_registry(),
        policy=ExecutionPolicy(visible_tool_names={"workspace_summary"}),
        dispatcher=ExecutionDispatcher(WorkspaceHandlers(workspace)),
        processor=ToolResultProcessor(),
        event_store=events,
        thread_id="th-1",
    )

    result = coordinator.run(ToolCall(tool_call_id="tc-integer", tool_name="workspace_summary", args={"max_files": "10"}))

    assert result.status == "validation_failed"
    assert result.observation is not None
    assert result.observation.content == "tool argument max_files must be integer"
    assert [event.event_type for event in events.replay(thread_id="th-1")] == [
        "ToolCallResolved",
        "ToolValidationFailed",
    ]


def test_tool_execution_coordinator_validates_boolean_args_before_policy(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    events = JsonlEventStore(tmp_path / "events.jsonl")
    registry = _registry()
    registry.register(
        Tool(
            name="boolean_probe",
            kind=ToolKind.CONTROL,
            description="Probe boolean validation",
            input_schema={
                "type": "object",
                "properties": {"enabled": {"type": "boolean"}},
                "required": ["enabled"],
                "additionalProperties": True,
            },
            risk=ToolRisk(risk_level="low", side_effect=False, requires_approval_by_default=False),
            handler_ref="control.finish",
        )
    )
    coordinator = ToolExecutionCoordinator(
        registry=registry,
        policy=ExecutionPolicy(visible_tool_names={"boolean_probe"}),
        dispatcher=ExecutionDispatcher(WorkspaceHandlers(workspace)),
        processor=ToolResultProcessor(),
        event_store=events,
        thread_id="th-1",
    )

    result = coordinator.run(ToolCall(tool_call_id="tc-bool", tool_name="boolean_probe", args={"enabled": "yes"}))

    assert result.status == "validation_failed"
    assert result.observation is not None
    assert result.observation.content == "tool argument enabled must be boolean"
    assert [event.event_type for event in events.replay(thread_id="th-1")] == [
        "ToolCallResolved",
        "ToolValidationFailed",
    ]


def test_tool_execution_coordinator_validates_enum_args_before_policy(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    events = JsonlEventStore(tmp_path / "events.jsonl")
    coordinator = ToolExecutionCoordinator(
        registry=_registry(),
        policy=ExecutionPolicy(visible_tool_names={"run_command"}),
        dispatcher=ExecutionDispatcher(WorkspaceHandlers(workspace)),
        processor=ToolResultProcessor(),
        event_store=events,
        thread_id="th-1",
    )

    result = coordinator.run(ToolCall(tool_call_id="tc-enum", tool_name="run_command", args={"cmd": "echo hi", "purpose": "tests"}))

    assert result.status == "validation_failed"
    assert result.observation is not None
    assert result.observation.content == "tool argument purpose must be one of: test, lint, typecheck, build"
    assert [event.event_type for event in events.replay(thread_id="th-1")] == [
        "ToolCallResolved",
        "ToolValidationFailed",
    ]


def test_tool_execution_coordinator_accepts_valid_enum_args(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    events = JsonlEventStore(tmp_path / "events.jsonl")
    coordinator = ToolExecutionCoordinator(
        registry=_registry(),
        policy=ExecutionPolicy(visible_tool_names={"run_command"}),
        dispatcher=ExecutionDispatcher(WorkspaceHandlers(workspace)),
        processor=ToolResultProcessor(),
        event_store=events,
        thread_id="th-1",
    )

    result = coordinator.run(ToolCall(tool_call_id="tc-enum-valid", tool_name="run_command", args={"cmd": "echo hi", "purpose": "test"}))

    assert result.status == "executed"
    assert result.observation is not None
    assert result.observation.metadata["classification"] == "test_passed"


def test_tool_execution_coordinator_turns_unknown_tool_into_observation(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    events = JsonlEventStore(tmp_path / "events.jsonl")
    coordinator = ToolExecutionCoordinator(
        registry=_registry(),
        policy=ExecutionPolicy(visible_tool_names={"read_file"}),
        dispatcher=ExecutionDispatcher(WorkspaceHandlers(workspace)),
        processor=ToolResultProcessor(),
        event_store=events,
        thread_id="th-1",
    )

    result = coordinator.run(ToolCall(tool_call_id="tc-4", tool_name="invented_tool", args={}))

    assert result.status == "resolution_failed"
    assert result.observation is not None
    assert result.observation.ok is False
    assert "invented_tool" in result.observation.content
    assert [event.event_type for event in events.replay(thread_id="th-1")] == ["ToolResolutionFailed"]


def test_tool_execution_coordinator_resumes_approved_tool_call(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    events = JsonlEventStore(tmp_path / "events.jsonl")
    approval_store = ApprovalStore()

    def require_approval(_context: HookContext) -> HookResult:
        return HookResult(hook_id="manual-review", result="require_approval", reason="manual review required")

    coordinator = ToolExecutionCoordinator(
        registry=_registry(),
        policy=ExecutionPolicy(
            visible_tool_names={"run_command"},
            hook_chain=HookChain([require_approval]),
        ),
        dispatcher=ExecutionDispatcher(WorkspaceHandlers(workspace)),
        processor=ToolResultProcessor(),
        event_store=events,
        thread_id="th-1",
        approval_store=approval_store,
    )

    blocked = coordinator.run(
        ToolCall(
            tool_call_id="tc-5",
            tool_name="run_command",
            args={"cmd": "printf approved"},
        )
    )
    assert blocked.status == "approval_required"
    assert blocked.approval is not None

    approval_store.grant(blocked.approval.approval_id)
    resumed = coordinator.resume_approval(blocked.approval.approval_id, run_id="run-resume-1")
    repeated = coordinator.resume_approval(blocked.approval.approval_id, run_id="run-resume-2")

    assert resumed.status == "executed"
    assert resumed.observation is not None
    assert resumed.observation.ok is True
    assert "approved" in resumed.observation.content
    assert repeated.status == "approval_not_granted"
    assert approval_store.get(blocked.approval.approval_id).status == "consumed"
    replayed = list(events.replay(thread_id="th-1"))
    assert [event.event_type for event in replayed] == [
        "ToolCallResolved",
        "PolicyEvaluated",
        "PreHookEvaluated",
        "ApprovalRequired",
        "ApprovalGranted",
        "ToolExecutionStarted",
        "RawToolResultReceived",
        "ObservationCreated",
        "PostHookEvaluated",
    ]
    assert replayed[4].payload["approval_id"] == blocked.approval.approval_id
    assert replayed[4].payload["tool_call_id"] == "tc-5"
    assert sum(event.event_type == "ToolExecutionStarted" for event in replayed) == 1
    assert replayed[4].payload["run_id"] == "run-resume-1"
