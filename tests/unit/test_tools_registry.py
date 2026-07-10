from coding_agent_harness.core.contracts import ToolKind
from coding_agent_harness.tools.registry import ToolRegistry, built_in_tools


def test_built_in_tools_include_update_plan_as_control_tool():
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)

    tool = registry.get("update_plan")

    assert tool.kind == ToolKind.CONTROL
    assert tool.handler_ref == "control.update_plan"
    assert tool.input_schema["required"] == ["items"]
