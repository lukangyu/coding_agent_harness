from coding_agent_harness.runtime.react_runtime import ReActRuntime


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
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "run_command", "args": {"cmd": "python -m pytest missing_test.py", "purpose": "test"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "reported missing test failure"}}},
        ],
    )

    result = runtime.run_user_message("run tests")

    assert result.status == "finished"
    assert any("missing_test.py" in obs.content for obs in result.observations)
    assert result.final_message == "reported missing test failure"


def test_demo_hidden_tool_denial(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        visible_tool_names={"read_file", "finish"},
        model_script=[{"decision": {"tool_name": "spawn_worker_thread", "args": {"profile_id": "research"}}}],
    )

    result = runtime.run_user_message("delegate this")

    assert any(event.event_type == "PolicyDenied" for event in result.events)
