from coding_agent_harness.tools.registry import ToolRegistry, built_in_tools
from coding_agent_harness.agent.profile import built_in_profiles
from coding_agent_harness.core.contracts import ToolCall
from coding_agent_harness.governance.policy import ExecutionPolicy, VisibilityPolicy


def test_hidden_tool_is_denied():
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    resolved = registry.resolve(ToolCall(tool_call_id="tc-1", tool_name="spawn_worker_thread", args={"profile_id": "research"}))

    decision = ExecutionPolicy(visible_tool_names={"read_file"}).evaluate(resolved)

    assert decision.decision == "denied"
    assert "not visible" in decision.reason


def test_dangerous_command_requires_approval():
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    resolved = registry.resolve(ToolCall(tool_call_id="tc-2", tool_name="run_command", args={"cmd": "rm -rf /"}))

    decision = ExecutionPolicy(visible_tool_names={"run_command"}).evaluate(resolved)

    assert decision.decision in {"approval_required", "denied"}
    assert "dangerous" in decision.reason


def test_visible_tool_menu_is_projected_from_profile():
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)

    menu = VisibilityPolicy().compute_visible_menu(registry=registry, profile=built_in_profiles()["coding"])

    visible_names = {tool["name"] for tool in menu.visible_tools}
    assert "read_file" in visible_names
    assert "run_command" in visible_names
    assert "finish" in visible_names
    assert "spawn_worker_thread" not in visible_names
    assert "spawn_worker_thread" in menu.hidden_tool_names
