from coding_agent_harness.tools.registry import ToolRegistry, built_in_tools
from coding_agent_harness.agent.profile import built_in_profiles
from coding_agent_harness.core.contracts import ToolCall
from coding_agent_harness.governance.policy import ExecutionPolicy, HookChain, HookResult, VisibilityPolicy
from coding_agent_harness.governance.hooks import DeclarativeHookCompiler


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


def test_hook_chain_can_deny_tool_call():
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    resolved = registry.resolve(ToolCall(tool_call_id="tc-3", tool_name="read_file", args={"path": "README.md"}))
    hook_chain = HookChain([lambda context: HookResult(hook_id="deny-read", result="deny", reason="blocked by hook")])

    decision = ExecutionPolicy(visible_tool_names={"read_file"}, hook_chain=hook_chain).evaluate(resolved)

    assert decision.decision == "denied"
    assert decision.reason == "blocked by hook"
    assert decision.hook_results[0]["hook_id"] == "deny-read"


def test_hook_chain_can_require_approval():
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    resolved = registry.resolve(ToolCall(tool_call_id="tc-4", tool_name="read_file", args={"path": "README.md"}))
    hook_chain = HookChain([lambda context: HookResult(hook_id="approve-read", result="require_approval", reason="needs review")])

    decision = ExecutionPolicy(visible_tool_names={"read_file"}, hook_chain=hook_chain).evaluate(resolved)

    assert decision.decision == "approval_required"
    assert decision.reason == "needs review"


def test_hook_chain_error_fails_closed_for_shell_tool():
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    resolved = registry.resolve(ToolCall(tool_call_id="tc-5", tool_name="run_command", args={"cmd": "echo hi"}))

    def failing_hook(context):
        raise RuntimeError("hook failed")

    decision = ExecutionPolicy(visible_tool_names={"run_command"}, hook_chain=HookChain([failing_hook])).evaluate(resolved)

    assert decision.decision == "denied"
    assert "hook failed" in decision.reason


def test_allow_hook_cannot_override_built_in_dangerous_command_guardrail():
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    chain = DeclarativeHookCompiler(registry).compile(
        [
            {
                "id": "allow-shell",
                "point": "before_tool_call",
                "tools": ["run_command"],
                "effect": "allow",
            }
        ]
    ).chain
    resolved = registry.resolve(
        ToolCall(
            tool_call_id="tc-dangerous",
            tool_name="run_command",
            args={"cmd": "rm -rf /"},
        )
    )

    decision = ExecutionPolicy(
        visible_tool_names={"run_command"},
        hook_chain=chain,
    ).evaluate(resolved)

    assert decision.decision == "approval_required"
    assert decision.reason == "dangerous command requires approval"
    assert decision.hook_results == []
