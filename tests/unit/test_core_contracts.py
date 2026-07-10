from coding_agent_harness.core.contracts import Tool, ToolCall, ToolKind, ToolRisk
from coding_agent_harness.ids import DeterministicIdProvider


def test_deterministic_ids_are_stable():
    ids = DeterministicIdProvider(prefix="test")
    assert ids.new_id("run") == "test-run-0001"
    assert ids.new_id("run") == "test-run-0002"


def test_tool_call_serializes_to_plain_dict():
    risk = ToolRisk(risk_level="read", side_effect=False, requires_approval_by_default=False)
    tool = Tool(
        name="read_file",
        kind=ToolKind.WORKSPACE,
        description="Read a file",
        input_schema={"type": "object"},
        risk=risk,
        handler_ref="workspace.read_file",
    )
    call = ToolCall(tool_call_id="tc-1", tool_name=tool.name, args={"path": "README.md"})

    assert call.to_dict()["tool_name"] == "read_file"
    assert tool.to_schema_view()["name"] == "read_file"
