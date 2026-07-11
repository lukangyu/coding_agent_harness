import json

import pytest

from coding_agent_harness.cli import CliBootstrapError, _runtime_from_workspace
from coding_agent_harness.config.loader import ConfigLoader
from coding_agent_harness.ingress.requests import (
    ApprovalSubmitted,
    CancelRequested,
    IngressValidationError,
    RunRequested,
    UserInputSubmitted,
    UserMessageSubmitted,
)
from coding_agent_harness.model.credentials import ModelCredentialStore
from coding_agent_harness.model.mock_provider import MockModelProvider


class RecordingProviderFactory:
    def __init__(self):
        self.calls = []
        self.provider = MockModelProvider(
            [{"decision": {"tool_name": "finish", "args": {"message": "done"}}}]
        )

    def create(self, settings, *, model_script=None, credential_store=None):
        self.calls.append(
            {
                "settings": settings,
                "model_script": model_script,
                "credential_store": credential_store,
            }
        )
        return self.provider


def test_config_defaults_are_deterministic(tmp_path):
    first = ConfigLoader().load(tmp_path)
    second = ConfigLoader().load(tmp_path)
    assert first.combined_hash == second.combined_hash
    assert first.normalized_settings["context"]["token_estimator"] == "approx_char_div_4"
    assert first.normalized_settings["runtime"]["max_turns"] == 10
    assert first.normalized_settings["tools"]["visible"] == "all"


def test_context_compression_defaults_are_disabled_and_deterministic():
    compression = ConfigLoader().default_settings()["context"]["compression"]

    assert compression == {
        "enabled": False,
        "trigger_ratio": 0.8,
        "target_ratio": 0.5,
        "min_blocks": 2,
        "prompt_id": "builtin.compression.context-summary",
        "prompt_version": "1",
    }


def test_project_rules_change_snapshot_hash(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "project-rules.md").write_text("Use pytest\n", encoding="utf-8")
    first = ConfigLoader().load(tmp_path)
    (config_dir / "project-rules.md").write_text("Use pytest and make test\n", encoding="utf-8")
    second = ConfigLoader().load(tmp_path)
    assert first.project_rules_hash != second.project_rules_hash


def test_settings_toml_configures_runtime_and_visible_tools(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        '[runtime]\nmax_turns = 2\n\n[tools]\nvisible = ["finish"]\n\n[model]\nprovider = "mock"\nmodel = "scripted"\n',
        encoding="utf-8",
    )

    snapshot = ConfigLoader().load(tmp_path)

    assert snapshot.normalized_settings["runtime"]["max_turns"] == 2
    assert snapshot.normalized_settings["tools"]["visible"] == ["finish"]
    assert snapshot.normalized_settings["model"]["provider"] == "mock"
    assert snapshot.normalized_settings["model"]["model"] == "scripted"


def test_cli_runtime_assembles_mock_provider_from_script_and_config(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        '[runtime]\nmax_turns = 2\n\n[tools]\nvisible = ["finish"]\n\n'
        '[model]\nprovider = "mock"\nmodel = "scripted-from-config"\n',
        encoding="utf-8",
    )
    script_path = tmp_path / "model-script.json"
    script = [{"decision": {"tool_name": "finish", "args": {"message": "done"}}}]
    script_path.write_text(json.dumps(script), encoding="utf-8")
    factory = RecordingProviderFactory()

    runtime = _runtime_from_workspace(tmp_path, script_path, provider_factory=factory)

    assert factory.calls == [
        {
            "settings": {"provider": "mock", "model": "scripted-from-config"},
            "model_script": script,
            "credential_store": None,
        }
    ]
    assert runtime.model is factory.provider
    assert runtime.model_provider_id == "mock"
    assert runtime.model_id == "scripted-from-config"
    assert runtime.visible_tool_names == {"finish"}
    assert runtime.max_turns == 2


def test_cli_runtime_requires_script_for_mock_provider(tmp_path):
    factory = RecordingProviderFactory()

    with pytest.raises(CliBootstrapError) as exc:
        _runtime_from_workspace(tmp_path, None, provider_factory=factory)

    assert exc.value.code == "model_script_required"
    assert exc.value.provider_id == "mock"
    assert factory.calls == []


def test_cli_runtime_rejects_script_for_real_provider_before_factory_call(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        '[model]\nprovider = "openai"\nmodel = "gpt-test"\n',
        encoding="utf-8",
    )
    script_path = tmp_path / "model-script.json"
    script_path.write_text("[]", encoding="utf-8")
    factory = RecordingProviderFactory()

    with pytest.raises(CliBootstrapError) as exc:
        _runtime_from_workspace(tmp_path, script_path, provider_factory=factory)

    assert exc.value.code == "model_script_not_allowed"
    assert exc.value.provider_id == "openai"
    assert factory.calls == []


def test_cli_runtime_assembles_real_provider_with_workspace_credentials(tmp_path):
    config_dir = tmp_path / ".coding-agent"
    config_dir.mkdir()
    (config_dir / "settings.toml").write_text(
        '[model]\nprovider = "openai"\nmodel = "gpt-test"\n',
        encoding="utf-8",
    )
    factory = RecordingProviderFactory()

    runtime = _runtime_from_workspace(tmp_path, None, provider_factory=factory)

    call = factory.calls[0]
    assert call["settings"] == {"provider": "openai", "model": "gpt-test"}
    assert call["model_script"] is None
    assert isinstance(call["credential_store"], ModelCredentialStore)
    assert call["credential_store"].path == tmp_path / ".coding-agent" / "credentials.json"
    assert runtime.model is factory.provider
    assert runtime.model_provider_id == "openai"
    assert runtime.model_id == "gpt-test"
    assert runtime.visible_tool_names == {tool.name for tool in runtime.registry.list_all()}


@pytest.mark.parametrize(
    "file_content, expected_code",
    [
        ("{not-json", "model_script_invalid"),
        ('{"decision": {}}', "model_script_invalid"),
    ],
)
def test_cli_runtime_rejects_invalid_model_script(tmp_path, file_content, expected_code):
    script_path = tmp_path / "model-script.json"
    script_path.write_text(file_content, encoding="utf-8")

    with pytest.raises(CliBootstrapError) as exc:
        _runtime_from_workspace(tmp_path, script_path, provider_factory=RecordingProviderFactory())

    assert exc.value.code == expected_code
    assert exc.value.provider_id == "mock"


def test_cli_runtime_reports_missing_model_script(tmp_path):
    with pytest.raises(CliBootstrapError) as exc:
        _runtime_from_workspace(
            tmp_path,
            tmp_path / "missing-model-script.json",
            provider_factory=RecordingProviderFactory(),
        )

    assert exc.value.code == "model_script_not_found"
    assert exc.value.provider_id == "mock"


def test_run_request_requires_explicit_goal_flag():
    with pytest.raises(IngressValidationError):
        RunRequested.normalize({"request_id": "req-1", "session_id": "s-1", "thread_id": "t-1"})


def test_empty_user_message_is_rejected():
    with pytest.raises(IngressValidationError):
        UserMessageSubmitted.normalize({"request_id": "req-1", "content": "   "})


def test_approval_submission_requires_valid_decision():
    approval = ApprovalSubmitted.normalize(
        {
            "request_id": "req-approval",
            "approval_id": "approval-0001",
            "decision": "approved",
            "thread_id": "thread-1",
        }
    )

    assert approval.approval_id == "approval-0001"
    assert approval.decision == "approved"
    assert approval.thread_id == "thread-1"
    with pytest.raises(IngressValidationError):
        ApprovalSubmitted.normalize({"request_id": "req-bad", "approval_id": "approval-0001", "decision": "maybe"})


def test_user_input_submission_requires_question_and_answer():
    submission = UserInputSubmitted.normalize(
        {
            "request_id": "req-input",
            "question_id": "question-0001",
            "answer": "Use pytest",
            "thread_id": "thread-1",
        }
    )

    assert submission.question_id == "question-0001"
    assert submission.answer == "Use pytest"
    assert submission.thread_id == "thread-1"
    with pytest.raises(IngressValidationError):
        UserInputSubmitted.normalize({"request_id": "req-bad", "question_id": "question-0001", "answer": "   "})


def test_cancel_request_accepts_optional_thread_and_reason():
    request = CancelRequested.normalize(
        {
            "request_id": "req-cancel",
            "session_id": "session-1",
            "thread_id": "thread-1",
            "reason": "user stopped the run",
            "metadata": {"source": "cli"},
        }
    )

    assert request.request_id == "req-cancel"
    assert request.thread_id == "thread-1"
    assert request.reason == "user stopped the run"
    assert request.metadata == {"source": "cli"}

    with pytest.raises(IngressValidationError):
        CancelRequested.normalize({"request_id": "req-bad", "thread_id": "   "})
