from coding_agent_harness.capabilities.registry import ToolRegistry, built_in_tools
from coding_agent_harness.core.contracts import ToolCall
from coding_agent_harness.governance.policy import ExecutionPolicy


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
