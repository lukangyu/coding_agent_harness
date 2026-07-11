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


def test_built_in_tools_include_worker_execution_as_thread_tool():
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)

    tool = registry.get("run_worker_thread")

    assert tool.kind == ToolKind.THREAD
    assert tool.handler_ref == "thread.run_worker"
    assert tool.risk.can_spawn_work is True
    assert tool.input_schema["required"] == ["worker_thread_id", "task"]
    assert tool.input_schema["properties"]["max_turns"] == {"type": "integer"}
