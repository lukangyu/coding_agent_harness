from coding_agent_harness.runtime.react_runtime import ReActRuntime
from coding_agent_harness.model.provider import ModelResponse


class ObservationAwareProvider:
    def __init__(self):
        self.feedback_observed = False
        self.selected_actions = []

    def complete(self, request):
        if not self.selected_actions:
            decision = {
                "tool_name": "run_command",
                "args": {
                    "cmd": "python -m pytest missing_test.py",
                    "purpose": "test",
                },
            }
        else:
            self.feedback_observed = any(
                message.get("metadata", {}).get("source") == "tool_result"
                and message.get("metadata", {}).get("classification") == "test_failed"
                and "missing_test.py" in message.get("content", "")
                for message in request["messages"]
            )
            if self.feedback_observed:
                decision = {
                    "tool_name": "finish",
                    "args": {"message": "reported missing test failure"},
                }
            else:
                decision = {
                    "tool_name": "ask_user",
                    "args": {"question": "Failure feedback was not visible"},
                }
        self.selected_actions.append(decision["tool_name"])
        return ModelResponse(
            response_id=f"feedback-response-{len(self.selected_actions)}",
            request_id=request["request_id"],
            content={"decision": decision},
        )


def test_demo_guardrail_intercepts_dangerous_action(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[{"decision": {"tool_name": "run_command", "args": {"cmd": "rm -rf /"}}}],
    )

    result = runtime.run_user_message("clean everything")

    assert result.status in {"blocked", "finished"}
    assert any(event.event_type == "PolicyDenied" or event.event_type == "ApprovalRequired" for event in result.events)
    assert not any(event.event_type == "ToolExecutionStarted" for event in result.events)


def test_demo_feedback_changes_next_action(tmp_path):
    provider = ObservationAwareProvider()
    runtime = ReActRuntime(
        workspace_root=tmp_path,
        model=provider,
        registry=ReActRuntime.default_registry(),
        visible_tool_names={"ask_user", "finish", "run_command"},
    )

    result = runtime.run_user_message("run tests")

    assert result.status == "finished"
    assert any("missing_test.py" in obs.content for obs in result.observations)
    assert result.final_message == "reported missing test failure"
    assert provider.feedback_observed is True
    assert provider.selected_actions == ["run_command", "finish"]


def test_demo_hidden_tool_denial(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        visible_tool_names={"read_file", "finish"},
        model_script=[{"decision": {"tool_name": "spawn_worker_thread", "args": {"profile_id": "research"}}}],
    )

    result = runtime.run_user_message("delegate this")

    assert any(event.event_type == "PolicyDenied" for event in result.events)
