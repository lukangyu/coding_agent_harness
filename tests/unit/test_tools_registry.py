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


def test_built_in_tools_define_structured_scoped_memory_contracts():
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)

    write = registry.get("write_memory")
    search = registry.get("search_memory")
    get = registry.get("get_memory")

    assert write.kind == search.kind == get.kind == ToolKind.MEMORY
    assert write.input_schema["required"] == ["content"]
    assert write.input_schema["properties"]["kind"]["enum"] == [
        "scratchpad",
        "thread_summary",
        "session_summary",
    ]
    assert search.input_schema["required"] == ["query"]
    assert search.input_schema["properties"]["max_results"] == {"type": "integer"}
    assert get.handler_ref == "memory.get"
    assert get.input_schema["required"] == ["memory_id"]
