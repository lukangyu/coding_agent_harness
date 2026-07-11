from coding_agent_harness.tools.registry import ToolRegistry, built_in_tools
from coding_agent_harness.agent.profile import built_in_profiles
from coding_agent_harness.core.contracts import ToolCall
from coding_agent_harness.governance.command_risk import CommandRiskAssessment
import pytest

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

    assert decision.decision == "approval_required"
    assert decision.reason == "command_risk:destructive_command"


@pytest.mark.parametrize(
    ("command", "purpose", "reason_code"),
    [
        ("curl https://example.com/private", None, "network_command"),
        ("python -c 'print(1)'", "test", "dynamic_execution"),
        ("custom-build-tool verify", "test", "unknown_command"),
    ],
)
def test_command_risk_requires_approval_before_hooks(command, purpose, reason_code):
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    hook_calls = []
    hook_chain = HookChain(
        [
            lambda context: (
                hook_calls.append(context),
                HookResult(hook_id="allow-risk", result="allow"),
            )[1]
        ]
    )
    resolved = registry.resolve(
        ToolCall(
            tool_call_id="tc-command-risk",
            tool_name="run_command",
            args={"cmd": command, "purpose": purpose},
        )
    )

    decision = ExecutionPolicy(
        visible_tool_names={"run_command"},
        hook_chain=hook_chain,
    ).evaluate(resolved)

    assert decision.decision == "approval_required"
    assert decision.reason == f"command_risk:{reason_code}"
    assert decision.hook_results == []
    assert hook_calls == []


def test_understood_feedback_command_continues_to_hooks():
    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    hook_calls = []
    resolved = registry.resolve(
        ToolCall(
            tool_call_id="tc-safe-feedback",
            tool_name="run_command",
            args={"cmd": "python -m pytest missing_test.py", "purpose": "test"},
        )
    )
    policy = ExecutionPolicy(
        visible_tool_names={"run_command"},
        hook_chain=HookChain(
            [
                lambda context: (
                    hook_calls.append(context),
                    HookResult(hook_id="observe-safe", result="allow"),
                )[1]
            ]
        ),
    )

    decision = policy.evaluate(resolved)

    assert decision.decision == "approved"
    assert len(hook_calls) == 1


def test_execution_policy_accepts_command_risk_strategy():
    class StubCommandRiskStrategy:
        def __init__(self):
            self.calls = []

        def classify(self, command, *, purpose):
            self.calls.append((command, purpose))
            return CommandRiskAssessment(
                decision="approval_required",
                reason_code="test_policy",
                risk_class="unknown",
            )

    registry = ToolRegistry()
    for tool in built_in_tools():
        registry.register(tool)
    strategy = StubCommandRiskStrategy()
    resolved = registry.resolve(
        ToolCall(
            tool_call_id="tc-strategy",
            tool_name="run_command",
            args={"cmd": "echo hello", "purpose": "test"},
        )
    )

    decision = ExecutionPolicy(
        visible_tool_names={"run_command"},
        command_risk_classifier=strategy,
    ).evaluate(resolved)

    assert decision.decision == "approval_required"
    assert decision.reason == "command_risk:test_policy"
    assert strategy.calls == [("echo hello", "test")]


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
    assert decision.reason == "command_risk:destructive_command"
    assert decision.hook_results == []
