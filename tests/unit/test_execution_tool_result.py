import pytest

from coding_agent_harness.execution.handlers import WorkspaceHandlers
from coding_agent_harness.tool_result.processor import ToolResultProcessor


def test_read_file_stays_inside_workspace(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "hello.txt").write_text("hello", encoding="utf-8")
    handlers = WorkspaceHandlers(workspace)

    result = handlers.read_file({"path": "hello.txt"})

    assert result.ok is True
    assert result.stdout == "hello"


def test_read_file_rejects_parent_escape(tmp_path):
    handlers = WorkspaceHandlers(tmp_path)
    with pytest.raises(ValueError):
        handlers.read_file({"path": "../secret.txt"})


def test_tool_result_truncates_observation():
    observation = ToolResultProcessor(max_chars=10).process_stdout("run_command", "abcdefghijklmnopqrstuvwxyz")
    assert observation.content == "abcdefghij"
    assert observation.truncated is True
