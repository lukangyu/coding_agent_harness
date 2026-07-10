import pytest

from coding_agent_harness.core.contracts import ApprovedToolCall, PolicyDecision, Tool, ToolCall, ToolKind, ToolRisk
from coding_agent_harness.execution.dispatcher import ExecutionDispatcher
from coding_agent_harness.execution.handlers import WorkspaceHandlers
from coding_agent_harness.tools.registry import ToolRegistry, built_in_tools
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


def test_dispatcher_executes_workspace_service_tools(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "README.md").write_text("hello agent\n", encoding="utf-8")
    (workspace / "src").mkdir()
    (workspace / "src" / "main.py").write_text("print('agent')\n", encoding="utf-8")
    (workspace / ".git").mkdir()

    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    dispatcher = ExecutionDispatcher(WorkspaceHandlers(workspace))

    def execute(tool_name: str, args: dict) -> str:
        tool_call = ToolCall(tool_call_id=f"tc-{tool_name}", tool_name=tool_name, args=args)
        tool = registry.get(tool_name)
        approved = ApprovedToolCall(
            tool_call=tool_call,
            tool=tool,
            policy_decision=PolicyDecision(
                decision_id=f"pd-{tool_name}",
                tool_call_id=tool_call.tool_call_id,
                decision="approved",
                reason="test",
            ),
        )
        result = dispatcher.execute(approved)
        assert result.ok is True
        return result.stdout

    assert "README.md" in execute("list_files", {})
    assert "src/main.py" in execute("list_files", {})
    assert "README.md:1:hello agent" in execute("rg_search", {"query": "hello"})
    assert "not a git repository" in execute("git_status", {})
    assert "not a git repository" in execute("git_diff_summary", {})
