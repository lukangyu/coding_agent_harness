from coding_agent_harness.runtime.react_runtime import ReActRuntime


def test_runtime_finishes_with_mock_model(tmp_path):
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[{"decision": {"tool_name": "finish", "args": {"message": "done"}}}],
    )

    result = runtime.run_user_message("hello")

    assert result.status == "finished"
    assert result.final_message == "done"


def test_runtime_turn_executes_read_file_then_finish(tmp_path):
    (tmp_path / "README.md").write_text("hello", encoding="utf-8")
    runtime = ReActRuntime.for_test(
        workspace_root=tmp_path,
        model_script=[
            {"decision": {"tool_name": "read_file", "args": {"path": "README.md"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "read it"}}},
        ],
    )

    result = runtime.run_user_message("read README")

    assert result.status == "finished"
    assert any(obs.tool_name == "read_file" for obs in result.observations)
