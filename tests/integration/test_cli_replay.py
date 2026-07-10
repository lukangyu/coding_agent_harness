import subprocess
import sys


def test_cli_config_check(tmp_path):
    result = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "config-check", "--workspace", str(tmp_path)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    assert "config_snapshot_id" in result.stdout


def test_replay_command_reads_events_without_execution(tmp_path):
    event_log = tmp_path / "events.jsonl"
    event_log.write_text(
        '{"event_id":"e-1","event_type":"ToolExecutionStarted","thread_id":"th-1","sequence":1,"payload":{"tool_name":"run_command"}}\n',
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "replay", "--events", str(event_log)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    assert "ToolExecutionStarted" in result.stdout
