import subprocess
import sys
import json
import os

from coding_agent_harness.eval.replay import evaluate_replay_invariants
from coding_agent_harness.model.credentials import PlaintextFileCredentialStore


def test_cli_config_check(tmp_path):
    result = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "config-check", "--workspace", str(tmp_path)],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    assert "config_snapshot_id" in result.stdout


def test_cli_config_check_rejects_malformed_settings_without_traceback(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    secret_like_source = "[model\napi_key = 'must-not-appear'\n"
    (config_dir / "settings.toml").write_text(secret_like_source, encoding="utf-8")

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "config-check",
            "--workspace",
            str(tmp_path),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 2
    assert json.loads(result.stderr) == {"error": {"code": "configuration_invalid"}}
    assert "Traceback" not in result.stderr
    assert "must-not-appear" not in result.stderr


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


def test_replay_check_command_reports_passing_invariants(tmp_path):
    event_log = tmp_path / "events.jsonl"
    event_log.write_text(
        "\n".join(
            [
                '{"event_id":"e-1","event_type":"PolicyEvaluated","thread_id":"th-1","sequence":1,"payload":{"tool_name":"read_file","decision":"approved"}}',
                '{"event_id":"e-2","event_type":"ToolExecutionStarted","thread_id":"th-1","sequence":2,"payload":{"tool_name":"read_file"}}',
                '{"event_id":"e-3","event_type":"RunBudgetExceeded","thread_id":"th-1","sequence":3,"payload":{"budget_type":"turns","limit":1,"turns_completed":1,"reason":"max_turns reached"}}',
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "replay", "--events", str(event_log), "--check"],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["checked_invariant_count"] == 15
    assert payload["failed_invariant_count"] == 0
    assert payload["failures"] == []


def test_cli_enabled_provider_retry_recovers_and_writes_replay_safe_trace(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        "[model.retry]\n"
        "enabled = true\n"
        "max_attempts = 2\n"
        "base_delay_ms = 0\n"
        "max_delay_ms = 0\n",
        encoding="utf-8",
    )
    model_script = tmp_path / "model.json"
    model_script.write_text(
        json.dumps(
            [
                {
                    "model_error": {
                        "code": "provider_timeout",
                        "message": "secret transient detail",
                        "provider_id": "mock",
                        "retryable": True,
                    }
                },
                {"decision": {"tool_name": "finish", "args": {"message": "recovered"}}},
            ]
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "run",
            "--workspace",
            str(tmp_path),
            "--message",
            "recover",
            "--model-script",
            str(model_script),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    assert json.loads(result.stdout)["final_message"] == "recovered"
    event_text = (config_dir / "events.jsonl").read_text(encoding="utf-8")
    assert "ModelRetryCompleted" in event_text
    assert "secret transient detail" not in event_text
    report = evaluate_replay_invariants(config_dir / "events.jsonl")
    assert report.ok is True
    assert report.checked_invariant_count == 15


def test_cli_rejects_invalid_provider_retry_settings_safely(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        '[model.retry]\nenabled = "not-a-boolean"\n',
        encoding="utf-8",
    )
    model_script = tmp_path / "model.json"
    model_script.write_text("[]", encoding="utf-8")

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "run",
            "--workspace",
            str(tmp_path),
            "--message",
            "do not call model",
            "--model-script",
            str(model_script),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 2
    assert json.loads(result.stderr) == {
        "error": {"code": "provider_configuration_invalid", "provider_id": "mock"}
    }
    assert "Traceback" not in result.stderr
    assert not (config_dir / "events.jsonl").exists()


def test_replay_check_command_reports_failing_invariants(tmp_path):
    event_log = tmp_path / "events.jsonl"
    event_log.write_text(
        '{"event_id":"e-1","event_type":"ToolExecutionStarted","thread_id":"th-1","sequence":1,"payload":{"tool_name":"run_command"}}\n',
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "replay", "--events", str(event_log), "--check"],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 1
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["failed_invariant_count"] == 1
    assert payload["failures"][0]["invariant_id"] == "tool_lifecycle_order"
    assert payload["failures"][0]["event_sequence"] == 1


def test_replay_check_command_reports_secret_like_payload_without_echoing_secret(tmp_path):
    event_log = tmp_path / "events.jsonl"
    event_log.write_text(
        '{"event_id":"e-1","event_type":"UserMessageSubmitted","thread_id":"th-1","sequence":1,"payload":{"content_preview":"Authorization: Bearer abc.def.secret"}}\n',
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "replay", "--events", str(event_log), "--check"],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 1
    payload = json.loads(result.stdout)
    assert payload["failures"][0]["invariant_id"] == "secret_like_event_payload"
    assert "abc.def.secret" not in payload["failures"][0]["message"]


def test_golden_create_command_writes_trace_file(tmp_path):
    event_log = tmp_path / "events.jsonl"
    store = tmp_path / "golden"
    event_log.write_text(
        '{"event_id":"e-1","event_type":"RunStarted","thread_id":"th-1","sequence":1,"payload":{}}\n',
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "golden",
            "create",
            "--trace-id",
            "basic",
            "--events",
            str(event_log),
            "--store",
            str(store),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["trace_id"] == "basic"
    assert payload["event_count"] == 1
    assert (store / "basic.json").exists()


def test_golden_check_command_passes_for_matching_events(tmp_path):
    event_log = tmp_path / "events.jsonl"
    store = tmp_path / "golden"
    event_log.write_text(
        '{"event_id":"e-1","event_type":"RunStarted","thread_id":"th-1","sequence":1,"payload":{}}\n',
        encoding="utf-8",
    )
    subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "golden",
            "create",
            "--trace-id",
            "basic",
            "--events",
            str(event_log),
            "--store",
            str(store),
        ],
        check=True,
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "golden",
            "check",
            "--trace-id",
            "basic",
            "--events",
            str(event_log),
            "--store",
            str(store),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["event_type_hash_match"] is True


def test_golden_check_command_fails_for_mismatched_events(tmp_path):
    expected_log = tmp_path / "expected.jsonl"
    actual_log = tmp_path / "actual.jsonl"
    store = tmp_path / "golden"
    expected_log.write_text(
        '{"event_id":"e-1","event_type":"RunStarted","thread_id":"th-1","sequence":1,"payload":{}}\n',
        encoding="utf-8",
    )
    actual_log.write_text(
        '{"event_id":"e-1","event_type":"RunFinished","thread_id":"th-1","sequence":1,"payload":{}}\n',
        encoding="utf-8",
    )
    subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "golden",
            "create",
            "--trace-id",
            "basic",
            "--events",
            str(expected_log),
            "--store",
            str(store),
        ],
        check=True,
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "golden",
            "check",
            "--trace-id",
            "basic",
            "--events",
            str(actual_log),
            "--store",
            str(store),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 1
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["failures"][0]["kind"] == "event_type_sequence"


def test_credentials_cli_set_status_and_clear_without_printing_secret(tmp_path):
    secret = "sk-cli-secret-value"
    set_result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "credentials",
            "set",
            "--workspace",
            str(tmp_path),
            "--provider",
            "openai",
            "--secret-stdin",
            "--plaintext-fallback",
        ],
        input=secret,
        text=True,
        capture_output=True,
        check=False,
    )

    assert set_result.returncode == 0
    assert secret not in set_result.stdout
    assert secret not in set_result.stderr
    payload = json.loads(set_result.stdout)
    assert payload == {
        "configured": True,
        "provider_id": "openai",
        "secret_ref": "plaintext:workspace:openai",
    }

    status_result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "credentials",
            "status",
            "--workspace",
            str(tmp_path),
            "--provider",
            "openai",
            "--plaintext-fallback",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert status_result.returncode == 0
    assert secret not in status_result.stdout
    assert json.loads(status_result.stdout)["configured"] is True

    clear_result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "credentials",
            "clear",
            "--workspace",
            str(tmp_path),
            "--provider",
            "openai",
            "--plaintext-fallback",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert clear_result.returncode == 0
    assert secret not in clear_result.stdout
    assert json.loads(clear_result.stdout)["configured"] is False


def test_credentials_cli_manages_explicit_global_scope(tmp_path):
    env = {**os.environ, "LITTLE_CODE_CONFIG_HOME": str(tmp_path / "global")}
    secret = "global-secret-value"
    base = [sys.executable, "-m", "coding_agent_harness.cli", "credentials"]

    set_result = subprocess.run(
        [*base, "set", "--global", "--provider", "openai_compatible", "--secret-stdin", "--plaintext-fallback"],
        input=secret,
        text=True,
        capture_output=True,
        check=False,
        env=env,
    )

    assert set_result.returncode == 0
    assert secret not in set_result.stdout
    assert json.loads(set_result.stdout)["secret_ref"] == "plaintext:global:openai_compatible"

    status_result = subprocess.run(
        [*base, "status", "--global", "--provider", "openai_compatible", "--plaintext-fallback"],
        text=True,
        capture_output=True,
        check=False,
        env=env,
    )
    assert json.loads(status_result.stdout)["configured"] is True

    clear_result = subprocess.run(
        [*base, "clear", "--global", "--provider", "openai_compatible", "--plaintext-fallback"],
        text=True,
        capture_output=True,
        check=False,
        env=env,
    )
    assert json.loads(clear_result.stdout)["configured"] is False


def test_credentials_cli_honors_environment_plaintext_opt_in(tmp_path):
    env = {
        **os.environ,
        "LITTLE_CODE_CONFIG_HOME": str(tmp_path / "global"),
        "LITTLE_CODE_PLAINTEXT_CREDENTIALS": "1",
        "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring",
    }
    base = [sys.executable, "-m", "coding_agent_harness.cli", "credentials"]

    configured = subprocess.run(
        [*base, "set", "--global", "--provider", "openai", "--secret-stdin"],
        input="environment-fallback-secret",
        text=True,
        capture_output=True,
        check=False,
        env=env,
    )
    status = subprocess.run(
        [*base, "status", "--global", "--provider", "openai"],
        text=True,
        capture_output=True,
        check=False,
        env=env,
    )

    assert configured.returncode == 0
    assert json.loads(status.stdout)["configured"] is True
    assert (tmp_path / "global" / "credentials.json").exists()


def test_credentials_cli_keyring_flag_overrides_plaintext_environment(tmp_path):
    env = {
        **os.environ,
        "LITTLE_CODE_CONFIG_HOME": str(tmp_path / "global"),
        "LITTLE_CODE_PLAINTEXT_CREDENTIALS": "1",
        "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring",
    }
    PlaintextFileCredentialStore(
        tmp_path / "global" / "credentials.json",
        scope="global",
    ).set("openai", "plaintext-secret")

    status = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "credentials",
            "status",
            "--global",
            "--provider",
            "openai",
            "--keyring",
        ],
        text=True,
        capture_output=True,
        check=False,
        env=env,
    )

    assert status.returncode == 0
    assert json.loads(status.stdout) == {
        "configured": False,
        "provider_id": "openai",
        "secret_ref": "keyring:global:openai",
    }


def test_run_command_executes_mock_react_turn(tmp_path):
    model_script = tmp_path / "model.json"
    model_script.write_text(
        json.dumps([{"decision": {"tool_name": "finish", "args": {"message": "done from cli"}}}]),
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "run",
            "--workspace",
            str(tmp_path),
            "--message",
            "hello",
            "--model-script",
            str(model_script),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["status"] == "finished"
    assert payload["final_message"] == "done from cli"
    assert payload["session_id"] == "workspace-session-0001"
    assert payload["thread_id"] == "workspace-thread-0001"
    assert (tmp_path / ".coding-agent" / "events.jsonl").exists()


def test_two_cli_runs_reuse_active_thread_and_context(tmp_path):
    first_script = tmp_path / "first.json"
    first_script.write_text(
        json.dumps([{"decision": {"tool_name": "finish", "args": {"message": "first"}}}]),
        encoding="utf-8",
    )
    second_script = tmp_path / "second.json"
    second_script.write_text(
        json.dumps([{"decision": {"tool_name": "finish", "args": {"message": "second"}}}]),
        encoding="utf-8",
    )

    first = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "run", "--workspace", str(tmp_path),
         "--message", "first message", "--model-script", str(first_script)],
        text=True, capture_output=True, check=False,
    )
    second = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "run", "--workspace", str(tmp_path),
         "--message", "second message", "--model-script", str(second_script)],
        text=True, capture_output=True, check=False,
    )

    assert first.returncode == second.returncode == 0
    first_payload = json.loads(first.stdout)
    second_payload = json.loads(second.stdout)
    assert second_payload["session_id"] == first_payload["session_id"]
    assert second_payload["thread_id"] == first_payload["thread_id"]
    context = (tmp_path / ".coding-agent" / "context" / f'{first_payload["thread_id"]}.jsonl').read_text(
        encoding="utf-8"
    )
    assert "first message" in context
    assert "second message" in context


def test_archived_active_thread_is_not_silently_reused(tmp_path):
    script = tmp_path / "finish.json"
    script.write_text(
        json.dumps([{"decision": {"tool_name": "finish", "args": {"message": "done"}}}]),
        encoding="utf-8",
    )
    first = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "run", "--workspace", str(tmp_path),
         "--message", "first", "--model-script", str(script)],
        text=True, capture_output=True, check=False,
    )
    first_thread_id = json.loads(first.stdout)["thread_id"]
    subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "thread", "archive", "--workspace", str(tmp_path),
         "--thread-id", first_thread_id],
        text=True, capture_output=True, check=True,
    )

    second = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "run", "--workspace", str(tmp_path),
         "--message", "second", "--model-script", str(script)],
        text=True, capture_output=True, check=False,
    )

    assert second.returncode == 0
    assert json.loads(second.stdout)["thread_id"] != first_thread_id

    explicit = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "run", "--workspace", str(tmp_path),
         "--thread-id", first_thread_id, "--message", "do not resume", "--model-script", str(script)],
        text=True, capture_output=True, check=False,
    )
    assert explicit.returncode == 2
    assert json.loads(explicit.stderr)["error"]["code"] == "thread_archived"


def test_session_and_thread_lifecycle_commands(tmp_path):
    status = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "session", "status", "--workspace", str(tmp_path)],
        text=True, capture_output=True, check=False,
    )
    assert status.returncode == 0
    assert json.loads(status.stdout)["active_thread_id"] is None

    created = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "thread", "create", "--workspace", str(tmp_path),
         "--profile", "plan", "--title", "Plan work"],
        text=True, capture_output=True, check=False,
    )
    created_payload = json.loads(created.stdout)
    thread_id = created_payload["thread_id"]
    assert created.returncode == 0
    assert created_payload["profile_id"] == "plan"

    listed = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "thread", "list", "--workspace", str(tmp_path)],
        text=True, capture_output=True, check=False,
    )
    assert [item["thread_id"] for item in json.loads(listed.stdout)["threads"]] == [thread_id]

    archived = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "thread", "archive", "--workspace", str(tmp_path),
         "--thread-id", thread_id],
        text=True, capture_output=True, check=False,
    )
    assert json.loads(archived.stdout)["status"] == "archived"
    assert json.loads(subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "session", "status", "--workspace", str(tmp_path)],
        text=True, capture_output=True, check=False,
    ).stdout)["active_thread_id"] is None

    used = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "thread", "use", "--workspace", str(tmp_path),
         "--thread-id", thread_id],
        text=True, capture_output=True, check=False,
    )
    assert json.loads(used.stdout)["status"] == "ready"
    assert json.loads(subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "session", "status", "--workspace", str(tmp_path)],
        text=True, capture_output=True, check=False,
    ).stdout)["active_thread_id"] == thread_id


def test_thread_create_rejects_unknown_profile_without_persisting_thread(tmp_path):
    result = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "thread", "create", "--workspace", str(tmp_path),
         "--profile", "unknown", "--title", "Invalid"],
        text=True, capture_output=True, check=False,
    )

    assert result.returncode == 2
    assert json.loads(result.stderr)["error"]["code"] == "agent_profile_not_found"
    listed = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "thread", "list", "--workspace", str(tmp_path)],
        text=True, capture_output=True, check=False,
    )
    assert json.loads(listed.stdout)["threads"] == []


def test_mock_run_without_model_script_returns_safe_error(tmp_path):
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "run",
            "--workspace",
            str(tmp_path),
            "--message",
            "hello",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 2
    assert json.loads(result.stderr) == {
        "error": {"code": "model_script_required", "provider_id": "mock"}
    }
    assert "Traceback" not in result.stderr


def test_openai_run_rejects_model_script_with_safe_error(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        '[model]\nprovider = "openai"\nmodel = "gpt-test"\n',
        encoding="utf-8",
    )
    model_script = tmp_path / "model.json"
    model_script.write_text("[]", encoding="utf-8")

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "run",
            "--workspace",
            str(tmp_path),
            "--message",
            "hello",
            "--model-script",
            str(model_script),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 2
    assert json.loads(result.stderr) == {
        "error": {"code": "model_script_not_allowed", "provider_id": "openai"}
    }
    assert "Traceback" not in result.stderr


def test_openai_run_without_credentials_returns_safe_error(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        '[model]\nprovider = "openai"\nmodel = "gpt-test"\n',
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "run",
            "--workspace",
            str(tmp_path),
            "--message",
            "hello",
        ],
        text=True,
        capture_output=True,
        check=False,
        env={
            **os.environ,
            "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring",
        },
    )

    assert result.returncode == 2
    assert json.loads(result.stderr) == {
        "error": {
            "code": "provider_credentials_missing",
            "provider_id": "openai",
            "setup_command": "coding-agent-harness credentials set --global --provider openai --secret-stdin",
        }
    }
    assert "Traceback" not in result.stderr


def test_openai_compatible_run_without_credentials_returns_safe_setup_command(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        '[model]\nprovider = "openai_compatible"\n'
        'protocol = "chat_completions"\n'
        'base_url = "https://relay.example.com/v1"\n'
        'model = "relay-model"\n',
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "run",
            "--workspace",
            str(tmp_path),
            "--message",
            "hello",
        ],
        text=True,
        capture_output=True,
        check=False,
        env={
            **os.environ,
            "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring",
        },
    )

    assert result.returncode == 2
    assert json.loads(result.stderr) == {
        "error": {
            "code": "provider_credentials_missing",
            "provider_id": "openai_compatible",
            "setup_command": (
                "coding-agent-harness credentials set --global "
                "--provider openai_compatible --secret-stdin"
            ),
        }
    }
    assert "relay.example.com" not in result.stderr
    assert "Traceback" not in result.stderr


def test_openai_setup_error_does_not_disclose_stored_secret(tmp_path):
    secret = "sk-must-not-appear-in-cli-error"
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        '[model]\nprovider = "openai"\nmodel = ""\n',
        encoding="utf-8",
    )
    (config_dir / "credentials.json").write_text(
        json.dumps({"openai": {"secret": secret, "secret_ref": "workspace:openai"}}),
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "run",
            "--workspace",
            str(tmp_path),
            "--message",
            "hello",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 2
    assert json.loads(result.stderr) == {
        "error": {"code": "provider_configuration_invalid", "provider_id": "openai"}
    }
    assert secret not in result.stdout
    assert secret not in result.stderr
    assert "Traceback" not in result.stderr


def test_invalid_compression_prompt_returns_safe_error_without_disclosure(tmp_path):
    secret_like_prompt_id = "sk-prompt-id-must-not-appear"
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        "[context.compression]\nenabled = true\n"
        f'prompt_id = "{secret_like_prompt_id}"\nprompt_version = "1"\n',
        encoding="utf-8",
    )
    model_script = tmp_path / "model.json"
    model_script.write_text(
        json.dumps([{"decision": {"tool_name": "finish", "args": {"message": "must not run"}}}]),
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "run",
            "--workspace",
            str(tmp_path),
            "--message",
            "hello",
            "--model-script",
            str(model_script),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 2
    assert json.loads(result.stderr) == {
        "error": {"code": "context_compression_prompt_not_found", "provider_id": "mock"}
    }
    assert secret_like_prompt_id not in result.stdout
    assert secret_like_prompt_id not in result.stderr
    assert "Traceback" not in result.stderr


def test_plan_profile_blocks_fabricated_edit_tool_call(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text('[agent]\nprofile = "plan"\n', encoding="utf-8")
    model_script = tmp_path / "model.json"
    model_script.write_text(
        json.dumps(
            [
                {
                    "decision": {
                        "tool_name": "apply_patch",
                        "args": {"path": "forbidden.txt", "old": "", "new": "changed"},
                    }
                }
            ]
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "run",
            "--workspace",
            str(tmp_path),
            "--message",
            "make a plan",
            "--model-script",
            str(model_script),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    assert json.loads(result.stdout)["status"] == "blocked"
    assert not (tmp_path / "forbidden.txt").exists()
    events = (tmp_path / ".coding-agent" / "events.jsonl").read_text(encoding="utf-8")
    assert "PolicyDenied" in events


def test_unknown_profile_returns_safe_error(tmp_path):
    secret_like_profile = "sk-profile-must-not-appear"
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        f'[agent]\nprofile = "{secret_like_profile}"\n',
        encoding="utf-8",
    )
    model_script = tmp_path / "model.json"
    model_script.write_text("[]", encoding="utf-8")

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "run",
            "--workspace",
            str(tmp_path),
            "--message",
            "hello",
            "--model-script",
            str(model_script),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 2
    assert json.loads(result.stderr) == {
        "error": {"code": "agent_profile_not_found", "provider_id": "mock"}
    }
    assert secret_like_profile not in result.stdout
    assert secret_like_profile not in result.stderr
    assert "Traceback" not in result.stderr


def test_run_command_uses_settings_visible_tools(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text('[tools]\nvisible = ["finish"]\n', encoding="utf-8")
    (tmp_path / "README.md").write_text("hello", encoding="utf-8")
    model_script = tmp_path / "model.json"
    model_script.write_text(
        json.dumps(
            [
                {"decision": {"tool_name": "read_file", "args": {"path": "README.md"}}},
                {"decision": {"tool_name": "finish", "args": {"message": "should not finish"}}},
            ]
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "run",
            "--workspace",
            str(tmp_path),
            "--message",
            "read README",
            "--model-script",
            str(model_script),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["status"] == "blocked"
    events = (tmp_path / ".coding-agent" / "events.jsonl").read_text(encoding="utf-8")
    assert "PolicyDenied" in events


def test_run_command_uses_settings_max_turns(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text("[runtime]\nmax_turns = 1\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("hello", encoding="utf-8")
    model_script = tmp_path / "model.json"
    model_script.write_text(
        json.dumps(
            [
                {"decision": {"tool_name": "read_file", "args": {"path": "README.md"}}},
                {"decision": {"tool_name": "finish", "args": {"message": "done"}}},
            ]
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "run",
            "--workspace",
            str(tmp_path),
            "--message",
            "read README",
            "--model-script",
            str(model_script),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["status"] == "budget_exceeded"


def test_goal_command_requires_explicit_goal_mode_and_criteria(tmp_path):
    model_script = tmp_path / "model.json"
    model_script.write_text(
        json.dumps(
            [
                {"decision": {"tool_name": "finish", "args": {"message": "not yet"}}},
                {
                    "decision": {
                        "tool_name": "run_command",
                        "args": {"cmd": "printf 'tests pass'", "purpose": "test"},
                    }
                },
                {"decision": {"tool_name": "finish", "args": {"message": "verified"}}},
            ]
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "goal",
            "--workspace",
            str(tmp_path),
            "--message",
            "keep working",
            "--objective",
            "make tests pass",
            "--criteria",
            "tests pass",
            "--model-script",
            str(model_script),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["status"] == "finished"
    assert payload["final_message"] == "verified"


def test_goal_command_rejects_invalid_goal_spec_with_stable_error(tmp_path):
    model_script = tmp_path / "model.json"
    model_script.write_text("[]", encoding="utf-8")

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "goal",
            "--workspace",
            str(tmp_path),
            "--message",
            "work",
            "--objective",
            "ship",
            "--criteria",
            "",
            "--model-script",
            str(model_script),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 2
    assert json.loads(result.stderr) == {"error": {"code": "goal_spec_invalid"}}
    assert "Traceback" not in result.stderr


def test_goal_evidence_survives_cross_process_user_input_resume(tmp_path):
    goal_script = tmp_path / "goal.json"
    goal_script.write_text(
        json.dumps(
            [
                {
                    "decision": {
                        "tool_name": "run_command",
                        "args": {"cmd": "printf 'tests pass'", "purpose": "test"},
                    }
                },
                {
                    "decision": {
                        "tool_name": "ask_user",
                        "args": {"question": "Continue with verified evidence?"},
                    }
                },
            ]
        ),
        encoding="utf-8",
    )
    blocked = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "goal",
            "--workspace",
            str(tmp_path),
            "--message",
            "verify tests",
            "--objective",
            "make tests pass",
            "--criteria",
            "tests pass",
            "--model-script",
            str(goal_script),
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    blocked_payload = json.loads(blocked.stdout)
    answer_script = tmp_path / "answer.json"
    answer_script.write_text(
        json.dumps(
            [{"decision": {"tool_name": "finish", "args": {"message": "verified"}}}]
        ),
        encoding="utf-8",
    )

    resumed = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "answer",
            "--workspace",
            str(tmp_path),
            "--question-id",
            blocked_payload["question_id"],
            "--answer",
            "continue",
            "--model-script",
            str(answer_script),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert blocked.returncode == 0
    assert blocked_payload["status"] == "input_required"
    assert resumed.returncode == 0
    resumed_payload = json.loads(resumed.stdout)
    assert resumed_payload["status"] == "finished"
    assert resumed_payload["final_message"] == "verified"


def test_approve_command_records_approval_submission(tmp_path):
    model_script = tmp_path / "model.json"
    model_script.write_text(
        json.dumps(
            [
                {
                    "decision": {
                        "tool_call_id": "tc-cli-approval",
                        "tool_name": "run_command",
                        "args": {"cmd": "printf approved > approved.txt # rm -rf /"},
                    }
                }
            ]
        ),
        encoding="utf-8",
    )
    blocked = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "run",
            "--workspace",
            str(tmp_path),
            "--message",
            "run a command",
            "--model-script",
            str(model_script),
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert blocked.returncode == 0
    blocked_payload = json.loads(blocked.stdout)
    assert blocked_payload["status"] == "blocked"
    assert blocked_payload["approval_id"] == "approval-0001"

    continuation_script = tmp_path / "continuation.json"
    continuation_script.write_text(
        json.dumps([{"final_message": "continued after approval"}]),
        encoding="utf-8",
    )

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "approve",
            "--workspace",
            str(tmp_path),
            "--approval-id",
            "approval-0001",
            "--decision",
            "approved",
            "--model-script",
            str(continuation_script),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["status"] == "finished"
    assert payload["final_message"] == "continued after approval"
    assert payload["session_id"] == blocked_payload["session_id"]
    assert payload["thread_id"] == blocked_payload["thread_id"]
    assert (tmp_path / "approved.txt").read_text(encoding="utf-8") == "approved"
    events = (tmp_path / ".coding-agent" / "events.jsonl").read_text(encoding="utf-8")
    assert "ApprovalSubmitted" in events
    assert "ApprovalGranted" in events

    repeated = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "approve",
            "--workspace",
            str(tmp_path),
            "--approval-id",
            "approval-0001",
            "--decision",
            "approved",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert repeated.returncode == 0
    assert json.loads(repeated.stdout)["status"] == "blocked"
    event_records = [
        json.loads(line)
        for line in (tmp_path / ".coding-agent" / "events.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert sum(event["event_type"] == "ToolExecutionStarted" for event in event_records) == 1
    approval_records = [
        json.loads(line)
        for line in (tmp_path / ".coding-agent" / "approvals.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert approval_records[-1]["status"] == "consumed"


def test_approve_command_rejects_unknown_approval_without_traceback(tmp_path):
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "approve",
            "--workspace",
            str(tmp_path),
            "--approval-id",
            "approval-missing",
            "--decision",
            "approved",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["status"] == "blocked"
    assert "Traceback" not in result.stderr
    events = (tmp_path / ".coding-agent" / "events.jsonl").read_text(encoding="utf-8")
    assert "ApprovalRejected" in events


def test_answer_command_resumes_pending_ask_user(tmp_path):
    ask_script = tmp_path / "ask.json"
    ask_script.write_text(
        json.dumps([{"decision": {"tool_call_id": "tc-ask", "tool_name": "ask_user", "args": {"question": "Which command?"}}}]),
        encoding="utf-8",
    )
    blocked = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "run",
            "--workspace",
            str(tmp_path),
            "--message",
            "need clarification",
            "--model-script",
            str(ask_script),
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert blocked.returncode == 0
    blocked_payload = json.loads(blocked.stdout)
    assert blocked_payload["status"] == "input_required"
    assert blocked_payload["question_id"] == "question-0001"

    finish_script = tmp_path / "finish.json"
    finish_script.write_text(
        json.dumps([{"decision": {"tool_name": "finish", "args": {"message": "Use pytest"}}}]),
        encoding="utf-8",
    )
    resumed = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "answer",
            "--workspace",
            str(tmp_path),
            "--question-id",
            "question-0001",
            "--answer",
            "Use pytest",
            "--model-script",
            str(finish_script),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert resumed.returncode == 0
    payload = json.loads(resumed.stdout)
    assert payload["status"] == "finished"
    assert payload["final_message"] == "Use pytest"
    assert payload["session_id"] == blocked_payload["session_id"]
    assert payload["thread_id"] == blocked_payload["thread_id"]
    events = (tmp_path / ".coding-agent" / "events.jsonl").read_text(encoding="utf-8")
    assert "UserInputSubmitted" in events
    assert "ThreadResumed" in events


def test_answer_command_rejects_explicit_thread_mismatch_before_consuming_input(tmp_path):
    ask_script = tmp_path / "ask.json"
    ask_script.write_text(
        json.dumps([{"decision": {"tool_name": "ask_user", "args": {"question": "Which command?"}}}]),
        encoding="utf-8",
    )
    blocked = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "run", "--workspace", str(tmp_path),
         "--message", "ask", "--model-script", str(ask_script)],
        text=True, capture_output=True, check=False,
    )
    blocked_payload = json.loads(blocked.stdout)
    created = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "thread", "create", "--workspace", str(tmp_path),
         "--title", "Other"],
        text=True, capture_output=True, check=True,
    )
    other_thread_id = json.loads(created.stdout)["thread_id"]
    finish_script = tmp_path / "finish.json"
    finish_script.write_text(
        json.dumps([{"decision": {"tool_name": "finish", "args": {"message": "wrong"}}}]),
        encoding="utf-8",
    )

    rejected = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "answer", "--workspace", str(tmp_path),
         "--question-id", blocked_payload["question_id"], "--answer", "pytest",
         "--thread-id", other_thread_id, "--model-script", str(finish_script)],
        text=True, capture_output=True, check=False,
    )

    assert rejected.returncode == 2
    assert json.loads(rejected.stderr)["error"]["code"] == "thread_target_mismatch"
    pending = [json.loads(line) for line in (tmp_path / ".coding-agent" / "user-inputs.jsonl").read_text(
        encoding="utf-8"
    ).splitlines()]
    assert pending[-1]["status"] == "pending"


def test_cancel_command_records_cancelled_state(tmp_path):
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coding_agent_harness.cli",
            "cancel",
            "--workspace",
            str(tmp_path),
            "--reason",
            "user stopped it",
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["status"] == "cancelled"
    events = (tmp_path / ".coding-agent" / "events.jsonl").read_text(encoding="utf-8")
    assert "CancelRequested" in events
    assert "RunCancelled" in events
    state = json.loads((
        tmp_path / ".coding-agent" / "runtime-state" / f'{payload["thread_id"]}.json'
    ).read_text(encoding="utf-8"))
    assert state["status"] == "cancelled"


def test_cli_configured_pre_hook_denies_matching_tool(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        "[[governance.hooks]]\n"
        'id = "deny-reads"\npoint = "before_tool_call"\n'
        'tools = ["read_file"]\neffect = "deny"\nreason = "workspace denial"\n',
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text("hidden", encoding="utf-8")
    script = tmp_path / "model.json"
    script.write_text(
        json.dumps([{"decision": {"tool_name": "read_file", "args": {"path": "README.md"}}}]),
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "run", "--workspace", str(tmp_path),
         "--message", "read", "--model-script", str(script)],
        text=True, capture_output=True, check=False,
    )

    assert result.returncode == 0
    assert json.loads(result.stdout)["status"] == "blocked"
    events = (config_dir / "events.jsonl").read_text(encoding="utf-8")
    assert "PreHookEvaluated" in events
    assert "workspace denial" not in events


def test_cli_configured_hook_requires_normal_approval(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        "[[governance.hooks]]\n"
        'id = "review-reads"\npoint = "before_tool_call"\n'
        'tools = ["read_file"]\neffect = "require_approval"\nreason = "review required"\n',
        encoding="utf-8",
    )
    script = tmp_path / "model.json"
    script.write_text(
        json.dumps([{"decision": {"tool_name": "read_file", "args": {"path": "README.md"}}}]),
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "run", "--workspace", str(tmp_path),
         "--message", "read", "--model-script", str(script)],
        text=True, capture_output=True, check=False,
    )

    payload = json.loads(result.stdout)
    assert result.returncode == 0
    assert payload["status"] == "blocked"
    assert payload["approval_id"] == "approval-0001"
    approval = json.loads((config_dir / "approvals.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert approval["tool_name"] == "read_file"
    assert approval["thread_id"] == payload["thread_id"]
    assert approval["reason"] == "review required"
    assert "review required" not in (config_dir / "events.jsonl").read_text(encoding="utf-8")


def test_cli_configured_post_hook_annotates_observation_with_slim_event(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        "[[governance.hooks]]\n"
        'id = "mark-reads"\npoint = "after_tool_call"\n'
        'tools = ["read_file"]\neffect = "annotate"\n'
        'annotations = { reviewed_by = "workspace-policy" }\n',
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text("hello", encoding="utf-8")
    script = tmp_path / "model.json"
    script.write_text(
        json.dumps([
            {"decision": {"tool_name": "read_file", "args": {"path": "README.md"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "done"}}},
        ]),
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "run", "--workspace", str(tmp_path),
         "--message", "read", "--model-script", str(script)],
        text=True, capture_output=True, check=False,
    )

    payload = json.loads(result.stdout)
    assert payload["status"] == "finished"
    context = (config_dir / "context" / f'{payload["thread_id"]}.jsonl').read_text(encoding="utf-8")
    assert '"hook_annotations": {"mark-reads": {"reviewed_by": "workspace-policy"}}' in context
    hook_event = next(
        json.loads(line)
        for line in (config_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
        if '"event_type": "PostHookEvaluated"' in line
    )
    assert hook_event["payload"]["hook_ids"] == ["mark-reads"]
    assert "annotations" not in hook_event["payload"]
    replay = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "replay", "--check",
         "--events", str(config_dir / "events.jsonl")],
        text=True, capture_output=True, check=False,
    )
    assert replay.returncode == 0
    assert json.loads(replay.stdout)["ok"] is True


def test_cli_nonmatching_hook_produces_no_hook_event(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        "[[governance.hooks]]\n"
        'id = "shell-only"\npoint = "before_tool_call"\n'
        'tools = ["run_command"]\neffect = "deny"\nreason = "shell denied"\n',
        encoding="utf-8",
    )
    script = tmp_path / "model.json"
    script.write_text(
        json.dumps([{"decision": {"tool_name": "finish", "args": {"message": "done"}}}]),
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "run", "--workspace", str(tmp_path),
         "--message", "finish", "--model-script", str(script)],
        text=True, capture_output=True, check=False,
    )

    assert json.loads(result.stdout)["status"] == "finished"
    events = (config_dir / "events.jsonl").read_text(encoding="utf-8")
    assert "PreHookEvaluated" not in events
    assert "PostHookEvaluated" not in events


def test_cli_configured_hook_is_inherited_by_worker_runtime(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        "[[governance.hooks]]\n"
        'id = "deny-worker-read"\npoint = "before_tool_call"\n'
        'tools = ["read_file"]\neffect = "deny"\nreason = "worker read denied"\n',
        encoding="utf-8",
    )
    script = tmp_path / "model.json"
    script.write_text(
        json.dumps([
            {"decision": {"tool_name": "spawn_worker_thread", "args": {"profile_id": "research"}}},
            {"decision": {"tool_name": "run_worker_thread", "args": {
                "worker_thread_id": "workspace-thread-0002", "task": "read README"
            }}},
            {"decision": {"tool_name": "read_file", "args": {"path": "README.md"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "worker hook handled"}}},
        ]),
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "run", "--workspace", str(tmp_path),
         "--message", "delegate", "--model-script", str(script)],
        text=True, capture_output=True, check=False,
    )

    assert json.loads(result.stdout)["status"] == "finished"
    events = [
        json.loads(line)
        for line in (config_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    worker_hook = next(
        event
        for event in events
        if event["event_type"] == "PreHookEvaluated"
        and event["thread_id"] == "workspace-thread-0002"
    )
    assert worker_hook["payload"]["hook_ids"] == ["deny-worker-read"]


def test_cli_invalid_hook_config_returns_safe_error_without_hook_content(tmp_path):
    secret = "hook-secret-must-not-appear"
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        "[[governance.hooks]]\n"
        'id = "invalid"\npoint = "before_tool_call"\n'
        f'tools = ["missing"]\neffect = "deny"\nreason = "{secret}"\n',
        encoding="utf-8",
    )
    script = tmp_path / "model.json"
    script.write_text("[]", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "run", "--workspace", str(tmp_path),
         "--message", "run", "--model-script", str(script)],
        text=True, capture_output=True, check=False,
    )

    assert result.returncode == 2
    assert json.loads(result.stderr) == {
        "error": {"code": "hook_configuration_invalid", "provider_id": "mock"}
    }
    assert secret not in result.stdout
    assert secret not in result.stderr


def test_cli_persists_scoped_summaries_across_processes_and_threads(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        '[agent]\nprofile = "research"\n',
        encoding="utf-8",
    )
    first_script = tmp_path / "first-memory.json"
    first_script.write_text(
        json.dumps([
            {"decision": {"tool_name": "write_memory", "args": {
                "kind": "thread_summary", "content": "first thread progress"
            }}},
            {"decision": {"tool_name": "write_memory", "args": {
                "kind": "session_summary", "content": "shared architecture"
            }}},
            {"decision": {"tool_name": "finish", "args": {"message": "first memory run"}}},
        ]),
        encoding="utf-8",
    )
    first = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "run", "--workspace", str(tmp_path),
         "--message", "record summaries", "--model-script", str(first_script)],
        text=True, capture_output=True, check=False,
    )
    first_payload = json.loads(first.stdout)
    assert first_payload["status"] == "finished"

    update_script = tmp_path / "update-memory.json"
    update_script.write_text(
        json.dumps([
            {"decision": {"tool_name": "write_memory", "args": {
                "kind": "thread_summary", "content": "updated thread progress"
            }}},
            {"decision": {"tool_name": "finish", "args": {"message": "summary updated"}}},
        ]),
        encoding="utf-8",
    )
    updated = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "run", "--workspace", str(tmp_path),
         "--message", "update summary", "--model-script", str(update_script)],
        text=True, capture_output=True, check=False,
    )
    assert json.loads(updated.stdout)["thread_id"] == first_payload["thread_id"]

    created = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "thread", "create", "--workspace", str(tmp_path),
         "--profile", "research", "--title", "Second research thread"],
        text=True, capture_output=True, check=True,
    )
    second_thread_id = json.loads(created.stdout)["thread_id"]
    second_script = tmp_path / "second-memory.json"
    second_script.write_text(
        json.dumps([
            {"decision": {"tool_name": "search_memory", "args": {"query": "shared architecture"}}},
            {"decision": {"tool_name": "search_memory", "args": {"query": "updated thread progress"}}},
            {"decision": {"tool_name": "get_memory", "args": {"memory_id": "memory-memory-0001"}}},
            {"decision": {"tool_name": "finish", "args": {"message": "second thread checked memory"}}},
        ]),
        encoding="utf-8",
    )
    second = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "run", "--workspace", str(tmp_path),
         "--message", "retrieve scoped memory", "--model-script", str(second_script)],
        text=True, capture_output=True, check=False,
    )

    second_payload = json.loads(second.stdout)
    assert second_payload["status"] == "finished"
    assert second_payload["thread_id"] == second_thread_id
    context = (config_dir / "context" / f"{second_thread_id}.jsonl").read_text(encoding="utf-8")
    assert "shared architecture" in context
    assert "no memory matches" in context
    assert "memory_not_found" in context

    records = [
        json.loads(line)
        for line in (config_dir / "memory.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    thread_summary_snapshots = [
        record for record in records if record["scope"] == "thread_summary"
    ]
    assert len(thread_summary_snapshots) == 2
    assert {record["memory_id"] for record in thread_summary_snapshots} == {
        "memory-memory-0001"
    }
    assert thread_summary_snapshots[-1]["content"] == "updated thread progress"
    assert records[1]["scope"] == "session_summary"

    events = (config_dir / "events.jsonl").read_text(encoding="utf-8")
    assert "shared architecture" not in events
    assert "updated thread progress" not in events
    replay = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "replay", "--check",
         "--events", str(config_dir / "events.jsonl")],
        text=True, capture_output=True, check=False,
    )
    assert replay.returncode == 0
    assert json.loads(replay.stdout)["ok"] is True


def test_cli_memory_search_is_bounded_and_reports_truncation(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        '[agent]\nprofile = "research"\n',
        encoding="utf-8",
    )
    decisions = [
        {"decision": {"tool_name": "write_memory", "args": {
            "content": f"bounded note {index}", "tags": ["bounded"]
        }}}
        for index in range(4)
    ]
    decisions.extend(
        [
            {"decision": {"tool_name": "search_memory", "args": {
                "query": "bounded", "tags": ["bounded"], "max_results": 2
            }}},
            {"decision": {"tool_name": "finish", "args": {"message": "bounded search done"}}},
        ]
    )
    script = tmp_path / "bounded-memory.json"
    script.write_text(json.dumps(decisions), encoding="utf-8")

    result = subprocess.run(
        [sys.executable, "-m", "coding_agent_harness.cli", "run", "--workspace", str(tmp_path),
         "--message", "exercise bounded retrieval", "--model-script", str(script)],
        text=True, capture_output=True, check=False,
    )

    payload = json.loads(result.stdout)
    assert payload["status"] == "finished"
    blocks = [
        json.loads(line)
        for line in (config_dir / "context" / f'{payload["thread_id"]}.jsonl').read_text(
            encoding="utf-8"
        ).splitlines()
    ]
    search_block = next(
        block
        for block in blocks
        if block["metadata"].get("total_matches") == 4
    )
    assert search_block["metadata"]["result_count"] == 2
    assert search_block["metadata"]["truncated"] is True
    assert search_block["metadata"]["observation_truncated"] is False
    assert len(search_block["metadata"]["memory_ids"]) == 2
