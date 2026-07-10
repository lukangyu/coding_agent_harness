import pytest

from coding_agent_harness.capabilities.registry import ToolRegistry, built_in_tools
from coding_agent_harness.core.contracts import ToolCall


def test_registry_resolves_known_tool():
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)

    resolved = registry.resolve(ToolCall(tool_call_id="tc-1", tool_name="read_file", args={"path": "README.md"}))

    assert resolved.tool.name == "read_file"
    assert resolved.tool.kind.value == "workspace"


def test_unknown_tool_is_resolution_error():
    registry = ToolRegistry()
    with pytest.raises(KeyError):
        registry.resolve(ToolCall(tool_call_id="tc-1", tool_name="invented_tool", args={}))
