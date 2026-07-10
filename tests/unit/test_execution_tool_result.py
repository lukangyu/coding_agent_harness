import pytest

from coding_agent_harness.core.contracts import ApprovedToolCall, PolicyDecision, Tool, ToolCall, ToolKind, ToolRisk
from coding_agent_harness.execution.dispatcher import ExecutionDispatcher
from coding_agent_harness.execution.handlers import WorkspaceHandlers
from coding_agent_harness.tool_result.processor import ToolResultProcessor


def test_read_file_stays_inside_workspace(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "hello.txt").write_text("hello", encoding="utf-8")
    handlers = WorkspaceHandlers(workspace)

    result = handlers.read_file({"path": "hello.txt"})

    assert result.ok is True
    assert result.stdout == "hello"


def test_read_file_rejects_parent_escape(tmp_path):
    handlers = WorkspaceHandlers(tmp_path)
    with pytest.raises(ValueError):
        handlers.read_file({"path": "../secret.txt"})


def test_tool_result_truncates_observation():
    observation = ToolResultProcessor(max_chars=10).process_stdout("run_command", "abcdefghijklmnopqrstuvwxyz")
    assert observation.content == "abcdefghij"
    assert observation.truncated is True


def test_dispatcher_uses_handler_ref_instead_of_tool_name(tmp_path):
    (tmp_path / "README.md").write_text("hello", encoding="utf-8")
    tool = Tool(
        name="readme_reader",
        kind=ToolKind.WORKSPACE,
        description="Read README through an alias",
        input_schema={"type": "object"},
        risk=ToolRisk(risk_level="read", side_effect=False, requires_approval_by_default=False),
        handler_ref="workspace.read_file",
    )
    approved = ApprovedToolCall(
        tool_call=ToolCall(tool_call_id="tc-1", tool_name="readme_reader", args={"path": "README.md"}),
        tool=tool,
        policy_decision=PolicyDecision(
            decision_id="pd-1",
            tool_call_id="tc-1",
            decision="approved",
            reason="test",
        ),
    )

    result = ExecutionDispatcher(WorkspaceHandlers(tmp_path)).execute(approved)

    assert result.ok is True
    assert result.stdout == "hello"
